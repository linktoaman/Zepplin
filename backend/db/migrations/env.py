"""Run versioned database upgrades in a transaction."""

import asyncio

from alembic import context
from sqlalchemy import Connection

from backend.db.connection import create_database_engine
from backend.db.models import metadata


def _run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=metadata,
        transactional_ddl=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _migrate() -> None:
    engine = create_database_engine(migration=True)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(_run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Migrations require an online database connection.")

connection = context.config.attributes.get("connection")
if connection is None:
    asyncio.run(_migrate())
else:
    _run_migrations(connection)
