"""Provide isolated, same-origin account API clients."""

from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from secrets import token_urlsafe

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.api.auth import session_factory
from backend.api.main import create_app
from backend.db.connection import DatabaseSettings
from backend.services.accounts import AccountInput, bootstrap_admin
from backend.services.sessions import AuthSettings
from backend.tests.account_support import ORIGIN, expect, sign_in


@pytest.fixture(scope="module")
def account_client_context():
    """Create a context with admin and employee clients and database access."""
    @asynccontextmanager
    async def clients(
        tmp_path: Path,
        database: DatabaseSettings | None = None,
        session_class: type[AsyncSession] = AsyncSession,
    ):
        app = create_app(
            tmp_path,
            database_settings=database or DatabaseSettings(
                database_url=None,
                database_sqlite_path=tmp_path / "accounts.db",
            ),
            authentication_settings=AuthSettings(auth_origin=ORIGIN),
        )
        async with app.router.lifespan_context(app):
            factory = app.state.session_factory
            if session_class is not AsyncSession:
                factory = async_sessionmaker(
                    factory.kw["bind"], class_=session_class,
                )

                async def override_factory():
                    return factory

                app.dependency_overrides[session_factory] = override_factory

            try:
                password = token_urlsafe(24)
                admin_id = await bootstrap_admin(
                    factory,
                    AccountInput(
                        employee_identifier="admin-01",
                        display_name="Administrator",
                    ),
                    password,
                )
                params = {
                    "transport": ASGITransport(app=app), "base_url": ORIGIN,
                    "headers": {"Origin": ORIGIN},
                }
                async with (
                    AsyncClient(**params) as admin,
                    AsyncClient(**params) as user,
                ):
                    signed_in = await sign_in(admin, "admin-01", password)
                    expect(signed_in, 200)
                    csrf = signed_in.json()["csrf_token"]
                    admin.headers["X-CSRF-Token"] = csrf
                    yield admin, user, factory, admin_id
            finally:
                app.dependency_overrides.clear()

    return clients


@pytest.fixture
def account_clients(tmp_path: Path, account_client_context):
    """Bind the API client context to an isolated per-test path."""
    return partial(account_client_context, tmp_path)
