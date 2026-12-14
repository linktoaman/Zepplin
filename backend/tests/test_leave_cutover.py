"""Rehearse leave cutover with synthetic data and an isolated database."""

from asyncio import run
from dataclasses import replace
from datetime import date
from io import StringIO
from secrets import token_urlsafe
from unittest import TestCase
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import (
    account,
    audit_event,
    import_lineage,
    leave_requests,
    leave_types,
)
from backend.services.cutover import (
    CutoverMode,
    CutoverOptions,
    CutoverReport,
    run_cutover,
    validate_cutover,
)
from backend.tests.account_support import (
    ACCOUNTS,
    EMPLOYEE,
    expect,
    redeem,
    setup_token,
    sign_in,
)

_CHECK = TestCase()
_HEADER = (
    "source_key,employee_identifier,leave_type,start_date,end_date,status"
)
_PENDING = "review,owner,annual,2028-05-10,2028-05-12,waiting\n"
_WITHDRAW = "withdraw,owner,annual,2028-05-01,2028-05-02,waiting\n"
_APPROVED = "boundary,owner,annual,2028-05-08,2028-05-10,accepted\n"
_OLD = "expired,owner,annual,2028-05-08,2028-05-09,accepted\n"
_EMPLOYEE_REQUESTS = "/api/v1/requests"
_ADMIN_REQUESTS = "/api/v1/admin/requests"


async def _options(factory, owner: UUID | None = None) -> CutoverOptions:
    leave_type_id = uuid4()
    async with factory.begin() as session:
        if owner is None:
            owner = uuid4()
            await session.execute(insert(account).values(
                id=owner, employee_identifier="owner", display_name="Owner",
            ))
        await session.execute(insert(leave_types).values(
            id=leave_type_id, label="Annual",
        ))
    return CutoverOptions(
        source_namespace="synthetic-tracker",
        cutover_date="2028-05-10",
        statuses={
            "waiting": "Pending", "accepted": "Approved",
            "refused": "Declined", "removed": "Withdrawn",
        },
        employees={"owner": (owner,)},
        leave_types={"annual": (leave_type_id,)},
    )


async def _cutover(
    factory, options: CutoverOptions, mode: CutoverMode, rows: str,
    *, pre_launch: bool = True,
) -> CutoverReport:
    return await run_cutover(
        factory, mode, StringIO(f"{_HEADER}\n{rows}", newline=""), options,
        actor_id="rehearsal-operator", run_id=uuid4(), pre_launch=pre_launch,
    )


async def _lineage_ids(factory):
    async with factory() as session:
        rows = await session.execute(select(
            import_lineage.c.source_key, import_lineage.c.request_id,
        ))
        return {row.source_key: row.request_id for row in rows}


async def _check_audits(factory, expected):
    async with factory() as session:
        rows = await session.execute(select(
            audit_event.c.target_id, audit_event.c.outcome,
        ).where(audit_event.c.action == "leave_cutover_import"))
        _CHECK.assertCountEqual(list(rows.tuples()), expected)


@pytest.mark.parametrize("header", [
    _HEADER.replace("source_key", "legacy_id"),
    _HEADER + ",status",
    _HEADER + ",unsupported",
])
def test_normalized_header_contract(header):
    """FEAT-003 TASK-003 AC-005: Reject non-contract CSV headers."""
    session = AsyncMock(spec=AsyncSession)
    options = CutoverOptions(
        "synthetic-tracker", "2028-05-10", {"waiting": "Pending"}, {}, {},
    )
    result = run(validate_cutover(
        session, StringIO(f"{header}\n{_PENDING}", newline=""), options,
    ))
    _CHECK.assertEqual(result.candidates, ())
    _CHECK.assertEqual([
        (issue.line, issue.field, issue.code) for issue in result.issues
    ], [(1, "csv", "invalid_headers")])
    session.execute.assert_not_awaited()


