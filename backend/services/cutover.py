"""Validate normalized legacy leave exports and compare immutable lineage."""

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
from typing import TypeVar
from uuid import UUID

from sqlalchemy import Column, Select, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.models import account, import_lineage, leave_types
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
) -> CutoverValidation:
    """Validate a whole CSV without writing and withhold invalid batches."""
    try:
        namespace = _identifier(options.source_namespace, "source_namespace")
        cutover_date = _calendar_date(options.cutover_date, "cutover_date")
    except _InvalidRow as error:
        return CutoverValidation(issues=(_issue(error),))

    issues: list[CutoverIssue] = []
    rows = list(_read_rows(lines, options.statuses, issues))
    lineage = import_lineage.c
    digests = await _fetch_lookup(
        session, select(lineage.source_key, lineage.source_digest).where(
            lineage.source_namespace == namespace,
        ), lineage.source_key, (source_key for _, source_key, _, _ in rows),
    )

    candidates = []
    already_imported = []
    excluded = []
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
            if recorded is None:
                candidates.append(row)
            elif recorded != row.source_digest:
                raise _conflict()
            else:
                already_imported.append(line)
        except _InvalidRow as error:
            issues.append(_issue(error, line))

    async for issue in _check_new_targets(session, candidates):
        issues.append(issue)
    issues.sort(key=lambda issue: issue.line or 0)
    return CutoverValidation(
        tuple(candidates) if not issues else (), tuple(already_imported),
        tuple(excluded), tuple(issues),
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
