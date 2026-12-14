"""Exercise cutover eligibility and lineage against the local database."""

from asyncio import run
from contextlib import asynccontextmanager
from dataclasses import replace
from io import StringIO
from pathlib import Path
from unittest import TestCase
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.exc import IntegrityError

from backend.api.main import create_app
from backend.db.connection import DatabaseSettings
from backend.db.models import (
    account,
    audit_event,
    import_lineage,
    leave_requests,
    leave_types,
)
from backend.services.cutover import (
    CutoverOptions,
    record_lineage,
    run_cutover,
    validate_cutover,
)

_HEADER = (
    "source_key,employee_identifier,leave_type,start_date,end_date,status,note\n"
)
_CHECK = TestCase()


@asynccontextmanager
async def _cutover_session(tmp_path):
    app = create_app(
        tmp_path,
        database_settings=DatabaseSettings(
            database_url=None,
            database_sqlite_path=tmp_path / "cutover.sqlite3",
        ),
    )
    async with app.router.lifespan_context(app):
        async with app.state.session_factory.begin() as session:
            employee, other, admin = uuid4(), uuid4(), uuid4()
            retained, retired = uuid4(), uuid4()
            await session.execute(insert(account), [
                {
                    "id": target, "role": role, "employee_identifier": label,
                    "display_name": label,
                }
                for target, role, label in (
                    (employee, "employee", "Employee"),
                    (other, "employee", "Other"),
                    (admin, "admin", "Administrator"),
                )
            ])
            await session.execute(insert(leave_types), [
                {"id": retained, "label": "Retained", "active": True},
                {"id": retired, "label": "Retired", "active": False},
            ])
            yield session, CutoverOptions(
                "tracker", "2026-12-14",
                {
                    "waiting": "Pending", "accepted": "Approved",
                    "refused": "Declined", "removed": "Withdrawn",
                },
                {
                    "employee": (employee,), "other": (other,),
                    "admin": (admin,), "ambiguous": (employee, other),
                    "missing": (uuid4(),),
                },
                {"annual": (retained,), "retired": (retired,)},
            )


async def _validate(session, options, data):
    return await validate_cutover(
        session, StringIO(_HEADER + data, newline=""), options,
    )


def test_eligibility_includes_boundary_and_ignores_ineligible(tmp_path):
    """fcf5d237bfb64ddb803b111b43299adf TASK-001 AC-001: select by date."""
    async def scenario():
        async with _cutover_session(tmp_path) as (session, options):
            result = await _validate(session, options, (
                'pending,employee,annual,2026-01-01,2026-01-02,waiting,'
                '"line one, with ""quotes""\r\nline two"\n'
                "boundary,employee,annual,2026-12-12,2026-12-14,accepted,\n"
                "future,employee,annual,2027-01-01,2027-01-02,accepted,\n"
                "expired,,,not-needed,2026-12-13,accepted,\n"
                "declined,,,not-needed,not-needed,refused,\n"
                "withdrawn,,,not-needed,not-needed,removed,\n"
            ))
            _CHECK.assertEqual(result.issues, ())
            _CHECK.assertEqual(
                [row.source_key for row in result.candidates],
                ["pending", "boundary", "future"],
            )
            _CHECK.assertEqual(
                [row.status for row in result.candidates],
                ["Pending", "Approved", "Approved"],
            )
            _CHECK.assertEqual(result.excluded, (6, 7, 8))
            _CHECK.assertIsNone(result.candidates[0].note)
            count = await session.scalar(
                select(func.count()).select_from(leave_requests),
            )
            _CHECK.assertEqual(count, 0)

    run(scenario())


@asynccontextmanager
async def _cutover_runner(tmp_path: Path):
    app = create_app(tmp_path, database_settings=DatabaseSettings(
        database_url=None,
        database_sqlite_path=tmp_path / "cutover-run.sqlite3",
    ))
    async with app.router.lifespan_context(app):
        factory = app.state.session_factory
        employee, annual = uuid4(), uuid4()
        async with factory.begin() as session:
            await session.execute(insert(account).values(
                id=employee, employee_identifier="emp", display_name="Emp",
            ))
            await session.execute(insert(leave_types).values(
                id=annual, label="Annual",
            ))
        options = CutoverOptions(
            "tracker", "2026-12-14",
            {"Pending": "Pending", "Approved": "Approved"},
            {"emp": (employee,)}, {"annual": (annual,)},
        )

        async def invoke(mode, source, *, pre_launch=True):
            return await run_cutover(
                factory, mode, StringIO(_HEADER + source), options,
                actor_id="operator", run_id=uuid4(), pre_launch=pre_launch,
            )

        yield factory, invoke


_PENDING = "pending,emp,annual,2026-12-14,2026-12-15,Pending,private\n"
_APPROVED = "approved,emp,annual,2026-12-10,2026-12-14,Approved,\n"
_EXCLUDED = "excluded,,,unused,2026-12-13,Approved,\n"


