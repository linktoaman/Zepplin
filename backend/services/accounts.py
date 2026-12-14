"""Manage account lifecycle, setup credentials, and transactional audit."""

from argparse import ArgumentParser
from asyncio import run
from getpass import GetPassWarning, getpass
from hashlib import pbkdf2_hmac, sha256
from secrets import compare_digest, token_bytes, token_urlsafe
from time import time
from typing import Annotated, Literal
from uuid import UUID, uuid4
from warnings import catch_warnings, simplefilter

from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    TypeAdapter,
    ValidationError,
)
from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.concurrency import run_in_threadpool

from backend.db.audit import AuditEvent, append_audit_event
from backend.db.connection import create_database_engine
from backend.db.models import account, auth_session, password_setup_token

AccountText = Annotated[
    str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=128,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
NewPassword = Annotated[str, StringConstraints(min_length=12, max_length=256)]
SessionFactory = async_sessionmaker[AsyncSession]
PUBLIC_COLUMNS = tuple(
    account.c[name] for name in (
        "id", "employee_identifier", "display_name", "role", "active",
    )
)
_PBKDF2_ROUNDS = 600_000


class Account(BaseModel):
    """Represent public account fields only."""

    id: UUID
    employee_identifier: str
    display_name: str
    role: Literal["employee", "admin"]
    active: bool


class AccountInput(BaseModel):
    """Accept a stable identifier and name, never role or credentials."""

    model_config = ConfigDict(extra="forbid")

    employee_identifier: AccountText
    display_name: AccountText


class AccountError(Exception):
    """Carry a fixed public API error, never input or database details."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def now() -> int:
    """Return Unix seconds for portable bounded credential lifetimes."""
    return int(time())


def digest(token: str) -> str:
    """Return a lookup key for a high-entropy opaque token."""
    return sha256(token.encode()).hexdigest()


def _hash_password(password: str) -> str:
    salt = token_bytes(16)
    derived = pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${_PBKDF2_ROUNDS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, encoded: str | None) -> bool:
    """Check a password or do equivalent work for an absent credential."""
    if encoded is None:
        pbkdf2_hmac("sha256", password.encode(), bytes(16), _PBKDF2_ROUNDS)
        return False

    algorithm, rounds, salt, expected = encoded.split("$")
    if algorithm != "pbkdf2_sha256":
        return False
    actual = pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), int(rounds),
    )
    return compare_digest(actual, bytes.fromhex(expected))


async def _audit(
    session: AsyncSession, actor: str, action: str, target: UUID,
) -> None:
    await append_audit_event(session, AuditEvent(
        actor_id=actor, action=action, target_id=str(target),
        outcome="succeeded",
    ))


async def _issue_setup(
    session: AsyncSession, account_id: UUID, ttl: int,
) -> str:
    token = token_urlsafe(32)
    await session.execute(insert(password_setup_token).values(
        account_id=account_id, digest=digest(token), expires_at=now() + ttl,
    ))
    return token


async def list_employees(factory: SessionFactory) -> list[Account]:
    """Return employee identities without setup or credential data."""
    async with factory() as session:
        result = await session.execute(
            select(*PUBLIC_COLUMNS).where(account.c.role == "employee")
            .order_by(account.c.employee_identifier),
        )
        return [Account.model_validate(row) for row in result.mappings()]


async def create_employee(
    factory: SessionFactory, data: AccountInput, actor: UUID, ttl: int,
) -> tuple[Account, str]:
    """Create an employee and issue the initial one-time setup token."""
    async with factory.begin() as session:
        upsert = (
            postgres_insert if session.get_bind().dialect.name == "postgresql"
            else sqlite_insert
        )
        result = await session.execute(
            upsert(account).values(id=uuid4(), **data.model_dump())
            .on_conflict_do_nothing(
                index_elements=[account.c.employee_identifier],
            ).returning(*PUBLIC_COLUMNS),
        )
        row = result.mappings().one_or_none()
        if row is None:
            raise AccountError(
                409, "conflict", "Account could not be created.",
            )
        employee = Account.model_validate(row)
        token = await _issue_setup(session, employee.id, ttl)
        await _audit(session, str(actor), "account.create", employee.id)
        return employee, token


async def _revoke_credentials(session: AsyncSession, account_id: UUID) -> None:
    await session.execute(delete(password_setup_token).where(
        password_setup_token.c.account_id == account_id,
    ))
    await session.execute(delete(auth_session).where(
        auth_session.c.account_id == account_id,
    ))


async def change_employee(
    factory: SessionFactory, account_id: UUID, actor: UUID,
    *, reset_ttl: int | None = None,
) -> tuple[Account, str | None]:
    """Lock the employee before revoking credentials for disable or reset."""
    async with factory.begin() as session:
        result = await session.execute(
            update(account).where(
                account.c.id == account_id, account.c.role == "employee",
                account.c.active,
            ).values(active=reset_ttl is not None, password_hash=None)
            .returning(*PUBLIC_COLUMNS),
        )
        row = result.mappings().one_or_none()
        if row is None:
            disabled = await session.scalar(select(account.c.id).where(
                account.c.id == account_id, account.c.role == "employee",
            ))
            if disabled:
                raise AccountError(409, "conflict", "Account is inactive.")
            raise AccountError(404, "not_found", "Account is unavailable.")

        await _revoke_credentials(session, account_id)
        action = "account.disable" if reset_ttl is None else "account.reset"
        token = None
        if reset_ttl is not None:
            token = await _issue_setup(session, account_id, reset_ttl)
        await _audit(session, str(actor), action, account_id)
        return Account.model_validate(row), token


async def redeem_setup(
    factory: SessionFactory, token: str, password: str,
) -> None:
    """Consume a current setup token and set a password atomically."""
    lookup = digest(token)
    tokens = password_setup_token.c
    invalid = AccountError(400, "invalid_setup", "Setup link is invalid.")
    async with factory() as session:
        account_id = await session.scalar(select(tokens.account_id).where(
            tokens.digest == lookup, tokens.expires_at > now(),
        ))
    if account_id is None:
        raise invalid

    encoded = await run_in_threadpool(_hash_password, password)
    async with factory.begin() as session:
        updated = await session.scalar(update(account).where(
            account.c.id == account_id, account.c.active,
        ).values(password_hash=encoded).returning(account.c.id))
        if updated is None:
            raise invalid
        consumed = await session.scalar(delete(password_setup_token).where(
            tokens.account_id == account_id, tokens.digest == lookup,
            tokens.expires_at > now(),
        ).returning(tokens.digest))
        if consumed is None:
            raise invalid
        await _audit(session, str(account_id), "account.setup", account_id)


async def bootstrap_admin(
    factory: SessionFactory, data: AccountInput, password: str,
) -> UUID:
    """Provision the designated administrator using operator credentials."""
    password = TypeAdapter(NewPassword).validate_python(password)
    encoded = await run_in_threadpool(_hash_password, password)
    account_id = uuid4()
    async with factory.begin() as session:
        await session.execute(insert(account).values(
            id=account_id, role="admin", password_hash=encoded,
            **data.model_dump(),
        ))
        await _audit(session, "operator", "account.bootstrap", account_id)
    return account_id


def main() -> None:
    """Prompt privately and provision an administrator outside the API."""
    parser = ArgumentParser(description=main.__doc__)
    parser.add_argument("identifier")
    parser.add_argument("display_name")
    args = parser.parse_args()

    async def provision() -> None:
        engine = create_database_engine(migration=True)
        try:
            with catch_warnings():
                simplefilter("error", GetPassWarning)
                password = getpass("Administrator password: ")
            await bootstrap_admin(
                async_sessionmaker(engine),
                AccountInput(
                    employee_identifier=args.identifier,
                    display_name=args.display_name,
                ),
                password,
            )
        finally:
            await engine.dispose()

    try:
        run(provision())
    except (GetPassWarning, SQLAlchemyError, ValidationError, ValueError):
        raise SystemExit("Administrator could not be provisioned.") from None
    print("Designated administrator provisioned.")


if __name__ == "__main__":
    main()
