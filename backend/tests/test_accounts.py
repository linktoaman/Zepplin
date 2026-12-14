"""Exercise account lifecycle contracts against the migrated database."""

import asyncio
from contextlib import asynccontextmanager
from os import getenv
from pathlib import Path
from secrets import token_urlsafe
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import event, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Insert, Update

from backend.db.connection import DatabaseSettings, create_database_engine
from backend.db.models import (
    account,
    audit_event,
    auth_session,
    password_setup_token,
)
from backend.services.accounts import now
from backend.tests.account_support import ACCOUNTS, AUTH, EMPLOYEE
from backend.tests.account_support import expect as _expect
from backend.tests.account_support import redeem as _redeem
from backend.tests.account_support import setup_token as _setup_token
from backend.tests.account_support import sign_in as _sign_in


def test_setup_reset_and_session_lifecycle(account_clients) -> None:
    """Run 57b5462fc2b749359cd3a0d23eab3fbf / TASK-002 / AC-003.

    Verify one-time fragment links, supersession, and session lifecycle.
    """
    async def scenario() -> None:
        async with account_clients() as (admin, user, _factory, _admin_id):
            _expect(await user.get(ACCOUNTS), 401)
            _expect(await admin.post(ACCOUNTS, json=EMPLOYEE, headers={
                "X-CSRF-Token": "invalid",
            }), 403)
            _expect(await admin.post(ACCOUNTS, json={
                **EMPLOYEE, "role": "admin",
            }), 422)
            created = await admin.post(ACCOUNTS, json=EMPLOYEE)
            _expect(created, 201)
            _expect(await admin.post(ACCOUNTS, json=EMPLOYEE), 409)
            account = created.json()["account"]
            if account["role"] != "employee":
                pytest.fail("Creation did not assign the employee role.")
            original = _setup_token(created)
            password = token_urlsafe(24)
            _expect(await user.post(f"{AUTH}/password-setup", headers={
                "Origin": "https://cross-origin.invalid",
            }, json={"token": original, "password": password}), 403)
            _expect(await _redeem(user, original, password), 204)
            _expect(await _redeem(user, original, password), 400)
            _expect(await user.get(f"{AUTH}/session"), 401)
            signed_in = await _sign_in(user, EMPLOYEE["employee_identifier"],
                                       password)
            _expect(signed_in, 200)
            cookie = signed_in.headers["set-cookie"].lower()
            if not all(flag in cookie for flag in ("secure", "httponly",
                                                   "samesite=lax")):
                pytest.fail("Session cookie is missing security attributes.")
            _expect(await user.get(ACCOUNTS), 403)

            reset_path = f"{ACCOUNTS}/{account['id']}/reset"
            reset = await admin.post(reset_path)
            _expect(reset, 200)
            superseded = _setup_token(reset)
            _expect(await user.get(f"{AUTH}/session"), 401)
            _expect(await _sign_in(user, EMPLOYEE["employee_identifier"],
                                   password), 401)
            reset = await admin.post(reset_path)
            _expect(reset, 200)
            password = token_urlsafe(24)
            _expect(await _redeem(user, superseded, password), 400)
            replacement = _setup_token(reset)
            _expect(await _redeem(user, replacement, password), 204)
            _expect(await _redeem(user, replacement, password), 400)
            listing = await admin.get(ACCOUNTS)
            _expect(listing, 200)
            if listing.json() != [account]:
                pytest.fail("Listing exposed fields beyond employee identity.")

            signed_in = await _sign_in(user, EMPLOYEE["employee_identifier"],
                                       password)
            _expect(signed_in, 200)
            identity = signed_in.json()
            reloaded = await user.get(f"{AUTH}/session")
            _expect(reloaded, 200)
            if reloaded.json() != identity or identity["account"] != account:
                pytest.fail("Reload did not return the same session identity.")
            saved_cookie = user.cookies.get("__Host-zepplin_session")
            _expect(await user.post(f"{AUTH}/sign-out"), 403)
            _expect(await user.post(f"{AUTH}/sign-out", headers={
                "X-CSRF-Token": identity["csrf_token"],
            }), 204)
            if user.cookies.get("__Host-zepplin_session") is not None:
                pytest.fail("Sign-out did not clear the cookie.")
            _expect(await user.get(f"{AUTH}/session", headers={
                "Cookie": f"__Host-zepplin_session={saved_cookie}",
            }), 401)

    asyncio.run(scenario())