def test_preview_import_and_reconciliation_counts(tmp_path):
    """fcf5d237bfb64ddb803b111b43299adf TASK-002 AC-003: check counts."""
    async def scenario():
        async with _cutover_runner(tmp_path) as (factory, invoke):
            export = _PENDING + _APPROVED + _EXCLUDED
            preview = await invoke("preview", export)
            async with factory() as session:
                for table in (leave_requests, import_lineage, audit_event):
                    _CHECK.assertIsNone(await session.scalar(select(table)))
            imported = await invoke("import", export)
            reconciled = await invoke("reconcile", export)
            for report in (preview, imported, reconciled):
                _CHECK.assertEqual(report.outcome, "succeeded")
                _CHECK.assertEqual((report.eligible, report.excluded), (2, 1))
                _CHECK.assertEqual(report.invalid, 0)
                _CHECK.assertNotIn("private", str(report.rows))
            _CHECK.assertEqual(
                (preview.inserted, preview.already_imported), (0, 0),
            )
            _CHECK.assertEqual(
                (imported.inserted, imported.already_imported), (2, 0),
            )
            _CHECK.assertEqual(
                (reconciled.inserted, reconciled.already_imported), (0, 2),
            )
            async with factory() as session:
                statuses = await session.scalars(select(
                    leave_requests.c.status,
                ).where(leave_requests.c.source == "legacy"))
                _CHECK.assertCountEqual(
                    statuses.all(), ["Pending", "Approved"],
                )
                audit = (await session.execute(select(audit_event))).one()
                _CHECK.assertEqual(audit.target_id, imported.run_id)
                _CHECK.assertEqual(audit.outcome, "succeeded")
            mismatch = await invoke("reconcile", _PENDING.replace(
                "pending,", "missing,", 1,
            ))
            _CHECK.assertEqual(mismatch.outcome, "reconciliation_failed")
            _CHECK.assertCountEqual(
                [row["outcome"] for row in mismatch.rows],
                ["missing", "out_of_scope", "out_of_scope"],
            )

    run(scenario())


def test_import_rerun_retains_decision_and_conflict_rolls_back(tmp_path):
    """fcf5d237bfb64ddb803b111b43299adf TASK-002 AC-004: no overwrite."""
    async def scenario():
        async with _cutover_runner(tmp_path) as (factory, invoke):
            original = await invoke("import", _PENDING)
            _CHECK.assertEqual(original.inserted, 1)
            async with factory.begin() as session:
                await session.execute(update(leave_requests).values(
                    status="Approved",
                ))
            rerun = await invoke("import", _PENDING)
            _CHECK.assertEqual(
                (rerun.inserted, rerun.already_imported), (0, 1),
            )
            changed = _PENDING.replace("12-15", "12-16")
            conflict = await invoke("import", _APPROVED + changed)
            _CHECK.assertEqual(conflict.outcome, "validation_failed")
            _CHECK.assertEqual((conflict.inserted, conflict.invalid), (0, 1))
            _CHECK.assertEqual(conflict.rows[1]["reason"], "lineage_conflict")
            before = await invoke("reconcile", _PENDING)
            after = await invoke("reconcile", _PENDING, pre_launch=False)
            _CHECK.assertEqual(before.rows[0]["reason"], "status_differs")
            _CHECK.assertEqual(before.outcome, "reconciliation_failed")
            _CHECK.assertEqual(after.outcome, "succeeded")
            _CHECK.assertEqual(
                after.rows[0]["reason"], "portal_status_changed",
            )

            async with factory.begin() as session:
                await session.execute(text("""
                    CREATE TRIGGER reject_successful_import
                    BEFORE INSERT ON audit_event WHEN NEW.outcome = 'succeeded'
                    BEGIN SELECT RAISE(ABORT, 'audit failure'); END
                """))
            failed_write = await invoke("import", _APPROVED)
            _CHECK.assertEqual(failed_write.outcome, "database_failed")
            _CHECK.assertEqual(failed_write.inserted, 0)
            async with factory() as session:
                request = (await session.execute(select(leave_requests))).one()
                _CHECK.assertEqual(request.status, "Approved")
                _CHECK.assertEqual(
                    (await session.execute(select(import_lineage))).one()
                    .request_id, request.id,
                )
                audits = dict((await session.execute(select(
                    audit_event.c.target_id, audit_event.c.outcome,
                ))).tuples().all())
                _CHECK.assertEqual(audits, {
                    original.run_id: "succeeded", rerun.run_id: "succeeded",
                    conflict.run_id: "failed", failed_write.run_id: "failed",
                })

    run(scenario())


