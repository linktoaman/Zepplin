FROM node:22-bookworm-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_SQLITE_PATH=/var/lib/zepplin/zepplin.sqlite3
WORKDIR /app
COPY backend/requirements-runtime.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements-runtime.txt \
    && install -d -o 10001 -g 10001 /var/lib/zepplin
COPY backend/alembic.ini ./backend/
COPY backend/api/ ./backend/api/
COPY backend/db/ ./backend/db/
COPY backend/services/ ./backend/services/
COPY backend/src/ ./backend/src/
COPY --from=frontend-build /app/frontend/dist/ ./frontend/dist/
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "backend.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
