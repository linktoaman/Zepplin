"""Configure asynchronous PostgreSQL and local SQLite connections."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

DEFAULT_SQLITE_PATH = Path(__file__).resolve().parents[1] / "zepplin.sqlite3"


class DatabaseSettings(BaseSettings):
    """Read role-specific connection URLs and the local fallback path."""

    model_config = SettingsConfigDict(env_ignore_empty=True)

    database_url: SecretStr | None = None
    database_migration_url: SecretStr | None = None
    database_sqlite_path: Path = DEFAULT_SQLITE_PATH

    def connection_url(self, *, migration: bool = False) -> URL:
        """Select the URL and normalize to a supported async driver."""
        configured_url = self.database_migration_url if migration else None
        configured_url = configured_url or self.database_url
        if configured_url is None:
            return URL.create(
                "sqlite+aiosqlite",
                database=str(self.database_sqlite_path.resolve()),
            )

        try:
            url = make_url(configured_url.get_secret_value())
        except ArgumentError:
            raise ValueError("Invalid database connection URL.") from None

        if url.drivername in {"postgres", "postgresql", "postgresql+psycopg"}:
            return url.set(drivername="postgresql+psycopg")
        if url.drivername in {"sqlite", "sqlite+aiosqlite"}:
            return url.set(drivername="sqlite+aiosqlite")
        raise ValueError("Use PostgreSQL or local SQLite for database access.")


def create_database_engine(
    settings: DatabaseSettings | None = None, *, migration: bool = False,
) -> AsyncEngine:
    """Build an async engine for the caller to share and dispose."""
    url = (settings or DatabaseSettings()).connection_url(migration=migration)
    if url.get_backend_name() == "sqlite":
        return create_async_engine(url, connect_args={"autocommit": False})
    return create_async_engine(
        url,
        connect_args={"options": "-csearch_path=public"},
        pool_pre_ping=True,
    )
