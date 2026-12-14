"""Exercise administrative leave review against the migrated database."""

from asyncio import run
from datetime import UTC, date, datetime
from secrets import token_urlsafe
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import insert, select

from backend.api.admin_requests import DecisionInput, _public_detail
from backend.db.models import account, audit_event, leave_requests, leave_types
from backend.services import leave
from backend.tests.account_support import (
    ACCOUNTS,
    EMPLOYEE,
    expect,
    redeem,
    setup_token,
    sign_in,
)

REQUESTS = "/api/v1/admin/requests"
EMPLOYEE_REQUESTS = "/api/v1/requests"


def _equal(actual: object, expected: object) -> None:
    if actual != expected:
        pytest.fail(f"Expected {expected!r}, got {actual!r}.")


async def _seed_review(factory):
    owner_id, peer_id, annual_id, other_type_id = (uuid4() for _ in range(4))
    async with factory.begin() as session:
        await session.execute(insert(account), [
            {"id": owner_id, **EMPLOYEE},
            {
                "id": peer_id,
                "employee_identifier": "peer",
                "display_name": "Peer",
            },
        ])
        await session.execute(insert(leave_types), [
            {"id": annual_id, "label": "Annual"},
            {"id": other_type_id, "label": "Other"},
        ])

        async def add(number, start, end, status="Pending", **overrides):
            row = {
                "id": UUID(int=number),
                "employee_id": owner_id,
                "leave_type_id": annual_id,
                "start_date": date(2028, 5, start),
                "end_date": date(2028, 5, end),
                "status": status,
                "note": "Private note",
                "created_at": datetime(2028, 4, 1, tzinfo=UTC),
            }
            await session.execute(insert(leave_requests).values(
                row | overrides,
            ))

        await add(40, 10, 12)
        await add(30, 8, 10, "Approved", source="legacy",
                  leave_type_id=other_type_id)
        await add(20, 12, 14)
        await add(10, 13, 14)
        await add(25, 11, 11, "Approved")
        await add(15, 9, 13, "Approved")
        await add(50, 10, 12, "Declined")
        await add(60, 10, 12, "Withdrawn")
        await add(70, 1, 9, "Approved")
        await add(1, 10, 12, employee_id=peer_id,
                  created_at=datetime(2028, 4, 2, tzinfo=UTC))
    return owner_id, peer_id, annual_id, other_type_id


def _reference(number: int) -> str:
    return f"LR-{UUID(int=number)}"


def test_overlap_projection() -> None:
    """Run f9b26515facd4af7b145ae0ab64c6935, TASK-001, AC-001.

    Check the derived flag and summary-only projection of a matching row.
    """
    summary = leave.EmployeeRequestSummary(
        id=UUID(int=2), leave_type_id=UUID(int=3), leave_type_label="Annual",
        start_date=date(2028, 5, 10), end_date=date(2028, 5, 12),
        status="Pending",
    )
    employee = leave.RequestEmployee(id=UUID(int=4), display_name="Employee")
    detail = leave.AdminRequestDetail(
        **summary.model_dump(), employee=employee,
        note="Private", source="native", overlaps=[],
    )
    _equal(_public_detail(detail).has_overlap, False)
    match = detail.model_copy(update={"id": UUID(int=1), "note": "Hidden"})
    review = _public_detail(detail.model_copy(update={"overlaps": [match]}))
    _equal(review.has_overlap, True)
    _equal(review.overlaps[0].model_dump(mode="json"), {
        "id": _reference(1),
        "leave_type": {"id": str(UUID(int=3)), "label": "Annual"},
        "start_date": "2028-05-10", "end_date": "2028-05-12",
        "status": "Pending",
    })


def test_decision_input() -> None:
    """Run f9b26515facd4af7b145ae0ab64c6935, TASK-001, AC-002.

    Check that only approval and decline are accepted as action inputs.
    """
    for status in ("Approved", "Declined"):
        _equal(DecisionInput.model_validate({"status": status}).status, status)
    for invalid in ({}, {"status": "Pending"}, {"status": "Withdrawn"}):
        with pytest.raises(ValidationError):
            DecisionInput.model_validate(invalid)


