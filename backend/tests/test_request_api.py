"""Exercise employee leave contracts through the public HTTP interface."""

from asyncio import run
from datetime import UTC, datetime
from secrets import token_urlsafe
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, insert, select, update

from backend.db.models import audit_event, leave_requests, leave_types
from backend.tests.account_support import (
    ACCOUNTS,
    EMPLOYEE,
    expect,
    redeem,
    setup_token,
    sign_in,
)

REQUESTS = "/api/v1/requests"
TYPES = "/api/v1/leave-types"
ACTIVE_TYPE = uuid4()
RETIRED_TYPE = uuid4()
SUBMISSION = {
    "leave_type_id": str(ACTIVE_TYPE),
    "start_date": "2026-12-14",
    "end_date": "2026-12-14",
}


def _check_equal(actual: object, expected: object) -> None:
    if actual != expected:
        pytest.fail(f"Expected {expected!r}, got {actual!r}.")


async def _employee(
    admin: AsyncClient, user: AsyncClient, identifier: str,
) -> None:
    created = await admin.post(ACCOUNTS, json={
        **EMPLOYEE, "employee_identifier": identifier,
    })
    expect(created, 201)
    password = token_urlsafe(24)
    user.cookies.clear()
    expect(await redeem(user, setup_token(created), password), 204)
    signed_in = await sign_in(user, identifier, password)
    expect(signed_in, 200)
    user.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]


async def _catalog(factory) -> None:
    async with factory.begin() as session:
        await session.execute(insert(leave_types), [
            {"id": ACTIVE_TYPE, "label": "Annual", "active": True},
            {"id": RETIRED_TYPE, "label": "Retired", "active": False},
        ])


def test_committed_employee_request_contract(account_clients) -> None:
    """Run f59e971cbde147ffb3998230d92b757a, TASK-002, AC-003.

    Verify current response shapes, ordering, and owner isolation.
    """
    async def scenario() -> None:
        async with account_clients() as (admin, user, factory, _admin_id):
            expect(await user.get(TYPES), 401)
            expect(await admin.get(REQUESTS), 403)
            await _employee(admin, user, "owner")
            await _catalog(factory)
            catalog = await user.get(TYPES)
            expect(catalog, 200)
            option = {"id": str(ACTIVE_TYPE), "label": "Annual"}
            _check_equal(catalog.json(), [option])

            created = await user.post(REQUESTS, json={
                **SUBMISSION, "note": "  Private note  ",
            })
            expect(created, 201)
            reference = created.json()["id"]
            _check_equal(reference.startswith("LR-"), True)
            summary = {
                "id": reference, "leave_type": option,
                "start_date": SUBMISSION["start_date"],
                "end_date": SUBMISSION["end_date"], "status": "Pending",
            }
            detail = {**summary, "note": "Private note", "source": "native"}
            _check_equal(created.json(), detail)

            path = f"{REQUESTS}/{reference}"
            reloaded = await user.get(path)
            expect(reloaded, 200)
            _check_equal(reloaded.json(), detail)
            expect(await user.post(f"{path}/withdraw", headers={
                "X-CSRF-Token": "invalid",
            }), 403)
            withdrawn = await user.post(f"{path}/withdraw")
            expect(withdrawn, 200)
            _check_equal(withdrawn.json(), {**detail, "status": "Withdrawn"})
            _check_equal((await user.get(path)).json(), withdrawn.json())

            newer = await user.post(REQUESTS, json=SUBMISSION)
            tied = await user.post(REQUESTS, json=SUBMISSION)
            expect(newer, 201)
            expect(tied, 201)
            newer_id, tied_id = newer.json()["id"], tied.json()["id"]
            async with factory.begin() as session:
                await session.execute(update(leave_requests).values(
                    created_at=datetime(2026, 12, 14, tzinfo=UTC),
                ))
                await session.execute(update(leave_requests).where(
                    leave_requests.c.id == UUID(reference[3:]),
                ).values(created_at=datetime(2026, 12, 13, tzinfo=UTC)))
                await session.execute(update(leave_requests).where(
                    leave_requests.c.id == UUID(tied_id[3:]),
                ).values(status="Approved", source="legacy"))
                await session.execute(update(leave_types).values(active=False))

            listed = await user.get(REQUESTS)
            expect(listed, 200)
            expected_new = sorted([
                {**summary, "id": newer_id},
                {**summary, "id": tied_id, "status": "Approved"},
            ], key=lambda item: item["id"], reverse=True)
            _check_equal(listed.json(), [
                *expected_new, {**summary, "status": "Withdrawn"},
            ])
            imported = await user.get(f"{REQUESTS}/{tied_id}")
            expect(imported, 200)
            _check_equal(imported.json(), {
                **summary, "id": tied_id, "status": "Approved",
                "note": None, "source": "legacy",
            })
            _check_equal((await user.get(TYPES)).json(), [])

            await _employee(admin, user, "other")
            unknown = f"{REQUESTS}/LR-{uuid4()}"
            for suffix, method in (("", user.get), ("/withdraw", user.post)):
                hidden = await method(f"{path}{suffix}")
                missing = await method(f"{unknown}{suffix}")
                malformed = await method(f"{REQUESTS}/invalid{suffix}")
                for response in (hidden, missing, malformed):
                    expect(response, 404)
                    _check_equal(response.json(), {
                        "code": "not_found",
                        "message": "Request is unavailable.",
                    })
            _check_equal((await user.get(REQUESTS)).json(), [])

    run(scenario())


def test_validation_and_stale_withdrawal_contract(account_clients) -> None:
    """Run f59e971cbde147ffb3998230d92b757a, TASK-002, AC-004.

    Verify safe field errors and no extra writes on a stale withdrawal.
    """
    async def scenario() -> None:
        async with account_clients() as (admin, user, factory, _admin_id):
            await _employee(admin, user, "owner")
            await _catalog(factory)
            cases = [
                ({}, {
                    "leave_type_id": "Select a leave type.",
                    "start_date": "Enter a start date.",
                    "end_date": "Enter an end date.",
                }),
                ({**SUBMISSION, "start_date": "2026-02-30"}, {
                    "start_date": "Enter a valid start date (YYYY-MM-DD).",
                }),
                ({**SUBMISSION, "end_date": "2026-12-13"}, {
                    "end_date": "End date must be on or after start date.",
                }),
                ({**SUBMISSION, "leave_type_id": str(RETIRED_TYPE)}, {
                    "leave_type_id": "Select an active leave type.",
                }),
            ]
            for payload, fields in cases:
                invalid = await user.post(REQUESTS, json=payload)
                expect(invalid, 422)
                _check_equal(invalid.json(), {
                    "code": "validation_error", "message": "Invalid input.",
                    "fields": fields,
                })
            _check_equal((await user.get(REQUESTS)).json(), [])

            created = await user.post(REQUESTS, json=SUBMISSION)
            expect(created, 201)
            reference = created.json()["id"]
            path = f"{REQUESTS}/{reference}/withdraw"
            first = await user.post(path)
            expect(first, 200)
            stale = await user.post(path)
            expect(stale, 409)
            _check_equal(stale.json(), {
                "code": "conflict", "message": "Request is no longer Pending.",
            })
            detail = await user.get(f"{REQUESTS}/{reference}")
            expect(detail, 200)
            _check_equal(detail.json(), first.json())
            async with factory() as session:
                count = await session.scalar(
                    select(func.count()).select_from(audit_event).where(
                        audit_event.c.target_id == reference[3:],
                        audit_event.c.action == "leave.withdraw",
                    ),
                )
            _check_equal(count, 1)

    run(scenario())
