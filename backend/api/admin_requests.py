"""Expose the designated administrator's leave review and decision API."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from backend.api.auth import Administrator, Database, VerifiedWrite
from backend.api.leave_contracts import (
    RequestDetail,
    RequestError,
    RequestSummary,
    parse_request_id,
    public_summary_fields,
)
from backend.services import leave

router = APIRouter(
    prefix="/api/v1/admin/requests", tags=["admin leave"],
    responses={
        401: {
            "model": RequestError,
            "description": "Sign-in required",
        },
        403: {"model": RequestError, "description": "Access denied"},
        503: {"model": RequestError, "description": "Unavailable"},
    },
)
_NOT_FOUND = {"model": RequestError, "description": "Not found"}


class AdminRequestSummary(RequestSummary):
    """Expose a queue item's summary and employee, but not its note."""

    employee: leave.RequestEmployee


class AdminRequestDetail(RequestDetail):
    """Expose review details and summary-only overlaps."""

    employee: leave.RequestEmployee
    has_overlap: bool
    overlaps: list[RequestSummary]


class DecisionInput(BaseModel):
    """Accept exactly an approval or a decline."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["Approved", "Declined"]


def _public_detail(detail: leave.AdminRequestDetail) -> AdminRequestDetail:
    return AdminRequestDetail(
        **public_summary_fields(detail),
        employee=detail.employee,
        note=detail.note,
        source=detail.source,
        has_overlap=bool(detail.overlaps),
        overlaps=[
            RequestSummary(**public_summary_fields(match))
            for match in detail.overlaps
        ],
    )


@router.get(
    "", response_model=list[AdminRequestSummary], summary="List Pending leave",
)
async def list_requests(
    database: Database, _administrator: Administrator,
) -> list[AdminRequestSummary]:
    """Return the Pending queue newest first, with a stable ID tie-break."""
    return [
        AdminRequestSummary(
            **public_summary_fields(summary),
            employee=summary.employee,
        )
        for summary in await leave.list_pending_requests(database)
    ]


@router.get(
    "/{id}", response_model=AdminRequestDetail, summary="Review leave",
    responses={404: _NOT_FOUND},
)
async def get_request(
    id: str, database: Database, _administrator: Administrator,
) -> AdminRequestDetail:
    """Return current leave details for an administrator's review."""
    request_id = parse_request_id(id)
    async with database() as session:
        return _public_detail(await leave.get_admin_request(
            session, request_id,
        ))


@router.post(
    "/{id}/decision", response_model=AdminRequestDetail,
    summary="Decide Pending leave",
    responses={
        404: _NOT_FOUND,
        409: {"model": RequestError, "description": "Not Pending"},
        422: {"model": RequestError, "description": "Invalid input"},
    },
)
async def decide_request(
    id: str, data: DecisionInput, database: Database,
    administrator: Administrator, _verified: VerifiedWrite,
) -> AdminRequestDetail:
    """Commit the decision and audit event before returning the update."""
    request_id = parse_request_id(id)
    async with database.begin() as session:
        await leave.stage_leave_transition(
            session, administrator, request_id, data.status,
        )
        detail = _public_detail(await leave.get_admin_request(
            session, request_id,
        ))
    return detail
