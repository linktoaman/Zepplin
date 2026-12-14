"""Expose the authenticated employee leave catalog and request contracts."""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.auth import Database, VerifiedWrite, require_employee
from backend.services import leave
from backend.services.accounts import Account
from backend.services.leave import LeaveError, LeaveStatus, LeaveSubmission

Employee = Annotated[Account, Depends(require_employee)]

_REQUIRED = {
    "leave_type_id": "Select a leave type.",
    "start_date": "Enter a start date.",
    "end_date": "Enter an end date.",
}
_INVALID = {
    "leave_type_id": "Select an active leave type.",
    "start_date": "Enter a valid start date (YYYY-MM-DD).",
    "end_date": "Enter a valid end date (YYYY-MM-DD).",
    "note": "Enter a valid note.",
}


class LeaveTypeOption(BaseModel):
    """Expose the catalog ID and display label only."""

    id: UUID
    label: str


class RequestSummary(BaseModel):
    """Represent an employee's request in the list view."""

    id: str
    leave_type: LeaveTypeOption
    start_date: date
    end_date: date
    status: LeaveStatus


class RequestDetail(RequestSummary):
    """Represent a request with its optional note and origin."""

    note: str | None
    source: Literal["native", "legacy"]


class RequestError(BaseModel):
    """Describe a client-safe error and optional form field messages."""

    code: str
    message: str
    fields: dict[str, str] | None = None


async def handle_leave_error(
    _request: Request, error: LeaveError,
) -> JSONResponse:
    """Return the API error envelope without internal details."""
    payload = RequestError(
        code=error.code, message=str(error), fields=error.fields,
    )
    return JSONResponse(
        payload.model_dump(exclude_none=True), status_code=error.status,
    )


def _field_errors(error: RequestValidationError) -> dict[str, str]:
    fields = {}
    for issue in error.errors():
        location = issue["loc"]
        kind = issue["type"]
        if location == ("body",) and kind == "missing":
            fields.update(_REQUIRED)
        if len(location) != 2 or location[0] != "body":
            continue
        field = location[1]
        if field not in _INVALID or kind == "extra_forbidden":
            continue
        value = issue.get("input")
        blank = value is None or (isinstance(value, str) and not value.strip())
        if kind == "leave_date_order":
            fields[field] = issue["msg"]
        elif field in _REQUIRED and (kind == "missing" or blank):
            fields[field] = _REQUIRED[field]
        else:
            fields[field] = _INVALID[field]
    return fields


class LeaveRoute(APIRoute):
    """Normalize request validation only for employee leave forms."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        """Translate validation failures without exposing submitted values."""
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as error:
                raise LeaveError(
                    422, "validation_error", "Invalid input.",
                    fields=_field_errors(error) or None,
                ) from None

        return handle


router = APIRouter(
    prefix="/api/v1", tags=["employee leave"], route_class=LeaveRoute,
    responses={
        401: {"model": RequestError, "description": "Sign-in required"},
        403: {"model": RequestError, "description": "Access denied"},
        503: {"model": RequestError, "description": "Service unavailable"},
    },
)

_NOT_FOUND = {"model": RequestError, "description": "Request unavailable"}


def _public_id(request_id: UUID) -> str:
    return f"LR-{request_id}"


def _request_id(reference: str) -> UUID:
    if reference.startswith("LR-") and len(reference) == 39:
        try:
            request_id = UUID(reference[3:])
        except ValueError:
            pass
        else:
            if _public_id(request_id) == reference:
                return request_id
    raise LeaveError(404, "not_found", "Request is unavailable.")


def _public_summary_fields(summary: leave.EmployeeRequestSummary) -> dict:
    return {
        "id": _public_id(summary.id),
        "leave_type": LeaveTypeOption(
            id=summary.leave_type_id, label=summary.leave_type_label,
        ),
        "start_date": summary.start_date,
        "end_date": summary.end_date,
        "status": summary.status,
    }


async def _detail(
    session: AsyncSession, employee_id: UUID, request_id: UUID,
) -> RequestDetail:
    detail = await leave.get_employee_request(session, employee_id, request_id)
    return RequestDetail(
        **_public_summary_fields(detail), note=detail.note, source=detail.source,
    )


@router.get("/leave-types", response_model=list[LeaveTypeOption])
async def list_leave_types(
    database: Database, _employee: Employee,
) -> list[LeaveTypeOption]:
    """List only the active types available for selection."""
    return [
        LeaveTypeOption(id=entry.id, label=entry.label)
        for entry in await leave.list_active_leave_types(database)
    ]


@router.get("/requests", response_model=list[RequestSummary])
async def list_requests(
    database: Database, employee: Employee,
) -> list[RequestSummary]:
    """List the signed-in employee's requests, newest first."""
    summaries = await leave.list_employee_requests(database, employee.id)
    return [
        RequestSummary(**_public_summary_fields(summary))
        for summary in summaries
    ]


@router.post(
    "/requests", status_code=201, response_model=RequestDetail,
    responses={422: {"model": RequestError, "description": "Invalid input"}},
)
async def create_request(
    data: LeaveSubmission, database: Database, employee: Employee,
    _verified: VerifiedWrite,
) -> RequestDetail:
    """Submit a Pending request and return its committed detail."""
    async with database.begin() as session:
        submitted = await leave.stage_leave_submission(session, employee, data)
        response = await _detail(session, employee.id, submitted.id)
    return response


@router.get(
    "/requests/{id}", response_model=RequestDetail,
    responses={404: _NOT_FOUND},
)
async def get_request(
    id: str, database: Database, employee: Employee,
) -> RequestDetail:
    """Read current details for a request owned by the signed-in employee."""
    request_id = _request_id(id)
    async with database() as session:
        return await _detail(session, employee.id, request_id)


@router.post(
    "/requests/{id}/withdraw", response_model=RequestDetail,
    responses={
        404: _NOT_FOUND,
        409: {"model": RequestError, "description": "Request is not Pending"},
    },
)
async def withdraw_request(
    id: str, database: Database, employee: Employee, _verified: VerifiedWrite,
) -> RequestDetail:
    """Withdraw an owned Pending request and return its committed detail."""
    request_id = _request_id(id)
    async with database.begin() as session:
        await leave.stage_leave_transition(
            session, employee, request_id, "Withdrawn",
        )
        response = await _detail(session, employee.id, request_id)
    return response
