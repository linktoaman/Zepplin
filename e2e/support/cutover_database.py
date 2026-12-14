import asyncio
import json
import os
import pwd
import secrets
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import UUID

import psycopg
import uvicorn
from alembic import command
from alembic.config import Config
from psycopg import sql

from backend.db.connection import DatabaseSettings, create_database_engine
from backend.db.models import account, leave_types
from backend.services.accounts import _hash_password
from backend.src.main import create_app

SUPPORT = Path(__file__).resolve().parent
TMP = SUPPORT.parent / ".tmp"
CONNECTIONS = TMP / "cutover-connections.json"
PG_PORT = 15432


def url(role, password):
    return f"postgresql://{role}:{password}@127.0.0.1:{PG_PORT}/postgres"


def stop_server(_signal, _frame):
    raise SystemExit(0)


def serve():
    signal.signal(signal.SIGTERM, stop_server)
    password = secrets.token_hex(24)
    admin_url = url("postgres", password)
    role_passwords = {
        role: secrets.token_hex(24) for role in ("zepplin_service", "zepplin_operator")
    }
    with tempfile.TemporaryDirectory(prefix="cutover-pg-", dir=TMP) as directory:
        subprocess_user = {}
        if os.geteuid() == 0:
            nobody = pwd.getpwnam("nobody")
            os.chown(directory, nobody.pw_uid, nobody.pw_gid)
            subprocess_user = {"user": nobody.pw_uid, "group": nobody.pw_gid, "extra_groups": []}
        with subprocess.Popen(
            ["node", str(SUPPORT / "cutover-postgres.mjs")],
            env={**os.environ, "TMPDIR": directory, "E2E_PG_PASSWORD": password,
                 "E2E_PG_PORT": str(PG_PORT)},
            stdout=subprocess.PIPE, text=True, **subprocess_user,
        ) as pg:
            try:
                if pg.stdout.readline().strip() != "ready":
                    raise RuntimeError("The isolated cutover PostgreSQL server failed to start.")
                with psycopg.connect(admin_url) as connection:
                    for role, secret in role_passwords.items():
                        connection.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                            sql.Identifier(role), sql.Literal(secret),
                        ))
                os.environ["DATABASE_MIGRATION_URL"] = admin_url
                command.upgrade(Config("backend/alembic.ini"), "head")
                CONNECTIONS.unlink(missing_ok=True)
                with os.fdopen(
                    os.open(CONNECTIONS, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w",
                ) as stream:
                    json.dump({"admin": admin_url, "operator": url(
                        "zepplin_operator", role_passwords["zepplin_operator"],
                    )}, stream)
                settings = DatabaseSettings(database_url=url(
                    "zepplin_service", role_passwords["zepplin_service"],
                ))
                app = create_app(TMP / "cutover-frontend", database_settings=settings)
                uvicorn.run(app, host="127.0.0.1", port=int(os.environ["E2E_BACKEND_PORT"]),
                            access_log=False)
            finally:
                CONNECTIONS.unlink(missing_ok=True)
                if pg.poll() is None:
                    pg.terminate()


async def reset(data):
    connections = json.loads(CONNECTIONS.read_text(encoding="utf-8"))
    engine = create_database_engine(DatabaseSettings(database_url=connections["admin"]))
    try:
        async with engine.begin() as connection:
            await connection.exec_driver_sql("SET LOCAL session_replication_role = replica")
            await connection.exec_driver_sql(
                "TRUNCATE account, leave_types, audit_event, auth_rate_limit CASCADE",
            )
            await connection.exec_driver_sql("SET LOCAL session_replication_role = origin")
            password_hash = _hash_password(os.environ["E2E_INITIAL_PASSWORD"])
            await connection.execute(account.insert(), [
                {**record, "id": UUID(record["id"]), "password_hash": password_hash}
                for record in data["accounts"]
            ])
            await connection.execute(leave_types.insert(), [
                {**record, "id": UUID(record["id"])} for record in data["leave_types"]
            ])
    finally:
        await engine.dispose()


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve()
    else:
        asyncio.run(reset(json.load(sys.stdin)))