def _migrate_empty_database(connection) -> None:
    if inspect(connection).get_table_names(schema="public"):
        pytest.fail("The PostgreSQL evidence database must be empty.")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


async def _account_state(factory):
    async with factory() as session:
        return {
            table.name: set(await session.execute(select(table)))
            for table in (account, password_setup_token, auth_session,
                          audit_event)
        }


@asynccontextmanager
async def _reject_audit_write(factory):
    before = await _account_state(factory)
    engine = factory.kw["bind"].sync_engine

    def reject(_connection, statement, multiparams, params, _options):
        if isinstance(statement, Insert) and statement.table is audit_event:
            statement = statement.values(outcome="invalid")
        return statement, multiparams, params

    event.listen(engine, "before_execute", reject, retval=True)
    try:
        yield
    finally:
        event.remove(engine, "before_execute", reject)
    if await _account_state(factory) != before:
        pytest.fail("An audit failure changed account or credential state.")


def test_setup_expiry_atomic_redemption_and_audit(account_clients) -> None:
    """Run 57b5462fc2b749359cd3a0d23eab3fbf / TASK-004 / AC-007.

    Check expiry, supersession, the winning password and audit atomicity.
    """
    url = getenv("ZEPPLIN_TEST_POSTGRES_URL")
    database = None
    if url:
        database = DatabaseSettings(
            database_url=url, database_migration_url=None,
        )
        parsed = database.connection_url()
        if (
            parsed.get_backend_name() != "postgresql"
            or not (parsed.database or "").startswith("zepplin_test_")
        ):
            pytest.fail("Use a disposable zepplin_test_* PostgreSQL database.")

    async def scenario() -> None:
        if database is not None:
            engine = create_database_engine(database)
            try:
                async with engine.begin() as connection:
                    await connection.run_sync(_migrate_empty_database)
            finally:
                await engine.dispose()

        barrier = None
        arrivals = 0

        class RedemptionSession(AsyncSession):
            """Synchronize competing redemptions at the account update."""

            async def scalar(self, statement, *args, **kwargs):
                nonlocal arrivals
                if (
                    barrier is not None and isinstance(statement, Update)
                    and statement.table.name == account.name
                ):
                    arrivals += 1
                    await barrier.wait()
                return await super().scalar(statement, *args, **kwargs)

        async with account_clients(database, RedemptionSession) as clients:
            admin, user, factory, admin_id = clients
            async with _reject_audit_write(factory):
                _expect(await admin.post(ACCOUNTS, json=EMPLOYEE), 503)
            created = await admin.post(ACCOUNTS, json=EMPLOYEE)
            _expect(created, 201)
            employee_id = UUID(created.json()["account"]["id"])
            identifier = EMPLOYEE["employee_identifier"]
            reset_path = f"{ACCOUNTS}/{employee_id}/reset"
            disable_path = f"{ACCOUNTS}/{employee_id}/disable"
            for path in (reset_path, disable_path):
                async with _reject_audit_write(factory):
                    _expect(await admin.post(path), 503)
            async with factory.begin() as session:
                await session.execute(update(password_setup_token).where(
                    password_setup_token.c.account_id == employee_id,
                ).values(expires_at=now() - 1))
            first_password, second_password = (
                token_urlsafe(24), token_urlsafe(24),
            )
            _expect(await _redeem(
                user, _setup_token(created), first_password,
            ), 400)
            _expect(await _sign_in(user, identifier, first_password), 401)

            superseded = await admin.post(reset_path)
            _expect(superseded, 200)
            current = await admin.post(reset_path)
            _expect(current, 200)
            token = _setup_token(current)
            _expect(await _redeem(
                user, _setup_token(superseded), first_password,
            ), 400)

            async with _reject_audit_write(factory):
                _expect(await _redeem(user, token, first_password), 503)
            _expect(await _sign_in(user, identifier, first_password), 401)

            passwords = (first_password, second_password)
            barrier = asyncio.Barrier(2)
            try:
                async with asyncio.timeout(20), asyncio.TaskGroup() as group:
                    tasks = [
                        group.create_task(_redeem(user, token, password))
                        for password in passwords
                    ]
            finally:
                barrier = None
            attempts = [task.result() for task in tasks]
            if arrivals != 2:
                pytest.fail("Both redemptions must reach the account update.")
            if sorted(item.status_code for item in attempts) != [204, 400]:
                pytest.fail("Exactly one concurrent redemption must succeed.")
            for result, password in zip(attempts, passwords, strict=True):
                expected = 200 if result.status_code == 204 else 401
                _expect(await _sign_in(user, identifier, password), expected)
            _expect(await _redeem(user, token, first_password), 400)

            async with factory() as session:
                updated_account = await session.scalar(
                    select(account.c.id).where(
                        account.c.id == employee_id,
                        account.c.password_hash.is_not(None),
                    ),
                )
                remaining_token = await session.scalar(select(
                    password_setup_token.c.account_id,
                ).where(password_setup_token.c.account_id == employee_id))
            if updated_account != employee_id or remaining_token is not None:
                pytest.fail("Redemption must set a password and use the token.")

            for path in (reset_path, disable_path):
                async with _reject_audit_write(factory):
                    _expect(await admin.post(path), 503)
            _expect(await user.get(f"{AUTH}/session"), 200)
            disabled = await admin.post(disable_path)
            _expect(disabled, 200)
            if disabled.json()["account"]["active"] is not False:
                pytest.fail("The employee must be inactive after disable.")
            _expect(await user.get(f"{AUTH}/session"), 401)
            winner = passwords[0 if attempts[0].status_code == 204 else 1]
            _expect(await _sign_in(user, identifier, winner), 401)

            async with factory() as session:
                result = await session.execute(select(
                    audit_event.c.action, audit_event.c.actor_id,
                    audit_event.c.outcome,
                ).where(audit_event.c.target_id == str(employee_id)))
                audit = sorted(tuple(row) for row in result)
            if audit != [
                ("account.create", str(admin_id), "succeeded"),
                ("account.disable", str(admin_id), "succeeded"),
                ("account.reset", str(admin_id), "succeeded"),
                ("account.reset", str(admin_id), "succeeded"),
                ("account.setup", str(employee_id), "succeeded"),
            ]:
                pytest.fail("Account actions did not have the expected audit.")

    asyncio.run(scenario())


