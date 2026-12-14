"""Authenticate passwords and manage opaque revocable sessions."""

from secrets import token_urlsafe
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings
from sqlalchemy import case, delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from backend.db.models import account, auth_rate_limit, auth_session
from backend.services.accounts import (
    PUBLIC_COLUMNS,
    Account,
    AccountError,
    SessionFactory,
    digest,
    now,
    verify_password,
)


class AuthSettings(BaseSettings):
    """Provide local defaults pending approval of deployment policy."""

    auth_origin: str | None = None
    auth_setup_ttl_seconds: Annotated[int, Field(gt=0)] = 3600
    auth_session_ttl_seconds: Annotated[int, Field(gt=0)] = 28_800
    auth_rate_window_seconds: Annotated[int, Field(gt=0)] = 60
    auth_sign_in_source_limit: Annotated[int, Field(gt=0)] = 30
    auth_sign_in_identifier_limit: Annotated[int, Field(gt=0)] = 8
    auth_setup_source_limit: Annotated[int, Field(gt=0)] = 15

    @field_validator("auth_origin")
    @classmethod
    def validate_origin(cls, value: str | None) -> str | None:
        """Require an HTTPS origin or an explicitly local HTTP origin."""
        if value is None:
            return None
        parts = urlsplit(value)
        if (
            not parts.hostname or parts.username is not None
            or value != f"{parts.scheme}://{parts.netloc}"
            or not (
                parts.scheme == "https"
                or (parts.scheme == "http" and parts.hostname in LOOPBACK)
            )
        ):
            raise ValueError("Use a bare HTTPS or loopback origin.")
        return value


LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class Identity(BaseModel):
    """Return the current public account and its session-bound CSRF token."""

    account: Account
    csrf_token: str


async def enforce_rate_limit(
    factory: SessionFactory, buckets: tuple[tuple[str, int], ...], window: int,
) -> None:
    """Share atomic fixed-window limits across application processes."""
    timestamp = now()
    async with factory.begin() as session:
        upsert = (
            postgres_insert if session.get_bind().dialect.name == "postgresql"
            else sqlite_insert
        )
        counts = auth_rate_limit.c
        for bucket, limit in buckets:
            expired = counts.expires_at <= timestamp
            reservation = await session.scalar(
                upsert(auth_rate_limit).values(
                    bucket=digest(bucket), attempts=1,
                    expires_at=timestamp + window,
                ).on_conflict_do_update(
                    index_elements=[counts.bucket],
                    set_={
                        "attempts": case(
                            (expired, 1), else_=counts.attempts + 1,
                        ),
                        "expires_at": case(
                            (expired, timestamp + window),
                            else_=counts.expires_at,
                        ),
                    },
                    where=expired | (counts.attempts < limit),
                ).returning(counts.attempts),
            )
            if reservation is None:
                break
        else:
            return
    raise AccountError(429, "rate_limited", "Try again later.")


async def sign_in(
    factory: SessionFactory, identifier: str, password: str, ttl: int,
    previous_token: str | None,
) -> tuple[Identity, str]:
    """Verify outside the transaction, then serialize with reset/disable."""
    async with factory() as session:
        encoded = await session.scalar(select(account.c.password_hash).where(
            account.c.employee_identifier == identifier, account.c.active,
        ))
    invalid = AccountError(
        401, "invalid_credentials", "Identifier or password is incorrect.",
    )
    if not await run_in_threadpool(verify_password, password, encoded):
        raise invalid

    async with factory.begin() as session:
        result = await session.execute(update(account).where(
            account.c.employee_identifier == identifier, account.c.active,
            account.c.password_hash == encoded,
        ).values(password_hash=account.c.password_hash)
        .returning(*PUBLIC_COLUMNS))
        row = result.mappings().one_or_none()
        if row is None:
            raise invalid

        identity = Identity(
            account=Account.model_validate(row), csrf_token=token_urlsafe(32),
        )
        token = token_urlsafe(32)
        if previous_token:
            await _revoke(session, previous_token)
        await session.execute(insert(auth_session).values(
            digest=digest(token), account_id=identity.account.id,
            csrf_token=identity.csrf_token, expires_at=now() + ttl,
        ))
    return identity, token


async def load_identity(factory: SessionFactory, token: str) -> Identity:
    """Load current identity only for an active, unexpired session."""
    async with factory() as session:
        result = await session.execute(
            select(*PUBLIC_COLUMNS, auth_session.c.csrf_token)
            .join(auth_session, auth_session.c.account_id == account.c.id)
            .where(
                auth_session.c.digest == digest(token),
                auth_session.c.expires_at > now(), account.c.active,
            ),
        )
        row = result.mappings().one_or_none()
    if row is None:
        raise AccountError(401, "unauthenticated", "Sign in required.")
    return Identity(
        account=Account.model_validate(row), csrf_token=row.csrf_token,
    )


async def _revoke(session: AsyncSession, token: str) -> None:
    await session.execute(delete(auth_session).where(
        auth_session.c.digest == digest(token),
    ))


async def sign_out(factory: SessionFactory, token: str) -> None:
    """Revoke the current session in persistent storage."""
    async with factory.begin() as session:
        await _revoke(session, token)