def test_invalid_batch_rejects_valid_rows_too(account_clients):
    """FEAT-003 TASK-003 AC-005: Diagnose bad mappings, dates and keys."""
    async def scenario():
        async with account_clients() as (_, _, factory, _):
            options = await _options(factory)
            options = replace(
                options,
                employees={**options.employees, "many": (
                    options.employees["owner"][0], uuid4(),
                )},
                leave_types={**options.leave_types, "many": (
                    options.leave_types["annual"][0], uuid4(),
                )},
            )
            source = _PENDING + (
                "owner-missing,unknown,annual,2028-05-10,2028-05-10,waiting\n"
                "owner-many,many,annual,2028-05-10,2028-05-10,waiting\n"
                "type-missing,owner,unknown,2028-05-10,2028-05-10,waiting\n"
                "type-many,owner,many,2028-05-10,2028-05-10,waiting\n"
                "bad-date,owner,annual,2028-02-01,2028-02-30,accepted\n"
                "bad-range,owner,annual,2028-05-11,2028-05-10,waiting\n"
                + _OLD + _OLD
            )
            report = await _cutover(factory, options, "import", source)
            _CHECK.assertEqual(report.outcome, "validation_failed")
            _CHECK.assertEqual(
                (report.eligible, report.excluded, report.invalid,
                 report.inserted), (1, 1, 7, 0),
            )
            _CHECK.assertEqual([
                (row["field"], row["reason"]) for row in report.rows
                if row["outcome"] == "invalid"
            ], [
                ("employee_identifier", "missing_mapping"),
                ("employee_identifier", "ambiguous_mapping"),
                ("leave_type", "missing_mapping"),
                ("leave_type", "ambiguous_mapping"),
                ("end_date", "invalid_date"),
                ("end_date", "invalid_range"),
                ("source_key", "duplicate_key"),
            ])
            async with factory() as session:
                _CHECK.assertIsNone(await session.scalar(select(
                    leave_requests.c.id,
                )))
            _CHECK.assertEqual(await _lineage_ids(factory), {})
            await _check_audits(factory, [(report.run_id, "failed")])

    run(scenario())


def test_import_rolls_back_partial_write_and_audits_retry(account_clients):
    """FEAT-003 TASK-003 AC-005: Roll back on a partial write failure."""
    async def scenario():
        async with account_clients() as (_, _, factory, _):
            options = await _options(factory)
            async with factory.begin() as session:
                await session.execute(text("""
                    CREATE TRIGGER reject_boundary_lineage
                    BEFORE INSERT ON import_lineage
                    WHEN NEW.source_key = 'boundary'
                    BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END
                """))
            source = _PENDING + _APPROVED
            failed = await _cutover(factory, options, "import", source)
            _CHECK.assertEqual(failed.outcome, "database_failed")
            _CHECK.assertEqual(failed.inserted, 0)
            _CHECK.assertEqual(await _lineage_ids(factory), {})
            async with factory.begin() as session:
                _CHECK.assertIsNone(await session.scalar(select(
                    leave_requests.c.id,
                )))
                await session.execute(text(
                    "DROP TRIGGER reject_boundary_lineage",
                ))
            retried = await _cutover(factory, options, "import", source)
            _CHECK.assertEqual((retried.outcome, retried.inserted), (
                "succeeded", 2,
            ))
            await _check_audits(factory, [
                (failed.run_id, "failed"), (retried.run_id, "succeeded"),
            ])

    run(scenario())


def test_reconcile_reports_missing_mismatched_and_extra_rows(account_clients):
    """FEAT-003 TASK-003 AC-005: Report mismatches without repairs."""
    async def scenario():
        async with account_clients() as (_, _, factory, _):
            options = await _options(factory)
            imported = await _cutover(
                factory, options, "import", _PENDING + _APPROVED,
            )
            _CHECK.assertEqual(imported.inserted, 2)
            identifiers = await _lineage_ids(factory)
            boundary_id = identifiers["boundary"]
            changed_end = date(2028, 5, 11)
            async with factory.begin() as session:
                await session.execute(update(leave_requests).where(
                    leave_requests.c.id == boundary_id,
                ).values(end_date=changed_end))
            report = await _cutover(
                factory, options, "reconcile", _APPROVED + _WITHDRAW,
            )
            _CHECK.assertEqual(report.outcome, "reconciliation_failed")
            _CHECK.assertEqual((report.eligible, report.already_imported), (
                2, 1,
            ))
            _CHECK.assertEqual({
                row["source_key"]: row["reason"] for row in report.rows
            }, {
                "boundary": "request_data_differs",
                "withdraw": "missing_legacy_request",
                "review": "namespace_key_not_eligible",
            })
            async with factory() as session:
                stored_end = await session.scalar(select(
                    leave_requests.c.end_date,
                ).where(leave_requests.c.id == boundary_id))
            _CHECK.assertEqual(stored_end, changed_end)
            _CHECK.assertEqual(await _lineage_ids(factory), identifiers)
            await _check_audits(factory, [(imported.run_id, "succeeded")])

    run(scenario())


