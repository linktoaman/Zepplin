"""Manage the leave catalog, submissions, and Pending transitions.

After migrating, run ``python -m backend.services.leave`` with
``LEAVE_CATALOG`` set to a JSON array of objects with UUID ``id``,
``label``, and boolean ``active`` fields. Use the migration connection;
entries omitted from the configuration are not changed.
"""

from asyncio import run
from datetime import UTC, date, datetime
from re import fullmatch
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    StrictBool,
    StringConstraints,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings
from sqlalchemy import Select, and_, func, insert, literal, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.db.audit import AuditEvent, append_audit_event
from backend.db.connection import create_database_engine
from backend.db.models import account, leave_requests, leave_types
from backend.services.accounts import Account, SessionFactory

LeaveStatus = Literal["Pending", "Approved", "Declined", "Withdrawn"]
TerminalStatus = Literal["Approved", "Declined", "Withdrawn"]
_TRANSITIONS = {
    "Approved": ("admin", "leave.approve"),
    "Declined": ("admin", "leave.decline"),
    "Withdrawn": ("employee", "leave.withdraw"),
}


def _parse_date(value: object) -> date:
    if not isinstance(value, str) or not fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value,
    ):
        raise ValueError("Use a calendar date in YYYY-MM-DD format.")
    return date.fromisoformat(value)


class LeaveSubmission(BaseModel):
    """Accept only the employee-editable fields of a new request."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    leave_type_id: UUID
    start_date: Annotated[date, BeforeValidator(_parse_date)]
    end_date: Annotated[date, BeforeValidator(_parse_date)]
    note: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True),
    ] | None = None

    @field_validator("end_date")
    @classmethod
    def validate_range(cls, value: date, info: ValidationInfo) -> date:
        """Allow one day or an inclusive range in chronological order."""
        start_date = info.data.get("start_date")
        if start_date is not None and value < start_date:
            raise PydanticCustomError(
                "leave_date_order", "End date must be on or after start date.",
            )
        return value

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        """Store whitespace-only notes as null and reject NUL characters."""
        if value and "\x00" in value:
            raise ValueError("Note contains an unsupported character.")
        return value or None


class LeaveType(BaseModel):
    """Represent a stable catalog identifier and its availability."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    label: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=128,
            pattern=r"^[^\x00-\x1f\x7f]+$",
        ),
    ]
    active: StrictBool


class LeaveCatalogSettings(BaseSettings):
    """Read the operator-approved JSON catalog from LEAVE_CATALOG."""

    leave_catalog: tuple[LeaveType, ...]

    @field_validator("leave_catalog")
    @classmethod
    def unique_ids(
        cls, entries: tuple[LeaveType, ...],
    ) -> tuple[LeaveType, ...]:
        """Reject ambiguous configuration before opening a transaction."""
        if len({entry.id for entry in entries}) != len(entries):
            raise ValueError("Leave catalog IDs must be unique.")
        return entries


class LeaveRequest(BaseModel):
    """Represent committed leave details and lifecycle state."""

    id: UUID
    employee_id: UUID
    leave_type_id: UUID
    start_date: date
    end_date: date
    note: str | None
    status: LeaveStatus
    created_at: AwareDatetime
    updated_at: AwareDatetime
    source: Literal["native", "legacy"]

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def mark_sqlite_utc(cls, value: object) -> object:
        """Interpret SQLite's naive database timestamps as UTC."""
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class EmployeeRequestSummary(BaseModel):
    """Represent the employee-facing fields shared by list and detail."""

    id: UUID
    leave_type_id: UUID
    leave_type_label: str
    start_date: date
    end_date: date
    status: LeaveStatus


class EmployeeRequestDetail(EmployeeRequestSummary):
    """Include the note and origin for an owned request."""

    note: str | None
    source: Literal["native", "legacy"]


class RequestEmployee(BaseModel):
    """Identify the employee in an administrative review."""

    id: UUID
    display_name: str


class AdminRequestSummary(EmployeeRequestSummary):
    """Include the employee's display identity in the Pending queue."""

    employee: RequestEmployee


class AdminRequestDetail(AdminRequestSummary, EmployeeRequestDetail):
    """Include the live overlap summaries for an administrative review."""

    overlaps: list[EmployeeRequestSummary]


