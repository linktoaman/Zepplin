"""Configure the API and serve the same-origin React build."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pydantic_settings import BaseSettings
from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.convertors import Convertor, register_url_convertor
from starlette.exceptions import HTTPException

from backend.api import accounts, admin_requests, auth, requests
from backend.api.leave_contracts import handle_leave_error
from backend.db.connection import DatabaseSettings, create_database_engine
from backend.services.accounts import AccountError
from backend.services.leave import LeaveError
from backend.services.sessions import AuthSettings

DEFAULT_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend/dist"
ALEMBIC_CONFIG = Path(__file__).resolve().parents[1] / "alembic.ini"


class ApiSettings(BaseSettings):
    """Control local API documentation visibility."""

    api_docs_enabled: bool = False


class HealthResponse(BaseModel):
    """Represent a live API process."""

    status: Literal["ok"] = "ok"


def _is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


class SpaPath(Convertor[str]):
    """Match client routes without consuming API or asset URLs."""

    regex = r"(?!api(?:/|$)|assets(?:/|$)).*"

    def convert(self, value: str) -> str:
        """Pass the matched path through unchanged."""
        return value

    def to_string(self, value: str) -> str:
        """Return a client route for reverse URL lookups."""
        return value


register_url_convertor("zepplin_spa", SpaPath())


def _upgrade_local(connection: Connection) -> None:
    config = Config(str(ALEMBIC_CONFIG))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


def create_app(
    frontend_dist: Path = DEFAULT_FRONTEND_DIST,
    *, database_settings: DatabaseSettings | None = None,
    authentication_settings: AuthSettings | None = None,
) -> FastAPI:
    """Register the API before assets and the SPA fallback."""
    docs_enabled = ApiSettings().api_docs_enabled

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = create_database_engine(database_settings)
        try:
            if engine.dialect.name == "sqlite":
                async with engine.connect() as connection:
                    await connection.execution_options(sqlite_migration=True)
                    async with connection.begin():
                        await connection.run_sync(_upgrade_local)
            app.state.session_factory = async_sessionmaker(engine)
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="Zepplin API",
        lifespan=lifespan,
        docs_url="/api/docs" if docs_enabled else None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
        swagger_ui_oauth2_redirect_url=None,
        redoc_url=None,
    )
    app.state.auth_settings = authentication_settings or AuthSettings()
    app.include_router(auth.router)
    app.include_router(accounts.router)
    app.include_router(requests.router)
    app.include_router(admin_requests.router)
    app.add_exception_handler(LeaveError, handle_leave_error)

    @app.middleware("http")
    async def private_response_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path.rstrip("/")
        if path.startswith("/api/v1/") or path == "/password-setup":
            response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(AccountError)
    async def handle_account_error(
        _request: Request, error: AccountError,
    ) -> JSONResponse:
        return JSONResponse(
            {"code": error.code, "message": str(error)},
            status_code=error.status,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, error: RequestValidationError,
    ) -> JSONResponse:
        fields = {}
        for issue in error.errors():
            location = issue["loc"]
            if issue["type"] != "extra_forbidden" and len(location) == 2:
                if isinstance(location[1], str):
                    fields[location[1]] = "Invalid or missing value."
        content = {"code": "validation_error", "message": "Invalid input."}
        if fields:
            content["fields"] = fields
        return JSONResponse(content, status_code=422)

    @app.exception_handler(SQLAlchemyError)
    async def handle_database_error(
        _request: Request, _error: SQLAlchemyError,
    ) -> JSONResponse:
        return JSONResponse(
            {"code": "service_unavailable", "message": "Service unavailable."},
            status_code=503,
        )

    @app.get(
        "/api/health",
        response_model=HealthResponse,
        summary="Check API liveness",
        tags=["health"],
    )
    async def health() -> HealthResponse:
        return HealthResponse()

    assets = frontend_dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.api_route(
        "/{path:zepplin_spa}",
        methods=["GET", "HEAD"],
        include_in_schema=False,
    )
    def serve_spa() -> FileResponse:
        index = frontend_dist / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    @app.exception_handler(HTTPException)
    async def handle_http_error(
        request: Request, error: HTTPException,
    ) -> JSONResponse:
        if _is_api_path(request.url.path):
            code, message = {
                404: ("not_found", "API route not found."),
                405: ("method_not_allowed", "Method not allowed."),
            }.get(error.status_code, ("http_error", "Request failed."))
            content = {"code": code, "message": message}
        else:
            content = {"detail": error.detail}
        return JSONResponse(
            content, status_code=error.status_code, headers=error.headers,
        )

    return app


app = create_app()
