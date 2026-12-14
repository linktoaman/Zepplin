#!/usr/bin/env bash
set -euo pipefail

mkdir -p e2e/.tmp
venv=e2e/.tmp/backend-venv
if [[ ! -x "$venv/bin/python" ]]; then
  python3 -m venv "$venv"
fi
if [[ ! -f "$venv/requirements-runtime.txt" ]] ||
  ! cmp -s backend/requirements-runtime.txt "$venv/requirements-runtime.txt"; then
  "$venv/bin/python" -m pip install -r backend/requirements-runtime.txt
  cp backend/requirements-runtime.txt "$venv/requirements-runtime.txt"
fi

export PYTHONDONTWRITEBYTECODE=1
if [[ "${1:-}" == cutover ]]; then
  if [[ ! -x frontend/node_modules/.bin/vite ]]; then
    npm --prefix frontend ci
  fi
  npm --prefix frontend run build -- --outDir ../e2e/.tmp/cutover-frontend --emptyOutDir
  exec "$venv/bin/python" -m e2e.support.cutover_database serve
fi

unset DATABASE_URL DATABASE_MIGRATION_URL
export DATABASE_SQLITE_PATH="$(mktemp -d "$PWD/e2e/.tmp/foundation.XXXXXXXX")/portal.db"
"$venv/bin/python" -m alembic -c backend/alembic.ini upgrade head
"$venv/bin/python" -m e2e.support.seed_foundation
printf '%s\n' "$DATABASE_SQLITE_PATH" > e2e/.tmp/database-path
exec "$venv/bin/python" -m uvicorn backend.api.main:app --host 127.0.0.1 --port "$E2E_BACKEND_PORT" --no-access-log
