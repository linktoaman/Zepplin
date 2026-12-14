"""Expose employee account administration to the designated administrator."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.api.auth import Database, Settings, VerifiedWrite, require_admin
from backend.services import accounts
from backend.services.accounts import Account, AccountInput

router = APIRouter(prefix="/api/v1/admin/accounts", tags=["accounts"])
Administrator = Annotated[Account, Depends(require_admin)]


class AccountResult(BaseModel):
    """Return only the updated account's public fields."""

    account: Account


class SetupResult(AccountResult):
    """Return the employee identity and the newly issued link only once."""

    setup_url: str


def _setup_url(origin: str, token: str) -> str:
    return f"{origin}/password-setup#token={token}"


@router.get("", response_model=list[Account], summary="List employees")
async def list_employees(
    database: Database, _administrator: Administrator,
) -> list[Account]:
    """Return employee accounts, including those that are disabled."""
    return await accounts.list_employees(database)


@router.post("", status_code=201, response_model=SetupResult)
async def create_employee(
    data: AccountInput, database: Database, settings: Settings,
    administrator: Administrator, origin: VerifiedWrite,
) -> SetupResult:
    """Create an employee and return the privately delivered setup link."""
    employee, token = await accounts.create_employee(
        database, data, administrator.id, settings.auth_setup_ttl_seconds,
    )
    return SetupResult(account=employee, setup_url=_setup_url(origin, token))


@router.post("/{id}/reset", response_model=SetupResult)
async def reset_employee(
    id: UUID, database: Database, settings: Settings,
    administrator: Administrator, origin: VerifiedWrite,
) -> SetupResult:
    """Revoke existing credentials and return a replacement setup link."""
    employee, token = await accounts.change_employee(
        database, id, administrator.id,
        reset_ttl=settings.auth_setup_ttl_seconds,
    )
    if token is None:
        raise RuntimeError("Reset did not issue a setup token.")
    return SetupResult(account=employee, setup_url=_setup_url(origin, token))


@router.post("/{id}/disable", response_model=AccountResult)
async def disable_employee(
    id: UUID, database: Database, administrator: Administrator,
    _verified: VerifiedWrite,
) -> AccountResult:
    """Disable the employee and revoke credentials without deleting it."""
    employee, _ = await accounts.change_employee(
        database, id, administrator.id,
    )
    return AccountResult(account=employee)
