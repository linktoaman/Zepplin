"""Exercise cutover eligibility and lineage against the local database."""

from asyncio import run
from contextlib import asynccontextmanager
from dataclasses import replace
from io import StringIO
from unittest import TestCase
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from backend.api.main import create_app
from backend.db.connection import DatabaseSettings
from backend.db.models import (
    account,
    import_lineage,
    leave_requests,
    leave_types,
)
from backend.services.cutover import (
    CutoverOptions,
    record_lineage,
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
