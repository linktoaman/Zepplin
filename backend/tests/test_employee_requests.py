"""Verify validation, ownership, and correction for employee requests."""

from asyncio import run
from contextlib import asynccontextmanager
from secrets import token_urlsafe
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert, select, update

from backend.api.main import create_app
from backend.db.connection import DatabaseSettings
from backend.db.models import audit_event, leave_requests, leave_types
from backend.services.accounts import AccountInput, bootstrap_admin
from backend.services.sessions import AuthSettings
from backend.tests.account_support import (
    ACCOUNTS,
    ORIGIN,
    expect,
    redeem,
    setup_token,
    sign_in,
)

REQUESTS = "/api/v1/requests"
TYPES = "/api/v1/leave-types"
NOT_FOUND = {"code": "not_found", "message": "Request is unavailable."}
CONFLICT = {"code": "conflict", "message": "Request is no longer Pending."}


def _equal(actual: object, expected: object) -> None:
    if actual != expected:
        pytest.fail(f"Expected {expected!r}, got {actual!r}.")


async def _sign_in(client: AsyncClient, identifier: str, password: str):
    response = await sign_in(client, identifier, password)
    expect(response, 200)
    identity = response.json()
    client.headers["X-CSRF-Token"] = identity["csrf_token"]
    return identity["account"]["id"]


async def _activate(admin: AsyncClient, client: AsyncClient, name: str):
    response = await admin.post(ACCOUNTS, json={
        "employee_identifier": name, "display_name": name.title(),
    })
    expect(response, 201)
    password = token_urlsafe(24)
    expect(await redeem(client, setup_token(response), password), 204)
    return await _sign_in(client, name, password)


@pytest.fixture
def leave_portal(tmp_path):
    """Provide four independent cookie jars and an isolated leave catalog."""
    @asynccontextmanager
    async def portal():
        app = create_app(
            tmp_path,
            database_settings=DatabaseSettings(
                database_url=None,
                database_sqlite_path=tmp_path / "employee-requests.db",
            ),
            authentication_settings=AuthSettings(auth_origin=ORIGIN),
        )
        async with app.router.lifespan_context(app):
            factory = app.state.session_factory
            password = token_urlsafe(24)
            await bootstrap_admin(factory, AccountInput(
                employee_identifier="admin-01", display_name="Administrator",
            ), password)
            transport = ASGITransport(app=app)

            def client():
                return AsyncClient(
                    transport=transport, base_url=ORIGIN,
                    headers={"Origin": ORIGIN},
                )

            async with (
                client() as admin, client() as owner,
                client() as peer, client() as anonymous,
            ):
                await _sign_in(admin, "admin-01", password)
                owner_id = await _activate(admin, owner, "owner-01")
                peer_id = await _activate(admin, peer, "peer-01")
                type_id = uuid4()
                async with factory.begin() as session:
                    await session.execute(insert(leave_types).values(
                        id=type_id, label="Annual leave", active=True,
                    ))
                yield admin, owner, peer, anonymous, factory, owner_id, {
                    "leave_type_id": str(type_id),
                    "start_date": "2028-02-29",
                    "end_date": "2028-02-29",
                }, peer_id

    return portal


async def _submit(client: AsyncClient, payload: dict):
    response = await client.post(REQUESTS, json=payload)
    expect(response, 201)
    return response.json()


async def _detail(client: AsyncClient, reference: str):
    response = await client.get(f"{REQUESTS}/{reference}")
    expect(response, 200)
    return response.json()


def test_employee_payload_validation_and_identical_ranges(leave_portal):
    """Run f59e971cbde147ffb3998230d92b757a, TASK-004, AC-007.

    Check valid calendar dates, optional notes, and rejected extra fields.
    """
    async def scenario():
        async with leave_portal() as portal:
            _, owner, _, _, _, _, dates, peer_id = portal
            cases = (
                ({"start_date": "2028-02-30"}, {
                    "start_date": "Enter a valid start date (YYYY-MM-DD).",
                }),
                ({"end_date": "2028-02-29T00:00:00Z"}, {
                    "end_date": "Enter a valid end date (YYYY-MM-DD).",
                }),
                ({"end_date": "2028-02-28"}, {
                    "end_date": "End date must be on or after start date.",
                }),
                ({"employee_id": peer_id}, {}),
                ({"status": "Approved"}, {}),
            )
            for changes, fields in cases:
                response = await owner.post(REQUESTS, json=dates | changes)
                expect(response, 422)
                error = {
                    "code": "validation_error", "message": "Invalid input.",
                }
                if fields:
                    error["fields"] = fields
                _equal(response.json(), error)
            history = await owner.get(REQUESTS)
            expect(history, 200)
            _equal(history.json(), [])

            first = await _submit(owner, dates)
            second = await _submit(owner, dates)
            _equal(len({first["id"], second["id"]}), 2)
            for record in (first, second):
                _equal(record, {
                    "id": record["id"],
                    "leave_type": {
                        "id": dates["leave_type_id"], "label": "Annual leave",
                    },
                    "start_date": dates["start_date"],
                    "end_date": dates["end_date"],
                    "note": None, "status": "Pending", "source": "native",
                })
                _equal(await _detail(owner, record["id"]), record)

    run(scenario())


