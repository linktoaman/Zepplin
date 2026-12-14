import asyncio
import json
import os
import sys
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from backend.db.connection import create_database_engine
from backend.db.models import account, auth_session, leave_requests, leave_types
from backend.services.accounts import Account, _hash_password
from backend.services.leave import transition_leave


async def run(action, data):
    engine = create_database_engine()
    try:
        if action == "decide":
            factory = async_sessionmaker(engine)
            async with factory() as session:
                admin = (await session.execute(
                    select(account).where(account.c.role == "admin", account.c.active)
                )).mappings().one()
            await transition_leave(
                factory, Account.model_validate(admin), UUID(data["id"][3:]), data["status"],
            )
            return

        if action == "pending":
            async with engine.connect() as connection:
                pending = select(leave_requests.c.id).where(
                    leave_requests.c.id == UUID(data["id"][3:]),
                    leave_requests.c.status == "Pending",
                ).exists()
                print(json.dumps(await connection.scalar(select(pending))))
            return

        employee_ids = [UUID(record["id"]) for record in data["accounts"]]
        type_ids = [UUID(record["id"]) for record in data["leave_types"]]
        async with engine.begin() as connection:
            if action == "seed":
                password_hash = _hash_password(os.environ["E2E_INITIAL_PASSWORD"])
                for record in data["accounts"]:
                    identifier = record["employee_identifier"]
                    await connection.execute(account.update().where(
                        account.c.employee_identifier == identifier,
                    ).values(employee_identifier=f"e2e-foundation:{identifier}"))
                    await connection.execute(account.insert().values(
                        **{**record, "id": UUID(record["id"])}, password_hash=password_hash,
                    ))
                await connection.execute(leave_types.insert(), [
                    {**record, "id": UUID(record["id"])} for record in data["leave_types"]
                ])
                for record in data["requests"]:
                    details = record["detail"]
                    await connection.execute(leave_requests.insert().values(
                        id=UUID(record["id"][3:]), employee_id=UUID(record["employee_id"]),
                        leave_type_id=UUID(details["leave_type"]["id"]),
                        start_date=date.fromisoformat(details["start_date"]),
                        end_date=date.fromisoformat(details["end_date"]),
                        status=details["status"], note=details["note"], source=details["source"],
                    ))
            elif action == "clean":
                await connection.execute(leave_requests.delete().where(
                    leave_requests.c.employee_id.in_(employee_ids),
                ))
                await connection.execute(auth_session.delete().where(
                    auth_session.c.account_id.in_(employee_ids),
                ))
                await connection.execute(account.delete().where(account.c.id.in_(employee_ids)))
                await connection.execute(leave_types.delete().where(leave_types.c.id.in_(type_ids)))
                for record in data["accounts"]:
                    identifier = record["employee_identifier"]
                    await connection.execute(account.update().where(
                        account.c.employee_identifier == f"e2e-foundation:{identifier}",
                    ).values(employee_identifier=identifier))
            else:
                raise ValueError(f"Unknown leave database operation: {action}")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1], json.load(sys.stdin)))
