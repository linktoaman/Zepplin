"""Configure the API and serve the same-origin React build."""

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pydantic_settings import BaseSettings
from starlette.convertors import Convertor, register_url_convertor
from starlette.exceptions import HTTPException

DEFAULT_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend/dist"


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


def create_app(frontend_dist: Path = DEFAULT_FRONTEND_DIST) -> FastAPI:
    """Register the API before assets and the SPA fallback."""
    docs_enabled = ApiSettings().api_docs_enabled
    app = FastAPI(
        title="Zepplin API",
        docs_url="/api/docs" if docs_enabled else None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
        swagger_ui_oauth2_redirect_url=None,
        redoc_url=None,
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
