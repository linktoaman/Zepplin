# Zepplin

Zepplin is a leave portal scaffold. This task provides the React shell, the
FastAPI liveness endpoint, and the database and audit foundations. The employee
and admin request pages are reserved entry points, not working request flows.

## Local preview

Use Python 3.12+ and Node.js 22.12+ on the Node 22 LTS line. From the repository
root:

```sh
python -m venv backend/.venv
. backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
alembic -c backend/alembic.ini upgrade head
uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, run `npm --prefix frontend run dev` and open
`http://localhost:5173`. Vite forwards `/api` requests to FastAPI. Verify both
origins with `curl -fsS http://127.0.0.1:8000/api/health` and
`curl -fsS http://localhost:5173/api/health`; both return `{"status":"ok"}`.
This endpoint checks process liveness, not database readiness.

| Variable | Scope and default |
| --- | --- |
| `API_PROXY_TARGET` | Vite only. Defaults to `http://127.0.0.1:8000`; set it if the API uses another dev port. |
| `API_DOCS_ENABLED` | FastAPI only. Set `true` locally to enable `/api/docs`; disabled by default. |
| `DATABASE_URL` | Service database URL. Accepts `postgresql://` or `postgresql+psycopg://` for PostgreSQL. Unset or blank uses local SQLite. |
| `DATABASE_MIGRATION_URL` | Alembic-only URL; takes precedence over `DATABASE_URL`. Optional for local preview; required for the managed migration job. |
| `DATABASE_SQLITE_PATH` | Local fallback file, `backend/zepplin.sqlite3` by default. The parent directory must exist and be writable. |

Export backend variables in the environment rather than putting credentials in
source, frontend config, or the image. Use synthetic data in the local SQLite
database. PostgreSQL is the authoritative database outside local development.

## PostgreSQL migrations and audit access

In a dedicated database, have the platform database administrator provision
three separate logins: a schema owner/migrator, a service login, and an operator
login. As a database administrator, establish the two group roles once per
cluster:

```sql
CREATE ROLE zepplin_service NOLOGIN;
CREATE ROLE zepplin_operator NOLOGIN;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO zepplin_migrator;
GRANT USAGE ON SCHEMA public TO zepplin_service, zepplin_operator;
GRANT zepplin_service TO zepplin_app;
GRANT zepplin_operator TO zepplin_import;
```

The examples assume the logins are named `zepplin_migrator`, `zepplin_app`, and
`zepplin_import`. Give each login `CONNECT` on the database. Do not make the
service or operator a database or schema owner, grant either the other's role,
or apply broad default table grants. Require PostgreSQL TLS with server identity
verification (e.g. `sslmode=verify-full` and a trusted CA).

Before starting a managed release, inject the migrator's PostgreSQL URL as
`DATABASE_MIGRATION_URL` into a separate migration job, not the API. Run this
guarded command in the job so missing or non-PostgreSQL configuration fails
before Alembic runs:

```sh
python - <<'PY' && alembic -c backend/alembic.ini upgrade head
from backend.db.connection import DatabaseSettings

settings = DatabaseSettings()
error = "Set DATABASE_MIGRATION_URL to the managed PostgreSQL migrator URL."
if not settings.database_migration_url:
    raise SystemExit(error)
try:
    url = settings.connection_url(migration=True)
except ValueError:
    raise SystemExit(error) from None
if url.get_backend_name() != "postgresql":
    raise SystemExit(error)
PY
```

The initial version creates `audit_event` and grants both roles insert-only
access to specific columns; neither may read, modify, delete, or supply the
database-generated timestamp. Audit reads require separate, restricted access.
To reverse the revision, use the same guard with `downgrade -1` in place of
`upgrade head`. This drops the audit table; use only on disposable data, or
after an approved recovery plan.

Use `append_audit_event` from `backend.db.audit` with an existing async session
transaction. Use trusted IDs, action codes, and outcomes; never include notes,
credentials, tokens, or raw import data. Commit successful changes and their
audit events together; write audit events for rejected imports separately from
rolled-back data changes. Use a distinct operator URL injected as `DATABASE_URL`
only into the operator job when that job is added.

## Production-style preview and image

Run `npm --prefix frontend run build` before starting or restarting FastAPI.
Open `http://127.0.0.1:8000` or a deep link such as `/admin/requests`; the HTML
and hashed assets come from the API origin. `GET /api/v1/unknown` returns a JSON
404 rather than the React shell.

```sh
docker build -t zepplin .
docker run --rm -p 127.0.0.1:8000:8000 zepplin
```

The multi-stage image contains FastAPI, migration code, and the compiled SPA.
For staging and production, inject the managed PostgreSQL service URL from the
platform secret store. Use the same image for the separate Alembic job, with
only the migrator URL. Serve the application behind the platform's HTTPS ingress
as one origin. Confirm the open provider, credential, retention, and operating
decisions in `docs/ard.md` before launch.