class LeaveError(Exception):
    """Carry safe failure details for translation by an API caller."""

    def __init__(
        self, status: int, code: str, message: str,
        *, fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.fields = fields


async def list_active_leave_types(factory: SessionFactory) -> list[LeaveType]:
    """Return only selectable catalog entries in stable display order."""
    async with factory() as session:
        result = await session.execute(
            select(leave_types).where(leave_types.c.active)
            .order_by(leave_types.c.label, leave_types.c.id),
        )
        return [LeaveType.model_validate(row) for row in result.mappings()]


def _request_summaries() -> Select:
    columns = leave_requests.c
    catalog = leave_types.c
    return select(
        columns.id, columns.start_date, columns.end_date, columns.status,
        columns.leave_type_id, catalog.label.label("leave_type_label"),
    ).join_from(
        leave_requests, leave_types, columns.leave_type_id == catalog.id,
    )


def _employee_requests(employee_id: UUID) -> Select:
    return _request_summaries().where(
        leave_requests.c.employee_id == employee_id,
    )


def _admin_requests() -> Select:
    columns = leave_requests.c
    return _request_summaries().join_from(
        leave_requests, account, columns.employee_id == account.c.id,
    ).add_columns(columns.employee_id, account.c.display_name)


def _ordered_requests(statement: Select) -> Select:
    return statement.order_by(
        leave_requests.c.created_at.desc(), leave_requests.c.id.desc(),
    )


def _with_employee(row) -> dict:
    return dict(row, employee=RequestEmployee(
        id=row.employee_id,
        display_name=row.display_name,
    ))


async def list_pending_requests(
    factory: SessionFactory,
) -> list[AdminRequestSummary]:
    """Read the Pending queue with employee display identities."""
    statement = _ordered_requests(_admin_requests().where(
        leave_requests.c.status == "Pending",
    ))
    async with factory() as session:
        result = await session.execute(statement)
        return [
            AdminRequestSummary.model_validate(_with_employee(row))
            for row in result.mappings()
        ]


async def get_admin_request(
    session: AsyncSession, request_id: UUID,
) -> AdminRequestDetail:
    """Read review details and eligible overlaps in one statement."""
    columns = leave_requests.c
    matching_requests = leave_requests.alias("matching_requests")
    match = matching_requests.c
    matching_types = leave_types.alias("matching_types")
    match_fields = (
        match.id, match.leave_type_id,
        matching_types.c.label.label("leave_type_label"),
        match.start_date, match.end_date, match.status,
    )
    statement = (
        _admin_requests()
        .outerjoin_from(leave_requests, matching_requests, and_(
            columns.status == "Pending",
            match.employee_id == columns.employee_id,
            match.id != columns.id,
            match.status.in_(("Pending", "Approved")),
            match.start_date <= columns.end_date,
            match.end_date >= columns.start_date,
        ))
        .outerjoin_from(
            matching_requests, matching_types,
            match.leave_type_id == matching_types.c.id,
        )
        .where(columns.id == request_id)
        .add_columns(
            columns.note, columns.source,
            *(field.label(f"overlap_{field.key}") for field in match_fields),
        )
        .order_by(match.created_at.desc(), match.id.desc())
    )
    result = await session.execute(statement)
    rows = result.mappings().all()
    if not rows:
        raise LeaveError(404, "not_found", "Request is unavailable.")

    overlaps = [
        EmployeeRequestSummary.model_validate({
            field.key: row[f"overlap_{field.key}"] for field in match_fields
        })
        for row in rows if row["overlap_id"] is not None
    ]
    return AdminRequestDetail.model_validate(
        dict(_with_employee(rows[0]), overlaps=overlaps),
    )


async def list_employee_requests(
    factory: SessionFactory, employee_id: UUID,
) -> list[EmployeeRequestSummary]:
    """Read the employee's summaries in descending creation and ID order."""
    statement = _ordered_requests(_employee_requests(employee_id))
    async with factory() as session:
        result = await session.execute(statement)
        return [
            EmployeeRequestSummary.model_validate(row)
            for row in result.mappings()
        ]


async def get_employee_request(
    session: AsyncSession, employee_id: UUID, request_id: UUID,
) -> EmployeeRequestDetail:
    """Read details without distinguishing missing and non-owned IDs."""
    columns = leave_requests.c
    statement = _employee_requests(employee_id).add_columns(
        columns.note, columns.source,
    ).where(columns.id == request_id)
    result = await session.execute(statement)
    row = result.mappings().one_or_none()
    if row is None:
        raise LeaveError(404, "not_found", "Request is unavailable.")
    return EmployeeRequestDetail.model_validate(row)


async def _audit(
    session: AsyncSession, actor: Account, action: str, request_id: UUID,
) -> None:
    await append_audit_event(session, AuditEvent(
        actor_id=str(actor.id), action=action, target_id=str(request_id),
        outcome="succeeded",
    ))


async def submit_leave(
    factory: SessionFactory, actor: Account, data: LeaveSubmission,
) -> LeaveRequest:
    """Submit native Pending leave for an authenticated employee."""
    async with factory.begin() as session:
        return await stage_leave_submission(session, actor, data)


async def stage_leave_submission(
    session: AsyncSession, actor: Account, data: LeaveSubmission,
) -> LeaveRequest:
    """Insert and audit a submission in the caller's transaction."""
    if not actor.active or actor.role != "employee":
        raise LeaveError(403, "forbidden", "Submission is not permitted.")

    request_id = uuid4()
    columns = leave_requests.c
    catalog = leave_types.c
    values = select(
        literal(request_id, columns.id.type),
        literal(actor.id, columns.employee_id.type),
        catalog.id,
        literal(data.start_date, columns.start_date.type),
        literal(data.end_date, columns.end_date.type),
        literal(data.note, columns.note.type),
    ).where(catalog.id == data.leave_type_id, catalog.active)
    statement = insert(leave_requests).from_select(
        [columns.id, columns.employee_id, columns.leave_type_id,
         columns.start_date, columns.end_date, columns.note],
        values,
    ).returning(leave_requests)

    result = await session.execute(statement)
    row = result.mappings().one_or_none()
    if row is None:
        raise LeaveError(
            422, "validation_error", "Invalid input.",
            fields={"leave_type_id": "Select an active leave type."},
        )
    request = LeaveRequest.model_validate(row)
    await _audit(session, actor, "leave.submit", request.id)
    return request


async def transition_leave(
    factory: SessionFactory, actor: Account, request_id: UUID,
    target_status: TerminalStatus,
) -> LeaveRequest:
    """Commit an authorized Pending transition with one audit event."""
    async with factory.begin() as session:
        return await stage_leave_transition(
            session, actor, request_id, target_status,
        )


async def stage_leave_transition(
    session: AsyncSession, actor: Account, request_id: UUID,
    target_status: TerminalStatus,
) -> LeaveRequest:
    """Apply and audit a Pending transition in the caller's transaction."""
    if target_status not in _TRANSITIONS:
        raise LeaveError(422, "validation_error", "Invalid transition.")
    required_role, action = _TRANSITIONS[target_status]
    if not actor.active or actor.role != required_role:
        raise LeaveError(403, "forbidden", "Transition is not permitted.")

    columns = leave_requests.c
    scope = [columns.id == request_id]
    if required_role == "employee":
        scope.append(columns.employee_id == actor.id)
    result = await session.execute(
        update(leave_requests).where(*scope, columns.status == "Pending")
        .values(status=target_status, updated_at=func.now())
        .returning(leave_requests),
    )
    row = result.mappings().one_or_none()
    if row is None:
        exists = await session.scalar(select(columns.id).where(*scope))
        if exists is None:
            raise LeaveError(404, "not_found", "Request is unavailable.")
        raise LeaveError(409, "conflict", "Request is no longer Pending.")

    request = LeaveRequest.model_validate(row)
    await _audit(session, actor, action, request.id)
    return request


async def _provision_catalog(settings: LeaveCatalogSettings) -> None:
    engine = create_database_engine(migration=True)
    try:
        factory = async_sessionmaker(engine)
        insert_catalog = (
            sqlite_insert if engine.dialect.name == "sqlite"
            else postgres_insert
        )
        async with factory.begin() as session:
            for entry in settings.leave_catalog:
                statement = insert_catalog(leave_types).values(
                    **entry.model_dump(),
                )
                await session.execute(statement.on_conflict_do_update(
                    index_elements=[leave_types.c.id],
                    set_={"label": entry.label, "active": entry.active},
                ))
    finally:
        await engine.dispose()


def main() -> None:
    """Upsert LEAVE_CATALOG entries by ID; retire with active=false."""
    try:
        run(_provision_catalog(LeaveCatalogSettings()))
    except (SQLAlchemyError, ValidationError, ValueError):
        raise SystemExit("Leave catalog could not be provisioned.") from None
    print("Leave catalog provisioned.")


if __name__ == "__main__":
    main()
