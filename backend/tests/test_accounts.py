"""Exercise account lifecycle contracts against the migrated database."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import select

from backend.api.main import create_app
from backend.db.connection import DatabaseSettings
from backend.db.models import audit_event
from backend.services.accounts import AccountInput, bootstrap_admin
from backend.services.sessions import AuthSettings

ORIGIN = "https://portal.invalid"
AUTH = "/api/v1/auth"
ACCOUNTS = "/api/v1/admin/accounts"
EMPLOYEE = {"employee_identifier": "employee-01", "display_name": "Employee"}


def _expect(response: Response, status: int) -> None:
    if response.status_code != status:
        pytest.fail(f"Expected HTTP {status}, got {response.status_code}.")
    if response.headers.get("cache-control") != "no-store":
        pytest.fail("A sensitive response is missing no-store.")


def _setup_token(response: Response) -> str:
    link = urlsplit(response.json()["setup_url"])
    if (
        f"{link.scheme}://{link.netloc}" != ORIGIN
        or link.path != "/password-setup" or link.query
    ):
        pytest.fail("Expected a same-origin fragment-only setup link.")
    return parse_qs(link.fragment)["token"][0]


async def _sign_in(
    client: AsyncClient, identifier: str, password: str,
) -> Response:
    return await client.post(f"{AUTH}/sign-in", json={
        "identifier": identifier, "password": password,
    })


async def _redeem(
    client: AsyncClient, token: str, password: str,
) -> Response:
    return await client.post(f"{AUTH}/password-setup", json={
        "token": token, "password": password,
    })


@asynccontextmanager
async def _clients(tmp_path: Path):
    app = create_app(
        tmp_path,
        database_settings=DatabaseSettings(
            database_url=None, database_sqlite_path=tmp_path / "accounts.db",
        ),
        authentication_settings=AuthSettings(auth_origin=ORIGIN),
    )
    async with app.router.lifespan_context(app):
        factory = app.state.session_factory
        password = token_urlsafe(24)
        admin_id = await bootstrap_admin(factory, AccountInput(
            employee_identifier="admin-01", display_name="Administrator",
        ), password)
        transport = ASGITransport(app=app)
        params = {
            "transport": transport, "base_url": ORIGIN,
            "headers": {"Origin": ORIGIN},
        }
        async with (
            AsyncClient(**params) as admin,
            AsyncClient(**params) as user,
        ):
            signed_in = await _sign_in(admin, "admin-01", password)
            _expect(signed_in, 200)
            admin.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]
            yield admin, user, factory, admin_id


def test_setup_reset_and_session_lifecycle(tmp_path: Path) -> None:
    """Run 57b5462fc2b749359cd3a0d23eab3fbf / TASK-002 / AC-003.

    Verify one-time fragment links, supersession, and session lifecycle.
    """
    async def scenario() -> None:
        async with _clients(tmp_path) as (admin, user, _factory, _admin_id):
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


def test_disable_retains_audited_employee_record(tmp_path: Path) -> None:
    """Run 57b5462fc2b749359cd3a0d23eab3fbf / TASK-002 / AC-004.

    Verify disable retains the identity, revokes access, and records audit.
    """
    async def scenario() -> None:
        async with _clients(tmp_path) as (admin, user, factory, admin_id):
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
