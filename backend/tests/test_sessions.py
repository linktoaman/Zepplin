"""Verify session and account access controls at the API boundary."""

import asyncio
import logging
from http.cookies import Morsel, SimpleCookie
from secrets import token_urlsafe

import pytest
from httpx import Response
from sqlalchemy import select

from backend.db.models import audit_event, auth_session
from backend.services.accounts import digest
from backend.tests.account_support import ACCOUNTS, AUTH, EMPLOYEE, ORIGIN
from backend.tests.account_support import expect as _expect
from backend.tests.account_support import redeem as _redeem
from backend.tests.account_support import setup_token as _setup_token
from backend.tests.account_support import sign_in as _sign_in

COOKIE = "__Host-zepplin_session"


def _session_cookie(response: Response) -> Morsel[str]:
    jar: SimpleCookie[str] = SimpleCookie()
    jar.load(response.headers["set-cookie"])
    if list(jar) != [COOKIE]:
        pytest.fail("Expected only the session cookie.")
    cookie = jar[COOKIE]
    if not cookie["secure"] or not cookie["httponly"]:
        pytest.fail("The session cookie must be Secure and HttpOnly.")
    if cookie["path"] != "/" or cookie["domain"]:
        pytest.fail("The session cookie must be host-only with path '/'.")
    if cookie["samesite"].lower() != "lax":
        pytest.fail("The session cookie must use SameSite=Lax.")
    return cookie


def test_denied_account_writes_leave_state_and_audit_unchanged(
    account_clients,
) -> None:
    """Run 57b5462fc2b749359cd3a0d23eab3fbf / TASK-004 / AC-007.

    Check unsigned and employee denial for create, reset and disable.
    """
    async def scenario() -> None:
        async with account_clients() as (admin, user, factory, admin_id):
            created = await admin.post(ACCOUNTS, json=EMPLOYEE)
            _expect(created, 201)
            employee = created.json()["account"]
            endpoint = f"{ACCOUNTS}/{employee['id']}"
            commands = (
                (ACCOUNTS, {**EMPLOYEE, "employee_identifier": "employee-02"}),
                (f"{endpoint}/reset", None),
                (f"{endpoint}/disable", None),
            )
            for path, body in commands:
                _expect(await user.post(path, json=body), 401)
            password = token_urlsafe(24)
            _expect(await _redeem(user, _setup_token(created), password), 204)
            signed_in = await _sign_in(
                user, EMPLOYEE["employee_identifier"], password,
            )
            _expect(signed_in, 200)
            user.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]
            for path, body in commands:
                _expect(await user.post(path, json=body), 403)

            listing = await admin.get(ACCOUNTS)
            _expect(listing, 200)
            if listing.json() != [employee]:
                pytest.fail("A denied mutation changed the account listing.")
            _expect(await user.get(f"{AUTH}/session"), 200)
            async with factory() as session:
                audit = await session.execute(select(
                    audit_event.c.action, audit_event.c.actor_id,
                    audit_event.c.target_id, audit_event.c.outcome,
                ))
                events = sorted(tuple(row) for row in audit)
            if events != [
                ("account.bootstrap", "operator", str(admin_id), "succeeded"),
                ("account.create", str(admin_id), employee["id"], "succeeded"),
                ("account.setup", employee["id"], employee["id"], "succeeded"),
            ]:
                pytest.fail("A denied mutation changed the account audit.")

    asyncio.run(scenario())


def test_csrf_cookie_revocation_and_redaction(
    account_clients, caplog: pytest.LogCaptureFixture,
) -> None:
    """Run 57b5462fc2b749359cd3a0d23eab3fbf / TASK-004 / AC-007.

    Check origin, session-bound CSRF, cookie safety and secret redaction.
    """
    caplog.set_level(logging.INFO)

    async def scenario() -> None:
        async with account_clients() as (admin, user, factory, _admin_id):
            created = await admin.post(ACCOUNTS, json=EMPLOYEE)
            _expect(created, 201)
            token, password = _setup_token(created), token_urlsafe(24)
            _expect(await _redeem(user, token, password), 204)
            signed_in = await _sign_in(
                user, EMPLOYEE["employee_identifier"], password,
            )
            _expect(signed_in, 200)
            cookie = _session_cookie(signed_in)
            session_token = cookie.value
            if not session_token or int(cookie["max-age"]) <= 0:
                pytest.fail("Sign-in must issue a nonempty session cookie.")
            csrf = signed_in.json()["csrf_token"]
            if not isinstance(csrf, str) or not csrf:
                pytest.fail("Sign-in must return a nonempty CSRF token.")
            employee = {
                "id": created.json()["account"]["id"], **EMPLOYEE,
                "role": "employee", "active": True,
            }
            identity = {"account": employee, "csrf_token": csrf}
            reloaded = await user.get(f"{AUTH}/session")
            _expect(reloaded, 200)
            for response in (signed_in, reloaded):
                if response.json() != identity:
                    pytest.fail("Expected only public identity and CSRF.")
                if session_token in response.text:
                    pytest.fail("An identity body exposed the cookie token.")
            sign_out = f"{AUTH}/sign-out"
            for headers in (
                {},
                {"X-CSRF-Token": admin.headers["X-CSRF-Token"]},
                {"X-CSRF-Token": csrf, "Origin": "https://other.invalid"},
                {"X-CSRF-Token": csrf, "Origin": ORIGIN,
                 "Sec-Fetch-Site": "cross-site"},
            ):
                _expect(await user.post(sign_out, headers=headers), 403)
                _expect(await user.get(f"{AUTH}/session"), 200)
            removed = await user.post(
                sign_out, headers={"X-CSRF-Token": csrf},
            )
            _expect(removed, 204)
            if _session_cookie(removed)["max-age"] != "0":
                pytest.fail("Sign-out must expire the session cookie.")
            if COOKIE in user.cookies:
                pytest.fail("Sign-out must remove the client's cookie.")
            _expect(await user.get(f"{AUTH}/session", headers={
                "Cookie": f"{COOKIE}={session_token}",
            }), 401)
            async with factory() as session:
                revoked = await session.scalar(select(
                    auth_session.c.digest,
                ).where(auth_session.c.digest == digest(session_token)))
            if revoked is not None:
                pytest.fail("Sign-out left the revoked session in storage.")

            failed_setup = await _redeem(user, token, password)
            _expect(failed_setup, 400)
            malformed = await user.post(f"{AUTH}/password-setup", json={
                "token": token, "password": {"submitted": password},
            })
            _expect(malformed, 422)
            invalid_field_message = "Invalid or missing value."
            if malformed.json() != {
                "code": "validation_error", "message": "Invalid input.",
                "fields": {"password": invalid_field_message},
            }:
                pytest.fail("Expected a redacted password validation error.")
            listing = await admin.get(ACCOUNTS)
            _expect(listing, 200)
            if listing.json() != [employee]:
                pytest.fail("Expected only the public account in the listing.")
            for output in (
                listing.text, failed_setup.text, malformed.text, caplog.text,
            ):
                if any(secret in output for secret in (
                    token, digest(token), password, session_token, csrf,
                )):
                    pytest.fail("A response or log exposed a secret.")

    asyncio.run(scenario())