def test_pending_queue_and_live_overlap(account_clients) -> None:
    """FEAT-002, TASK-003, AC-005 (also TASK-001, AC-001).

    Verify inclusive overlap, exclusions, and live API reconciliation.
    """
    async def scenario() -> None:
        async with account_clients() as (admin, _, factory, _admin_id):
            owner, peer, annual, other = await _seed_review(factory)
            owner_identity = {"id": str(owner), "display_name": "Employee"}
            peer_identity = {"id": str(peer), "display_name": "Peer"}

            def summary(
                number, start, end, status="Pending", *, legacy=False,
            ):
                return {
                    "id": _reference(number),
                    "leave_type": {
                        "id": str(other if legacy else annual),
                        "label": "Other" if legacy else "Annual",
                    },
                    "start_date": f"2028-05-{start:02}",
                    "end_date": f"2028-05-{end:02}",
                    "status": status,
                }

            selected = summary(40, 10, 12) | {"employee": owner_identity}
            queue = await admin.get(REQUESTS)
            expect(queue, 200)
            _equal(queue.json(), [
                summary(1, 10, 12) | {"employee": peer_identity},
                selected,
                summary(20, 12, 14) | {"employee": owner_identity},
                summary(10, 13, 14) | {"employee": owner_identity},
            ])

            path = f"{REQUESTS}/{_reference(40)}"
            detail = selected | {"note": "Private note", "source": "native"}
            response = await admin.get(path)
            expect(response, 200)
            _equal(response.json(), detail | {
                "has_overlap": True,
                "overlaps": [
                    summary(30, 8, 10, "Approved", legacy=True),
                    summary(25, 11, 11, "Approved"),
                    summary(20, 12, 14),
                    summary(15, 9, 13, "Approved"),
                ],
            })

            terminal = await admin.get(f"{REQUESTS}/{_reference(30)}")
            expect(terminal, 200)
            legacy = summary(30, 8, 10, "Approved", legacy=True)
            _equal(terminal.json(), legacy | {
                "employee": owner_identity,
                "note": "Private note",
                "source": "legacy",
                "has_overlap": False,
                "overlaps": [],
            })

            removed = await admin.post(
                f"{REQUESTS}/{_reference(20)}/decision",
                json={"status": "Declined"},
            )
            expect(removed, 200)
            refreshed = await admin.get(path)
            expect(refreshed, 200)
            _equal(refreshed.json(), detail | {
                "has_overlap": True,
                "overlaps": [
                    summary(30, 8, 10, "Approved", legacy=True),
                    summary(25, 11, 11, "Approved"),
                    summary(15, 9, 13, "Approved"),
                ],
            })

    run(scenario())