def test_disable_retains_audited_employee_record(account_clients) -> None:
    """Run 57b5462fc2b749359cd3a0d23eab3fbf / TASK-002 / AC-004.

    Verify disable retains the identity, revokes access, and records audit.
    """
    async def scenario() -> None:
        async with account_clients() as (admin, user, factory, admin_id):
            created = await admin.post(ACCOUNTS, json=EMPLOYEE)
            _expect(created, 201)
            account = created.json()["account"]
            password = token_urlsafe(24)
            _expect(await _redeem(user, _setup_token(created), password), 204)
            _expect(await _sign_in(user, EMPLOYEE["employee_identifier"],
                                   password), 200)
            path = f"{ACCOUNTS}/{account['id']}/disable"
            disabled = await admin.post(path)
            _expect(disabled, 200)
            _expect(await admin.post(path), 409)
            _expect(await admin.post(f"{ACCOUNTS}/{admin_id}/disable"), 404)
            _expect(await user.get(f"{AUTH}/session"), 401)
            _expect(await _sign_in(user, EMPLOYEE["employee_identifier"],
                                   password), 401)
            listing = await admin.get(ACCOUNTS)
            _expect(listing, 200)
            inactive = {**account, "active": False}
            if disabled.json() != {"account": inactive}:
                pytest.fail("Disable did not confirm the inactive record.")
            if listing.json() != [inactive]:
                pytest.fail("Disabled account was not retained in the list.")
            async with factory() as session:
                actor = await session.scalar(
                    select(audit_event.c.actor_id).where(
                        audit_event.c.target_id == account["id"],
                        audit_event.c.action == "account.disable",
                    ),
                )
            if actor != str(admin_id):
                pytest.fail("Disable did not record the administrator audit.")

    asyncio.run(scenario())
