"""Validate, import, and reconcile normalized legacy leave exports."""

import csv
import json
from collections.abc import (
    AsyncIterator,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
from itertools import islice
from re import fullmatch
from typing import Literal, TypeVar
from uuid import UUID, uuid4

from sqlalchemy import Column, Select, insert, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.db.audit import AuditEvent, append_audit_event
from backend.db.models import (
    account,
    import_lineage,
    leave_requests,
    leave_types,
)
from backend.services.leave import LeaveStatus

_REQUIRED_HEADERS = frozenset({
    "source_key", "employee_identifier", "leave_type", "start_date",
    "end_date", "status",
})
_STATUSES = frozenset({"Pending", "Approved", "Declined", "Withdrawn"})
_LOOKUP_BATCH_SIZE = 500
_Key = TypeVar("_Key")
_Value = TypeVar("_Value")


@dataclass(frozen=True)
class CutoverOptions:
    """Supply the operator-confirmed date, namespace, and source mappings."""

    source_namespace: str
    cutover_date: str
    statuses: Mapping[str, LeaveStatus] = field(repr=False)
    employees: Mapping[str, Sequence[UUID]] = field(repr=False)
    leave_types: Mapping[str, Sequence[UUID]] = field(repr=False)
    preserve_notes: bool = False


@dataclass(frozen=True)
class CutoverIssue:
    """Report a corrective action without including raw source values."""

    line: int | None
    field: str
    code: str
    message: str


@dataclass(frozen=True)
class CutoverRow:
    """Carry a validated, not yet imported row for transactional writing."""

    line: int
    source_namespace: str = field(repr=False)
    source_key: str = field(repr=False)
    employee_id: UUID
    leave_type_id: UUID
    start_date: date
    end_date: date
    status: LeaveStatus
    note: str | None = field(repr=False)
    source_digest: str = field(repr=False)


@dataclass(frozen=True)
class CutoverValidation:
    """Separate new candidates, unchanged reruns, exclusions, and errors."""

    candidates: tuple[CutoverRow, ...] = field(repr=False, default=())
    already_imported: tuple[int, ...] = ()
    excluded: tuple[int, ...] = ()
    issues: tuple[CutoverIssue, ...] = ()
    checked_rows: tuple[CutoverRow, ...] = field(repr=False, default=())
    source_keys: Mapping[int, str] = field(repr=False, default_factory=dict)


CutoverMode = Literal["preview", "import", "reconcile"]


@dataclass
class CutoverReport:
    """Hold committed counts and restricted, note-free row diagnostics."""

    run_id: str
    outcome: str = "succeeded"
    eligible: int = 0
    excluded: int = 0
    invalid: int = 0
    inserted: int = 0
    already_imported: int = 0
    rows: list[dict] = field(repr=False, default_factory=list)


class _InvalidRow(ValueError):
    def __init__(self, column: str, code: str, message: str) -> None:
        super().__init__(message)
        self.column = column
        self.code = code


def _checked_csv_lines(lines: Iterable[str]) -> Iterator[str]:
    state = "start"
    for line in lines:
        for char in line:
            if char == "\x00":
                raise csv.Error("NUL in CSV")
            if state == "quoted":
                if char == '"':
                    state = "after_quote"
            elif char in ",\r\n":
                state = "start"
            elif char == '"' and state in {"start", "after_quote"}:
                state = "quoted"
            elif char == '"' or state == "after_quote":
                raise csv.Error("Invalid quote in CSV")
            else:
                state = "unquoted"
        yield line


def _calendar_date(value: str, column: str) -> date:
    if fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise _InvalidRow(
        column, "invalid_date", "Use a valid calendar date in YYYY-MM-DD.",
    )


def _identifier(value: str, column: str) -> str:
    normalized = value.strip()
    if not 1 <= len(normalized) <= 255 or not normalized.isprintable():
        raise _InvalidRow(
            column, "invalid_identifier",
            "Provide a printable identifier of 1 to 255 characters.",
        )
    return normalized


def _mapped_id(
    column: str, value: str, mapping: Mapping[str, Sequence[UUID]],
) -> UUID:
    choices = mapping.get(value, ()) if value else ()
    if not choices:
        raise _InvalidRow(
            column, "missing_mapping", "Provide a verified portal mapping.",
        )
    if len(choices) != 1:
        raise _InvalidRow(
            column, "ambiguous_mapping", "Verify exactly one portal target.",
        )
    target = choices[0]
    if not isinstance(target, UUID):
        raise _InvalidRow(
            column, "invalid_mapping", "Provide a verified portal UUID.",
        )
    return target


def _canonical_row(
    options: CutoverOptions,
    values: dict[str, str],
    line: int,
    namespace: str,
    source_key: str,
    status: LeaveStatus,
    end_date: date | None,
) -> CutoverRow:
    start_date = _calendar_date(values["start_date"], "start_date")
    if end_date is None:
        end_date = _calendar_date(values["end_date"], "end_date")
    if start_date > end_date:
        raise _InvalidRow(
            "end_date", "invalid_range",
            "End date must be on or after start date.",
        )

    employee_token = values["employee_identifier"].strip()
    employee_id = _mapped_id(
        "employee_identifier", employee_token, options.employees,
    )
    type_token = values["leave_type"].strip()
    leave_type_id = _mapped_id("leave_type", type_token, options.leave_types)

    note = None
    if options.preserve_notes:
        note = values.get("note", "").replace("\r\n", "\n").replace(
            "\r", "\n",
        ).strip() or None
    canonical = (
        "leave-cutover-v1", namespace, source_key, employee_token,
        str(employee_id), type_token, str(leave_type_id), start_date.isoformat(),
        end_date.isoformat(), status, note,
    )
    digest = sha256(json.dumps(
        canonical, ensure_ascii=True, separators=(",", ":"),
    ).encode("ascii")).hexdigest()
    return CutoverRow(
        line, namespace, source_key, employee_id, leave_type_id, start_date,
        end_date, status, note, digest,
    )


def _issue(error: _InvalidRow, line: int | None = None) -> CutoverIssue:
    return CutoverIssue(line, error.column, error.code, str(error))


def _conflict() -> _InvalidRow:
    return _InvalidRow(
        "source_key", "lineage_conflict",
        "Source data differs from the recorded import; reconcile the key.",
    )


def _read_rows(
    lines: Iterable[str],
    statuses: Mapping[str, LeaveStatus],
    issues: list[CutoverIssue],
    source_keys: dict[int, str],
) -> Iterator[tuple[int, str, LeaveStatus, dict[str, str]]]:
    reader = csv.reader(_checked_csv_lines(lines), strict=True)
    seen: dict[str, int] = {}
    line = 1
    try:
        headers = next(reader, [])
        columns = set(headers)
        if (
            len(columns) != len(headers)
            or not _REQUIRED_HEADERS <= columns <= _REQUIRED_HEADERS | {"note"}
        ):
            issues.append(CutoverIssue(
                line, "csv", "invalid_headers",
                "Use the documented headers exactly once.",
            ))
            return

        while True:
            line = reader.line_num + 1
            cells = next(reader, None)
            if cells is None:
                break
            try:
                if len(cells) != len(headers):
                    raise _InvalidRow(
                        "csv", "invalid_row_width",
                        "Use one cell per header, including empty cells.",
                    )
                values = dict(zip(headers, cells, strict=True))
                source_key = _identifier(values["source_key"], "source_key")
                source_keys[line] = source_key
                if source_key in seen:
                    raise _InvalidRow(
                        "source_key", "duplicate_key",
                        f"Key already appears on line {seen[source_key]}.",
                    )
                seen[source_key] = line
                status_token = values["status"].strip()
                status = statuses.get(status_token)
                if (
                    not status_token or status is None or status not in _STATUSES
                ):
                    raise _InvalidRow(
                        "status", "unknown_status",
                        "Provide a confirmed mapping to a portal status.",
                    )
                yield line, source_key, status, values
            except _InvalidRow as error:
                issues.append(_issue(error, line))
    except (csv.Error, UnicodeError):
        issues.append(CutoverIssue(
            line, "csv", "invalid_csv", "Check CSV quoting and UTF-8 encoding.",
        ))


async def _fetch_lookup(
    session: AsyncSession,
    statement: Select[tuple[_Key, _Value]],
    key_column: Column[_Key],
    keys: Iterable[_Key],
) -> dict[_Key, _Value]:
    lookup: dict[_Key, _Value] = {}
    distinct_keys = iter(dict.fromkeys(keys))
    while batch := tuple(islice(distinct_keys, _LOOKUP_BATCH_SIZE)):
        result = await session.execute(statement.where(key_column.in_(batch)))
        lookup.update(result.tuples().all())
    return lookup


async def _check_new_targets(
    session: AsyncSession, rows: Sequence[CutoverRow],
) -> AsyncIterator[CutoverIssue]:
    roles = await _fetch_lookup(
        session, select(account.c.id, account.c.role), account.c.id,
        (row.employee_id for row in rows),
    )
    retained = await _fetch_lookup(
        session, select(leave_types.c.id, leave_types.c.active),
        leave_types.c.id, (row.leave_type_id for row in rows),
    )

    for row in rows:
        if roles.get(row.employee_id) != "employee":
            yield CutoverIssue(
                row.line, "employee_identifier", "invalid_employee_target",
                "Map to an existing employee account, not an administrator.",
            )
        elif not retained.get(row.leave_type_id):
            yield CutoverIssue(
                row.line, "leave_type", "invalid_leave_type_target",
                "Map to an existing, retained leave type.",
            )


async def validate_cutover(
    session: AsyncSession, lines: Iterable[str], options: CutoverOptions,
    *, reconcile_scope: bool = False,
) -> CutoverValidation:
    """Validate a whole CSV without writing and withhold invalid batches."""
    try:
        namespace = _identifier(options.source_namespace, "source_namespace")
        cutover_date = _calendar_date(options.cutover_date, "cutover_date")
    except _InvalidRow as error:
        return CutoverValidation(issues=(_issue(error),))

    issues: list[CutoverIssue] = []
    source_keys: dict[int, str] = {}
    rows = list(_read_rows(lines, options.statuses, issues, source_keys))
    lineage = import_lineage.c
    digests = await _fetch_lookup(
        session, select(lineage.source_key, lineage.source_digest).where(
            lineage.source_namespace == namespace,
        ), lineage.source_key, (source_key for _, source_key, _, _ in rows),
    )

    candidates = []
    already_imported = []
    excluded = []
    checked_rows = []
    for line, source_key, status, values in rows:
        try:
            recorded = digests.get(source_key)
            if status in {"Declined", "Withdrawn"}:
                if recorded is not None:
                    raise _conflict()
                excluded.append(line)
                continue

            end_date = None
            if status == "Approved":
                end_date = _calendar_date(values["end_date"], "end_date")
                if end_date < cutover_date and recorded is None:
                    excluded.append(line)
                    continue

            row = _canonical_row(
                options, values, line, namespace, source_key, status, end_date,
            )
            checked_rows.append(row)
            if recorded is None:
                candidates.append(row)
            elif recorded != row.source_digest:
                raise _conflict()
            elif reconcile_scope and end_date and end_date < cutover_date:
                excluded.append(line)
            else:
                already_imported.append(line)
        except _InvalidRow as error:
            issues.append(_issue(error, line))

    async for issue in _check_new_targets(session, candidates):
        issues.append(issue)
    issues.sort(key=lambda issue: issue.line or 0)
    return CutoverValidation(
        tuple(candidates) if not issues else (), tuple(already_imported),
        tuple(excluded), tuple(issues), tuple(checked_rows), source_keys,
    )


async def record_lineage(
    session: AsyncSession, row: CutoverRow, request_id: UUID,
) -> None:
    """Append lineage in the caller's transaction after request insertion."""
    await session.execute(insert(import_lineage).values(
        source_namespace=row.source_namespace,
        source_key=row.source_key,
        request_id=request_id,
        source_digest=row.source_digest,
    ))


def _report_validation(
    report: CutoverReport, validation: CutoverValidation,
) -> dict[int, dict]:
    issues = {issue.line: issue for issue in validation.issues}
    existing = set(validation.already_imported)
    excluded = set(validation.excluded)
    checked = {row.line: row for row in validation.checked_rows}
    details = {}
    lines = sorted(
        set(validation.source_keys) | set(issues) | excluded,
        key=lambda line: line or 0,
    )
    for line in lines:
        detail = {"line": line}
        if line in validation.source_keys:
            detail["source_key"] = validation.source_keys[line]
        if row := checked.get(line):
            detail.update(
                employee_id=str(row.employee_id),
                leave_type_id=str(row.leave_type_id),
                start_date=row.start_date.isoformat(),
                end_date=row.end_date.isoformat(), expected_status=row.status,
            )
        if issue := issues.get(line):
            report.invalid += 1
            detail.update(
                outcome="invalid", reason=issue.code,
                field=issue.field, message=issue.message,
            )
        elif line in excluded:
            report.excluded += 1
            detail.update(outcome="excluded", reason="outside_cutover_scope")
        else:
            report.eligible += 1
            if line in existing:
                report.already_imported += 1
                detail["outcome"] = "already_imported"
            else:
                detail["outcome"] = "eligible"
        report.rows.append(detail)
        if line is not None:
            details[line] = detail
    return details


async def _reconcile(
    session: AsyncSession,
    namespace: str,
    report: CutoverReport,
    validation: CutoverValidation,
    details: dict[int, dict],
    *, pre_launch: bool,
) -> None:
    lineage = import_lineage.c
    request = leave_requests.c
    result = await session.execute(select(
        lineage.source_key, lineage.source_digest, request.id,
        request.employee_id, request.leave_type_id, request.start_date,
        request.end_date, request.status, request.source,
    ).select_from(import_lineage.outerjoin(
        leave_requests, request.id == lineage.request_id,
    )).where(lineage.source_namespace == namespace))
    committed = {record.source_key: record for record in result}
    tracked = {
        key for line, key in validation.source_keys.items()
        if details[line]["outcome"] != "excluded"
    }
    failed = False
    for row in validation.checked_rows:
        detail = details[row.line]
        if detail["outcome"] not in {"eligible", "already_imported"}:
            continue
        record = committed.get(row.source_key)
        if record and record.id is not None:
            detail["current_portal_status"] = record.status
        if record is None or record.id is None:
            detail.update(outcome="missing", reason="missing_legacy_request")
        elif (
            record.source_digest != row.source_digest
            or record.source != "legacy"
            or record.employee_id != row.employee_id
            or record.leave_type_id != row.leave_type_id
            or record.start_date != row.start_date
            or record.end_date != row.end_date
        ):
            detail.update(outcome="mismatched", reason="request_data_differs")
        elif record.status != row.status:
            if (
                not pre_launch and row.status == "Pending"
                and record.status in {"Approved", "Declined", "Withdrawn"}
            ):
                detail["reason"] = "portal_status_changed"
                continue
            detail.update(outcome="mismatched", reason="status_differs")
        else:
            continue
        failed = True
    for source_key in sorted(committed.keys() - tracked):
        detail = {
            "source_key": source_key, "outcome": "out_of_scope",
            "reason": "namespace_key_not_eligible",
        }
        record = committed[source_key]
        if record.id is not None:
            detail.update(
                employee_id=str(record.employee_id),
                leave_type_id=str(record.leave_type_id),
                start_date=record.start_date.isoformat(),
                end_date=record.end_date.isoformat(),
                current_portal_status=record.status,
            )
        report.rows.append(detail)
        failed = True
    if failed and report.outcome == "succeeded":
        report.outcome = "reconciliation_failed"


async def _set_transaction(
    session: AsyncSession, mode: CutoverMode, namespace: str,
) -> None:
    if session.get_bind().dialect.name != "postgresql":
        return
    if mode == "import":
        await session.execute(text(
            "SET TRANSACTION ISOLATION LEVEL READ COMMITTED",
        ))
        lock_key = int.from_bytes(sha256(
            ("zepplin.cutover:" + namespace).encode("utf-8"),
        ).digest()[:8], "big", signed=True)
        await session.execute(text(
            "SELECT pg_advisory_xact_lock(CAST(:lock_key AS bigint))",
        ), {"lock_key": lock_key})
    else:
        await session.execute(text(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY",
        ))


async def _audit_import(
    session: AsyncSession, report: CutoverReport, actor_id: str,
    outcome: Literal["succeeded", "failed"],
) -> None:
    await append_audit_event(session, AuditEvent(
        actor_id=actor_id, action="leave_cutover_import",
        target_id=report.run_id, outcome=outcome,
    ))


async def audit_failed_import(
    factory: async_sessionmaker[AsyncSession], report: CutoverReport,
    actor_id: str,
) -> None:
    """Append a failed import outcome after the write transaction closes."""
    try:
        async with factory.begin() as session:
            await _audit_import(session, report, actor_id, "failed")
    except SQLAlchemyError:
        report.rows.append({"outcome": "error", "reason": "audit_unavailable"})


async def run_cutover(
    factory: async_sessionmaker[AsyncSession], mode: CutoverMode,
    lines: Iterable[str], options: CutoverOptions, *, run_id: UUID,
    actor_id: str, pre_launch: bool = True,
) -> CutoverReport:
    """Execute a read-only check or independently validate and import."""
    report = CutoverReport(str(run_id))
    namespace = options.source_namespace.strip()
    try:
        async with factory.begin() as session:
            await _set_transaction(session, mode, namespace)
            validation = await validate_cutover(
                session, lines, options, reconcile_scope=mode == "reconcile",
            )
            details = _report_validation(report, validation)
            if validation.issues:
                report.outcome = "validation_failed"
            if mode == "reconcile" and not any(
                issue.field == "csv" or issue.line is None
                for issue in validation.issues
            ):
                await _reconcile(
                    session, namespace, report, validation, details,
                    pre_launch=pre_launch,
                )
            elif mode == "import" and not validation.issues:
                for row in validation.candidates:
                    request_id = uuid4()
                    await session.execute(insert(leave_requests).values(
                        id=request_id, employee_id=row.employee_id,
                        leave_type_id=row.leave_type_id,
                        start_date=row.start_date, end_date=row.end_date,
                        note=row.note, status=row.status, source="legacy",
                    ))
                    await record_lineage(session, row, request_id)
                await _audit_import(session, report, actor_id, "succeeded")
        if mode == "import" and report.outcome == "succeeded":
            report.inserted = len(validation.candidates)
            for row in validation.candidates:
                details[row.line]["outcome"] = "inserted"
    except SQLAlchemyError:
        report.outcome = "database_failed"
    except OSError:
        report.outcome = "input_failed"
        report.invalid += 1
        report.rows.append({"outcome": "invalid", "reason": "unreadable_csv"})
    if mode == "import" and report.outcome != "succeeded":
        await audit_failed_import(factory, report, actor_id)
    return report