@pytest.mark.parametrize(("status", "action", "other_status"), [
    ("Approved", "leave.approve", "Declined"),
    ("Declined", "leave.decline", "Approved"),
])
def test_one_committed_admin_decision(
    account_clients, status, action, other_status,
) -> None:
    """FEAT-002, TASK-003, AC-005 (also TASK-001, AC-002).

    Check decision access, validation, committed visibility, and one audit.
    """
    async def scenario() -> None:
        async with account_clients() as (admin, user, factory, admin_id):
            created = await admin.post(ACCOUNTS, json=EMPLOYEE)
            expect(created, 201)
            employee_id = created.json()["account"]["id"]
            request_id, type_id = uuid4(), uuid4()
            async with factory.begin() as session:
                await session.execute(insert(leave_types).values(
                    id=type_id, label="Annual",
                ))
                await session.execute(insert(leave_requests).values(
                    id=request_id, employee_id=UUID(employee_id),
                    leave_type_id=type_id, start_date=date(2028, 5, 10),
                    end_date=date(2028, 5, 10), source="legacy",
                ))

            path = f"{REQUESTS}/LR-{request_id}"
            decision = f"{path}/decision"
            payload = {"status": status}
            for endpoint in (REQUESTS, path):
                expect(await user.get(endpoint), 401)
            expect(await user.post(decision, json=payload), 401)

            password = token_urlsafe(24)
            expect(await redeem(user, setup_token(created), password), 204)
            signed_in = await sign_in(
                user, EMPLOYEE["employee_identifier"], password,
            )
            expect(signed_in, 200)
            user.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]
            for endpoint in (REQUESTS, path):
                expect(await user.get(endpoint), 403)
            expect(await user.post(decision, json=payload), 403)
            expect(await admin.post(decision, json=payload, headers={
                "X-CSRF-Token": "invalid",
            }), 403)
            for invalid in (
                {},
                {"status": "Withdrawn"},
                payload | {"note": "x"},
            ):
                response = await admin.post(decision, json=invalid)
                expect(response, 422)
                _equal(response.json()["code"], "validation_error")

            missing = f"{REQUESTS}/LR-{uuid4()}"
            expect(await admin.get(missing), 404)
            expect(await admin.post(f"{missing}/decision", json=payload), 404)

            pending = await admin.get(path)
            expect(pending, 200)
            _equal(pending.json()["status"], "Pending")
            response = await admin.post(decision, json=payload)
            expect(response, 200)
            expected = pending.json() | {"status": status}
            _equal(response.json(), expected)

            queue = await admin.get(REQUESTS)
            expect(queue, 200)
            _equal(queue.json(), [])
            stale = await admin.post(decision, json={"status": other_status})
            expect(stale, 409)
            _equal(stale.json()["code"], "conflict")
            persisted = await admin.get(path)
            expect(persisted, 200)
            _equal(persisted.json(), expected)

            columns = audit_event.c
            async with factory() as session:
                entries = await session.execute(select(
                    columns.actor_id, columns.action, columns.outcome,
                ).where(columns.target_id == str(request_id)))
                _equal(entries.all(), [(str(admin_id), action, "succeeded")])

    run(scenario())


@pytest.mark.parametrize("status", ["Approved", "Declined"])
def test_same_day_overlap_is_advisory(account_clients, status: str) -> None:
    """FEAT-002, TASK-003, AC-005: allow same-day submissions and decisions.

    Re-read the detail after declining its only overlap to clear the flag.
    """
    async def scenario() -> None:
        async with account_clients() as (admin, employee, factory, _):
            created = await admin.post(ACCOUNTS, json=EMPLOYEE)
            expect(created, 201)
            password = token_urlsafe(24)
            token = setup_token(created)
            expect(await redeem(employee, token, password), 204)
            signed_in = await sign_in(
                employee, EMPLOYEE["employee_identifier"], password,
            )
            expect(signed_in, 200)
            employee.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]
            type_id = uuid4()
            async with factory.begin() as session:
                await session.execute(insert(leave_types).values(
                    id=type_id, label="Annual",
                ))

            payload = {
                "leave_type_id": str(type_id),
                "start_date": "2028-05-10",
                "end_date": "2028-05-10",
            }
            first = await employee.post(EMPLOYEE_REQUESTS, json=payload)
            expect(first, 201)
            second = await employee.post(EMPLOYEE_REQUESTS, json=payload)
            expect(second, 201)
            first_path = f"{REQUESTS}/{first.json()['id']}"
            second_path = f"{REQUESTS}/{second.json()['id']}"
            review = await admin.get(second_path)
            expect(review, 200)
            _equal(review.json()["has_overlap"], True)
            _equal(review.json()["overlaps"], [{
                "id": first.json()["id"],
                "leave_type": {"id": str(type_id), "label": "Annual"},
                "start_date": payload["start_date"],
                "end_date": payload["end_date"],
                "status": "Pending",
            }])

            decision_target = second_path if status == "Approved" else first_path
            decided = await admin.post(
                f"{decision_target}/decision", json={"status": status},
            )
            expect(decided, 200)
            _equal(decided.json()["status"], status)
            refreshed = await admin.get(second_path)
            expect(refreshed, 200)
            _equal(refreshed.json(), review.json() | {
                "status": "Approved" if status == "Approved" else "Pending",
                "has_overlap": False, "overlaps": [],
            })

    run(scenario())
