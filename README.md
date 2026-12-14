# Zepplin

Zepplin is a leave portal scaffold with account administration, password setup,
and session APIs. The employee and admin request pages are reserved entry
points, not working request flows.

## Local preview

Use Python 3.12+ and Node.js 22.12+ on the Node 22 LTS line. From the repository
root:

```sh
python -m venv backend/.venv
. backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
alembic -c backend/alembic.ini upgrade head
uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

In a second terminal, run `npm --prefix frontend run dev` and open
`http://localhost:5173`. Vite forwards `/api` requests to FastAPI. Verify both
origins with `curl -fsS http://127.0.0.1:8000/api/health` and
`curl -fsS http://localhost:5173/api/health`; both return `{"status":"ok"}`.
This endpoint checks process liveness, not database readiness.
FastAPI upgrades local SQLite at startup; the explicit local migration command
also allows provisioning the administrator before starting the server.

| Variable | Scope and default |
| --- | --- |
| `API_PROXY_TARGET` | Vite only. Defaults to `http://127.0.0.1:8000`; set it if the API uses another dev port. |
| `API_DOCS_ENABLED` | FastAPI only. Set `true` locally to enable `/api/docs`; disabled by default. |
| `DATABASE_URL` | Service database URL. Accepts `postgresql://` or `postgresql+psycopg://` for PostgreSQL. Unset or blank uses local SQLite. |
| `DATABASE_MIGRATION_URL` | Alembic-only URL; takes precedence over `DATABASE_URL`. Optional for local preview; required for the managed migration job. |
| `DATABASE_SQLITE_PATH` | Local fallback file, `backend/zepplin.sqlite3` by default. The parent directory must exist and be writable. |
| `AUTH_ORIGIN` | Exact public origin without a trailing slash, e.g. `https://leave.example.com`. Required behind HTTPS ingress; if unset, writes only accept the matching local loopback HTTP origin. |
| `AUTH_SETUP_TTL_SECONDS`, `AUTH_SESSION_TTL_SECONDS` | Local defaults: `3600` and `28800`. |
| `AUTH_RATE_WINDOW_SECONDS`, `AUTH_SIGN_IN_SOURCE_LIMIT`, `AUTH_SIGN_IN_IDENTIFIER_LIMIT`, `AUTH_SETUP_SOURCE_LIMIT` | Local defaults: `60`, `30`, `8`, `15`. Limits are shared through the database. |

Export backend variables in the environment rather than putting credentials in
source, frontend config, or the image. Use synthetic data in the local SQLite
database. PostgreSQL is the authoritative database outside local development.

## Accounts and setup

After migrating, run `python -m backend.services.accounts IDENTIFIER "Display Name"`
from a trusted interactive terminal. Enter the administrator password at the
hidden prompt. Run this once, using synthetic data locally and the restricted
schema migrator connection (`DATABASE_MIGRATION_URL`) in managed environments.
Do not grant the API or import login that connection. PostgreSQL prevents the
API's database role from inserting the administrator role; both databases
enforce a single designated admin. Use at least 12 characters for a new
password locally; production password and recovery policy are not yet approved.

Clients send the exact browser `Origin` on writes. Sign in at
`POST /api/v1/auth/sign-in` with `identifier` and `password`, retain its session
cookie, and use the returned `csrf_token` as `X-CSRF-Token` for authenticated
writes. `GET /api/v1/auth/session` reloads identity and the CSRF token; sign-out
revokes and clears the cookie. In the portal, administrators open **Employee
accounts** to create, reset, or disable an account. Create and reset show the
returned setup link once; copy it for private delivery to the intended employee
before hiding it or leaving the page. If a write outcome is uncertain, refresh
the account list and deliberately reset the account if a replacement is needed.
The setup page strips the token fragment from the address bar before rendering
and returns employees to credential sign-in after they set their password.
Never store a returned link, and do not automatically retry create, reset, or
setup after an uncertain response.

At ingress and in telemetry, disable request and response body capture and
redact credential, cookie, `Set-Cookie`, and CSRF headers. Do not record query
strings, setup links, notes, or browser replay data. Keep Uvicorn access logs
disabled and configure ingress to forward source IP and scheme only through
trusted hops; restrict Uvicorn's `--forwarded-allow-ips` to those proxies. Plan
restricted maintenance for expired `auth_session`, `password_setup_token`, and
`auth_rate_limit` rows (`expires_at` is Unix seconds). Confirm retention,
private link delivery, recovery, and rate-limit policy before launch.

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
before Alembic runs. Provide the business-approved `LEAVE_CATALOG` in that same
job as a JSON array of objects with a stable UUID `id`, a `label` of 1–128
characters, and a boolean `active`, for example (shape only; not seed data):

```json
[{"id":"d6f20ee7-3402-42d0-9300-20a21c3bcbad","label":"Approved label","active":true}]
```

```sh
python - <<'PY' && alembic -c backend/alembic.ini upgrade head && python -m backend.services.leave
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

The final command provisions the catalog after the upgrade using
`DATABASE_MIGRATION_URL`, not the API service login. It upserts by ID; retire
an existing type by including its ID with `"active": false`. Omitting a type
does not retire it. Before enabling submissions, use the migrator connection
to check that the nonempty result below matches the approved active IDs and
labels exactly. Stop the rollout if provisioning fails or the results differ.

```sql
SELECT id, label FROM public.leave_types WHERE active ORDER BY label, id;
```

The initial version creates `audit_event` and grants both roles insert-only
access to specific columns; neither may read, modify, delete, or supply the
database-generated timestamp. Audit reads require separate, restricted access.
To reverse migrations, use the same guard with an explicit `downgrade` target
in place of `upgrade head` and omit the catalog command. Reversing the accounts
revision drops account and auth data; reversing the initial revision also
drops the audit table. Use only on disposable data or after an approved
recovery plan.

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
platform secret store. Use the same image for the separate migration and
catalog job, with the migrator URL and approved catalog configuration. Serve
the application behind the platform's HTTPS ingress as one origin. Confirm the
open provider, credential, retention, and operating decisions in `docs/ard.md`
before launch.

## Release verification

Use the [release runbook](docs/release-runbook.md) for targeted account and
session checks, disposable PostgreSQL test setup, evidence gates, and pending
configuration decisions. The [infrastructure requirements](infra/README.md)
describe the provider-dependent IaC scope. Persistent staging uses synthetic
data only; never copy production records, credentials, or backups into staging.

For the PostgreSQL leave transition race, use a separate fresh, empty,
disposable `zepplin_test_*` database with the two group roles above. Set
`ZEPPLIN_TEST_POSTGRES_URL` to the temporary test database owner's URL; that
login must be allowed to `SET ROLE zepplin_service`. From `backend/`, run
`pytest -rs tests/test_leave.py -k 'terminal_transition and postgres'`. The
owner runs migrations and reads audits; the two competing transactions use
the service role. Tear down the test database afterward. Without the URL the
PostgreSQL variant skips and the SQLite variant remains available.