def test_invalid_rows_report_line_field_and_reason(tmp_path):
    """fcf5d237bfb64ddb803b111b43299adf TASK-001 AC-002: report errors."""
    async def scenario():
        async with _cutover_session(tmp_path) as (session, options):
            result = await _validate(session, options, (
                "admin,admin,annual,2026-12-14,2026-12-14,waiting,private\n"
                "ambig,ambiguous,annual,2026-12-14,2026-12-14,waiting,\n"
                "absent,absent,annual,2026-12-14,2026-12-14,waiting,\n"
                "missing,missing,annual,2026-12-14,2026-12-14,waiting,\n"
                "type,employee,retired,2026-12-14,2026-12-14,waiting,\n"
                "calendar,,,2026-12-14,2026-02-29,accepted,\n"
                "bad-start,employee,annual,2026-2-01,2026-03-02,waiting,\n"
                "range,employee,annual,2026-12-14,2026-12-13,waiting,\n"
                "status,employee,annual,2026-12-14,2026-12-14,Pending,\n"
                " ,,,, ,removed,\n"
                "duplicate-this,,,,,removed,\n"
                "duplicate-this,,,,,removed,\n"
                "too-few,cells\n"
                'bad"quote,,,,,removed,\n'
            ))
            _CHECK.assertEqual(result.candidates, ())
            diagnostics = [
                (item.line, item.field, item.code) for item in result.issues
            ]
            _CHECK.assertEqual(diagnostics, [
                (2, "employee_identifier", "invalid_employee_target"),
                (3, "employee_identifier", "ambiguous_mapping"),
                (4, "employee_identifier", "missing_mapping"),
                (5, "employee_identifier", "invalid_employee_target"),
                (6, "leave_type", "invalid_leave_type_target"),
                (7, "end_date", "invalid_date"),
                (8, "start_date", "invalid_date"),
                (9, "end_date", "invalid_range"),
                (10, "status", "unknown_status"),
                (11, "source_key", "invalid_identifier"),
                (13, "source_key", "duplicate_key"),
                (14, "csv", "invalid_row_width"),
                (15, "csv", "invalid_csv"),
            ])
            _CHECK.assertNotIn("private", repr(result))
            _CHECK.assertIn("line 12", result.issues[-3].message)

    run(scenario())


def test_lineage_rejects_changes_but_allows_identical_reruns(tmp_path):
    """fcf5d237bfb64ddb803b111b43299adf TASK-001 AC-002: protect keys.

    Accept identical reruns even after the mapped leave type is retired.
    """
    async def scenario():
        async with _cutover_session(tmp_path) as (session, options):
            options = replace(options, preserve_notes=True)
            source = (
                'entry,employee,annual,2026-12-01,2026-12-14,accepted,'
                '" memo "\n'
            )
            original = await _validate(session, options, source)
            (row,) = original.candidates
            request_id = uuid4()
            _CHECK.assertEqual(row.note, "memo")
            await session.execute(insert(leave_requests).values(
                id=request_id, employee_id=row.employee_id, source="legacy",
                leave_type_id=row.leave_type_id, start_date=row.start_date,
                end_date=row.end_date, status=row.status, note=row.note,
            ))
            await record_lineage(session, row, request_id)
            await session.execute(update(leave_requests).where(
                leave_requests.c.id == request_id,
            ).values(status="Withdrawn"))

            rerun = await _validate(
                session, replace(options, cutover_date="2026-12-15"),
                source.replace('" memo "', "memo"),
            )
            _CHECK.assertEqual(rerun.already_imported, (2,))
            _CHECK.assertEqual(rerun.issues, ())
            _CHECK.assertEqual(rerun.candidates, ())

            await session.execute(update(leave_types).where(
                leave_types.c.id == row.leave_type_id,
            ).values(active=False))
            rerun = await _validate(session, options, source)
            _CHECK.assertEqual(rerun.already_imported, (2,))
            _CHECK.assertEqual(rerun.issues, ())
            _CHECK.assertEqual(rerun.candidates, ())

            new_key = await _validate(session, options, source.replace(
                "entry,", "new-entry,", 1,
            ))
            _CHECK.assertEqual(new_key.candidates, ())
            _CHECK.assertEqual(
                [(issue.line, issue.code) for issue in new_key.issues],
                [(2, "invalid_leave_type_target")],
            )

            moved_mapping = {
                **options.employees, "employee": options.employees["other"],
            }
            for changed_options, changed_csv in (
                (options, source.replace("accepted", "removed")),
                (options, source.replace("2026-12-14", "2026-12-13")),
                (options, source.replace("memo", "changed note")),
                (replace(options, employees=moved_mapping), source),
            ):
                conflict = await _validate(
                    session, changed_options, changed_csv,
                )
                _CHECK.assertEqual(
                    [issue.code for issue in conflict.issues],
                    ["lineage_conflict"],
                )
                _CHECK.assertEqual(conflict.candidates, ())
                _CHECK.assertEqual(conflict.excluded, ())
                _CHECK.assertNotIn("changed note", repr(conflict))

            with pytest.raises(IntegrityError):
                async with session.begin_nested():
                    await record_lineage(session, row, request_id)
            for mutation in (
                update(import_lineage).values(source_digest="0" * 64),
                delete(import_lineage),
            ):
                with pytest.raises(IntegrityError, match="immutable"):
                    async with session.begin_nested():
                        await session.execute(mutation)

    run(scenario())
