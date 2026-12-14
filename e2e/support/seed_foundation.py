import asyncio
import json
import os
from pathlib import Path
from uuid import UUID

from backend.db.connection import create_database_engine
from backend.db.models import account
from backend.services.accounts import _hash_password


async def seed() -> None:
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "feat-000-foundation.seed.json"
    data = json.loads(fixture.read_text(encoding="utf-8"))
    scenario_ids = {record_id for ids in data["scenarios"].values() for record_id in ids}
    password_hash = _hash_password(os.environ["E2E_INITIAL_PASSWORD"])
    records = [
        {**record, "id": UUID(record["id"]), "password_hash": password_hash}
        for record in data["accounts"]
        if record["id"] in scenario_ids
    ]

    engine = create_database_engine()
    try:
        async with engine.begin() as connection:
            await connection.execute(account.insert(), records)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
