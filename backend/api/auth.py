"""Expose account authentication and reusable authorization dependencies."""

from secrets import compare_digest
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.services import accounts, sessions
from backend.services.accounts import (
    Account,
    AccountError,
    AccountText,
    NewPassword,
    SessionFactory,
)
from backend.services.sessions import LOOPBACK, AuthSettings, Identity

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])


class SignInInput(BaseModel):
    """Accept only the submitted identifier and password."""

    model_config = ConfigDict(extra="forbid")

    identifier: AccountText
    password: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class SetupInput(BaseModel):
    """Accept a one-time token and a new password."""

    model_config = ConfigDict(extra="forbid")

    token: Annotated[str, StringConstraints(max_length=128)]
    password: NewPassword


async def session_factory(request: Request) -> SessionFactory:
    """Provide the application-scoped database session factory."""
    return request.app.state.session_factory


async def auth_settings(request: Request) -> AuthSettings:
    """Provide the configured authentication settings."""
    return request.app.state.auth_settings


Database = Annotated[SessionFactory, Depends(session_factory)]
Settings = Annotated[AuthSettings, Depends(auth_settings)]


async def require_same_origin(request: Request, settings: Settings) -> str:
    """Reject writes without an exact trusted browser origin."""
    expected = settings.auth_origin
    if expected is None and request.url.scheme == "http":
        effective = urlsplit(str(request.url))
        if effective.hostname in LOOPBACK:
            expected = f"http://{effective.netloc}"

    if (
        expected is None or request.headers.getlist("origin") != [expected]
        or request.headers.get("sec-fetch-site") == "cross-site"
    ):
        raise AccountError(403, "forbidden", "Request origin is not allowed.")
    return expected


SameOrigin = Annotated[str, Depends(require_same_origin)]


def _cookie_options(
    request: Request, settings: AuthSettings,
) -> tuple[str, bool]:
    secure = request.url.scheme == "https" or (
        settings.auth_origin is not None
        and settings.auth_origin.startswith("https://")
    )
    return ("__Host-zepplin_session" if secure else "zepplin_session", secure)


async def current_session_token(request: Request, settings: Settings) -> str:
    """Read the opaque session cookie or return an unsigned error."""
    name, _ = _cookie_options(request, settings)
    token = request.cookies.get(name)
    if not token or len(token) != 43 or not token.isascii():
        raise AccountError(401, "unauthenticated", "Sign in required.")
    return token


SessionToken = Annotated[str, Depends(current_session_token)]


async def require_identity(
    database: Database, token: SessionToken,
) -> Identity:
    """Authenticate the current active account on each protected request."""
    return await sessions.load_identity(database, token)


ActiveIdentity = Annotated[Identity, Depends(require_identity)]


async def require_active_account(identity: ActiveIdentity) -> Account:
    """Expose the current active account for protected feature endpoints."""
    return identity.account


ActiveAccount = Annotated[Account, Depends(require_active_account)]


async def require_admin(account: ActiveAccount) -> Account:
    """Require the designated administrator for administrative operations."""
    if account.role != "admin":
        raise AccountError(403, "forbidden", "Administrator access required.")
    return account


Administrator = Annotated[Account, Depends(require_admin)]


async def require_employee(account: ActiveAccount) -> Account:
    """Require an employee account for employee operations."""
    if account.role != "employee":
        raise AccountError(403, "forbidden", "Employee access required.")
    return account


async def require_csrf(
    request: Request, identity: ActiveIdentity, origin: SameOrigin,
) -> str:
    """Validate the write token bound to the authenticated session."""
    submitted = request.headers.getlist("x-csrf-token")
    if len(submitted) != 1 or not compare_digest(
        submitted[0].encode(), identity.csrf_token.encode(),
    ):
        raise AccountError(403, "forbidden", "Request could not be verified.")
    return origin


VerifiedWrite = Annotated[str, Depends(require_csrf)]


def _source(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/sign-in", response_model=Identity, summary="Sign in")
async def sign_in(
    data: SignInInput, request: Request, response: Response,
    database: Database, settings: Settings, _origin: SameOrigin,
) -> Identity:
    """Set a new opaque cookie and return public session identity."""
    await sessions.enforce_rate_limit(database, (
        (
            f"sign-in:source:{_source(request)}",
            settings.auth_sign_in_source_limit,
        ),
        (
            f"sign-in:identifier:{data.identifier}",
            settings.auth_sign_in_identifier_limit,
        ),
    ), settings.auth_rate_window_seconds)
    name, secure = _cookie_options(request, settings)
    identity, token = await sessions.sign_in(
        database, data.identifier, data.password,
        settings.auth_session_ttl_seconds, request.cookies.get(name),
    )
    response.set_cookie(
        name, token, max_age=settings.auth_session_ttl_seconds,
        secure=secure, httponly=True, samesite="lax",
    )
    return identity


@router.get("/session", response_model=Identity, summary="Reload identity")
async def get_session(identity: ActiveIdentity) -> Identity:
    """Return identity and the CSRF value for the current session."""
    return identity


@router.post("/sign-out", status_code=204, summary="Sign out")
async def sign_out(
    request: Request, database: Database, settings: Settings,
    token: SessionToken, _verified: VerifiedWrite,
) -> Response:
    """Revoke the authenticated session and expire the browser cookie."""
    await sessions.sign_out(database, token)
    name, secure = _cookie_options(request, settings)
    response = Response(status_code=204)
    response.delete_cookie(name, secure=secure, httponly=True, samesite="lax")
    return response


@router.post("/password-setup", status_code=204, summary="Set a password")
async def password_setup(
    data: SetupInput, request: Request, database: Database,
    settings: Settings, _origin: SameOrigin,
) -> Response:
    """Redeem a one-time token without signing the caller in."""
    await sessions.enforce_rate_limit(database, (
        (f"setup:source:{_source(request)}", settings.auth_setup_source_limit),
    ), settings.auth_rate_window_seconds)
    await accounts.redeem_setup(database, data.token, data.password)
    return Response(status_code=204)
