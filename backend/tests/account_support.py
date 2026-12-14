"""Shared request helpers for account and session tests."""

from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import AsyncClient, Response

__all__ = [
    "ACCOUNTS", "AUTH", "EMPLOYEE", "ORIGIN", "expect", "redeem",
    "setup_token", "sign_in",
]

ORIGIN = "https://portal.invalid"
AUTH = "/api/v1/auth"
ACCOUNTS = "/api/v1/admin/accounts"
EMPLOYEE = {"employee_identifier": "employee-01", "display_name": "Employee"}


def expect(response: Response, status: int) -> None:
    """Check status and prevent caching of sensitive responses."""
    if response.status_code != status:
        pytest.fail(f"Expected HTTP {status}, got {response.status_code}.")
    if response.headers.get("cache-control") != "no-store":
        pytest.fail("A sensitive response is missing no-store.")


def setup_token(response: Response) -> str:
    """Read the token from a same-origin, fragment-only setup link."""
    link = urlsplit(response.json()["setup_url"])
    if (
        f"{link.scheme}://{link.netloc}" != ORIGIN
        or link.path != "/password-setup" or link.query
    ):
        pytest.fail("Expected a same-origin fragment-only setup link.")
    return parse_qs(link.fragment)["token"][0]


async def sign_in(
    client: AsyncClient, identifier: str, password: str,
) -> Response:
    """Submit sign-in credentials."""
    return await client.post(f"{AUTH}/sign-in", json={
        "identifier": identifier, "password": password,
    })


async def redeem(
    client: AsyncClient, token: str, password: str,
) -> Response:
    """Submit a setup token and the new password."""
    return await client.post(f"{AUTH}/password-setup", json={
        "token": token, "password": password,
    })
