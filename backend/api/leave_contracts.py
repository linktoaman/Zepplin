"""Define public leave contracts shared by employee and admin routes."""

from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from backend.services.leave import (
    EmployeeRequestSummary,
    LeaveError,
    LeaveStatus,
)


class LeaveTypeOption(BaseModel):
    """Expose the catalog ID and display label only."""

    id: UUID
    label: str


class RequestSummary(BaseModel):
    """Represent a leave request without its note or origin."""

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


def _public_id(request_id: UUID) -> str:
    return f"LR-{request_id}"


def parse_request_id(reference: str) -> UUID:
    """Parse a canonical public leave reference or report it unavailable."""
    if reference.startswith("LR-") and len(reference) == 39:
        try:
            request_id = UUID(reference[3:])
        except ValueError:
            pass
        else:
            if _public_id(request_id) == reference:
                return request_id
    raise LeaveError(404, "not_found", "Request is unavailable.")


def public_summary_fields(summary: EmployeeRequestSummary) -> dict:
    """Serialize only the fields in the shared public summary contract."""
    return {
        "id": _public_id(summary.id),
        "leave_type": LeaveTypeOption(
            id=summary.leave_type_id, label=summary.leave_type_label,
        ),
        "start_date": summary.start_date,
        "end_date": summary.end_date,
        "status": summary.status,
    }