def test_employee_routes_hide_other_accounts_requests(leave_portal):
    """Run f59e971cbde147ffb3998230d92b757a, TASK-004, AC-007.

    Check role, anonymous, and mutual cross-account denial without mutation.
    """
    async def scenario():
        async with leave_portal() as portal:
            admin, owner, peer, anonymous, _, _, dates, _ = portal
            first = await _submit(owner, dates)
            second = await _submit(peer, dates)
            first_path = f"{REQUESTS}/{first['id']}"
            for actor, status in ((anonymous, 401), (admin, 403)):
                for path in (TYPES, REQUESTS, first_path):
                    expect(await actor.get(path), status)
                expect(await actor.post(REQUESTS, json=dates), status)
                expect(await actor.post(f"{first_path}/withdraw"), status)

            for actor, own, other in (
                (owner, first, second), (peer, second, first),
            ):
                history = await actor.get(REQUESTS)
                expect(history, 200)
                _equal([item["id"] for item in history.json()], [own["id"]])
                for reference in (other["id"], f"LR-{uuid4()}"):
                    path = f"{REQUESTS}/{reference}"
                    for response in (
                        await actor.get(path),
                        await actor.post(f"{path}/withdraw"),
                    ):
                        expect(response, 404)
                        _equal(response.json(), NOT_FOUND)
            _equal(await _detail(owner, first["id"]), first)
            _equal(await _detail(peer, second["id"]), second)

    run(scenario())


def test_committed_withdrawal_and_reapplication(leave_portal):
    """Run f59e971cbde147ffb3998230d92b757a, TASK-004, AC-007.

    Check each status gate, the audit, and retention after correction.
    """
    async def scenario():
        async with leave_portal() as portal:
            _, owner, _, _, factory, owner_id, dates, _ = portal
            original = await _submit(owner, dates | {"note": "Original note"})
            original_path = f"{REQUESTS}/{original['id']}"
            response = await owner.post(f"{original_path}/withdraw")
            expect(response, 200)
            withdrawn = original | {"status": "Withdrawn"}
            _equal(response.json(), withdrawn)

            terminal = [withdrawn]
            for status in ("Approved", "Declined"):
                record = await _submit(owner, dates)
                async with factory.begin() as session:
                    await session.execute(update(leave_requests).where(
                        leave_requests.c.id == UUID(record["id"][3:]),
                    ).values(status=status))
                terminal.append(record | {"status": status})

            for record in terminal:
                reference = record["id"]
                _equal(await _detail(owner, reference), record)
                stale = await owner.post(f"{REQUESTS}/{reference}/withdraw")
                expect(stale, 409)
                _equal(stale.json(), CONFLICT)
                _equal(await _detail(owner, reference), record)

            corrected = await _submit(owner, dates | {
                "end_date": "2028-03-01", "note": "Corrected note",
            })
            _equal(len({original["id"], corrected["id"]}), 2)
            _equal(await _detail(owner, corrected["id"]), original | {
                "id": corrected["id"],
                "end_date": "2028-03-01", "note": "Corrected note",
            })
            _equal(await _detail(owner, original["id"]), withdrawn)
            history = await owner.get(REQUESTS)
            expect(history, 200)
            _equal({item["id"]: item["status"] for item in history.json()}, {
                **{item["id"]: item["status"] for item in terminal},
                corrected["id"]: "Pending",
            })

            columns = audit_event.c
            async with factory() as session:
                entries = await session.execute(select(
                    columns.actor_id, columns.target_id, columns.outcome,
                ).where(columns.action == "leave.withdraw"))
                _equal(entries.all(), [
                    (owner_id, original["id"][3:], "succeeded"),
                ])

    run(scenario())