def test_cutover_records_survive_live_review_and_withdrawal(account_clients):
    """FEAT-003 TASK-003 AC-005: Exercise visibility, overlap and reruns."""
    async def scenario():
        async with account_clients() as (admin, employee, factory, _):
            expect(await employee.get(_ADMIN_REQUESTS), 401)
            created = await admin.post(ACCOUNTS, json=EMPLOYEE)
            expect(created, 201)
            owner = UUID(created.json()["account"]["id"])
            password = token_urlsafe(24)
            token = setup_token(created)
            expect(await redeem(employee, token, password), 204)
            signed_in = await sign_in(
                employee, EMPLOYEE["employee_identifier"], password,
            )
            expect(signed_in, 200)
            employee.headers["X-CSRF-Token"] = signed_in.json()["csrf_token"]
            options = await _options(factory, owner)
            source = _PENDING + _WITHDRAW + _APPROVED + _OLD
            preview = await _cutover(factory, options, "preview", source)
            _CHECK.assertEqual((preview.outcome, preview.inserted), (
                "succeeded", 0,
            ))
            _CHECK.assertEqual(await _lineage_ids(factory), {})
            imported = await _cutover(factory, options, "import", source)
            reconciled = await _cutover(factory, options, "reconcile", source)
            for report in (preview, imported, reconciled):
                _CHECK.assertEqual(report.outcome, "succeeded")
                _CHECK.assertEqual(
                    (report.eligible, report.excluded, report.invalid),
                    (3, 1, 0),
                )
            _CHECK.assertEqual(imported.inserted, 3)
            _CHECK.assertEqual(reconciled.already_imported, 3)
            boundary = next(
                row for row in reconciled.rows
                if row["source_key"] == "boundary"
            )
            _CHECK.assertEqual(boundary, {
                "line": 4, "source_key": "boundary",
                "employee_id": str(owner),
                "leave_type_id": str(options.leave_types["annual"][0]),
                "start_date": "2028-05-08", "end_date": "2028-05-10",
                "expected_status": "Approved",
                "current_portal_status": "Approved",
                "outcome": "already_imported",
            })
            identifiers = await _lineage_ids(factory)
            _CHECK.assertCountEqual(identifiers, [
                "review", "withdraw", "boundary",
            ])
            review_id = f"LR-{identifiers['review']}"
            withdraw_id = f"LR-{identifiers['withdraw']}"
            boundary_id = f"LR-{identifiers['boundary']}"
            review_url = f"{_ADMIN_REQUESTS}/{review_id}"
            withdraw_url = f"{_EMPLOYEE_REQUESTS}/{withdraw_id}"
            expect(await employee.get(_ADMIN_REQUESTS), 403)
            expect(await employee.get(review_url), 403)
            queue = await admin.get(_ADMIN_REQUESTS)
            expect(queue, 200)
            _CHECK.assertCountEqual(
                [row["id"] for row in queue.json()], [review_id, withdraw_id],
            )
            mine = await employee.get(_EMPLOYEE_REQUESTS)
            expect(mine, 200)
            _CHECK.assertCountEqual([row["id"] for row in mine.json()], [
                review_id, withdraw_id, boundary_id,
            ])
            detail = await admin.get(review_url)
            expect(detail, 200)
            _CHECK.assertEqual(detail.json()["source"], "legacy")
            _CHECK.assertIs(detail.json()["has_overlap"], True)
            _CHECK.assertEqual([
                (row["id"], row["status"]) for row in detail.json()["overlaps"]
            ], [(boundary_id, "Approved")])
            carried = await employee.get(f"{_EMPLOYEE_REQUESTS}/{boundary_id}")
            expect(carried, 200)
            _CHECK.assertEqual(carried.json()["source"], "legacy")
            _CHECK.assertEqual(carried.json()["end_date"], "2028-05-10")
            expect(await admin.post(f"{review_url}/decision", json={
                "status": "Approved",
            }), 200)
            expect(await employee.post(f"{withdraw_url}/withdraw"), 200)

            rerun = await _cutover(factory, options, "import", source)
            _CHECK.assertEqual((rerun.outcome, rerun.inserted,
                                rerun.already_imported), ("succeeded", 0, 3))
            conflict = await _cutover(factory, options, "import", (
                source.replace("2028-05-12", "2028-05-13")
                + _PENDING.replace("review,", "uncommitted,", 1)
            ))
            _CHECK.assertEqual(conflict.outcome, "validation_failed")
            _CHECK.assertEqual(conflict.rows[0]["reason"], "lineage_conflict")
            _CHECK.assertEqual(conflict.inserted, 0)
            _CHECK.assertEqual(await _lineage_ids(factory), identifiers)
            strict = await _cutover(factory, options, "reconcile", source)
            _CHECK.assertEqual(strict.outcome, "reconciliation_failed")
            after = await _cutover(
                factory, options, "reconcile", source, pre_launch=False,
            )
            _CHECK.assertEqual(after.outcome, "succeeded")
            _CHECK.assertEqual({
                row["source_key"]: row["current_portal_status"]
                for row in after.rows
                if row.get("reason") == "portal_status_changed"
            }, {"review": "Approved", "withdraw": "Withdrawn"})
            empty_queue = await admin.get(_ADMIN_REQUESTS)
            expect(empty_queue, 200)
            _CHECK.assertEqual(empty_queue.json(), [])
            await _check_audits(factory, [
                (imported.run_id, "succeeded"), (rerun.run_id, "succeeded"),
                (conflict.run_id, "failed"),
            ])

    run(scenario())
