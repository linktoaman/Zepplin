"""Verify HTTP behavior independently of build tooling."""

import asyncio
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from starlette import status

from backend.src.main import create_app


def test_health_without_frontend_build(tmp_path: Path) -> None:
    """Run 57b5462fc2b749359cd3a0d23eab3fbf / TASK-001 / AC-001.

    Verify the dev backend's health endpoint without any React assets.
    """
    async def check_health() -> None:
        transport = ASGITransport(app=create_app(tmp_path))
        async with AsyncClient(
            transport=transport, base_url="http://preview.invalid",
        ) as client:
            response = await client.get("/api/health")
        if response.status_code != status.HTTP_200_OK:
            pytest.fail("Health did not return 200")
        if response.json() != {"status": "ok"}:
            pytest.fail("Health did not return the expected status payload")

    asyncio.run(check_health())


def test_production_serving_boundaries(tmp_path: Path) -> None:
    """Run 57b5462fc2b749359cd3a0d23eab3fbf / TASK-001 / AC-002.

    Verify that the API origin serves the build but never as an API 404.
    """
    index = '<div id="root"></div><script src="/assets/app.js"></script>'
    javascript = 'document.title = "Zepplin";'
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app.js").write_text(javascript, encoding="utf-8")
    (tmp_path / "index.html").write_text(index, encoding="utf-8")

    async def check_routes() -> None:
        transport = ASGITransport(app=create_app(tmp_path))
        async with AsyncClient(
            transport=transport, base_url="http://preview.invalid",
        ) as client:
            for path in ("/", "/admin/requests"):
                page = await client.get(path)
                if page.status_code != status.HTTP_200_OK:
                    pytest.fail(f"{path} did not return 200")
                content_type = page.headers.get("content-type", "")
                if not content_type.startswith("text/html"):
                    pytest.fail(f"{path} did not return HTML")
                if page.text != index:
                    pytest.fail(f"{path} did not return the React shell")

            script = await client.get("/assets/app.js")
            if script.status_code != status.HTTP_200_OK:
                pytest.fail("The built JavaScript asset did not return 200")
            if script.text != javascript:
                pytest.fail("The asset did not match the built script")

            health = await client.get("/api/health")
            if health.status_code != status.HTTP_200_OK:
                pytest.fail("Health did not return 200 with the build present")
            if health.json() != {"status": "ok"}:
                pytest.fail("Health returned an unexpected payload")

            for method in ("GET", "POST"):
                for path in ("/api", "/api/v1/unknown"):
                    missing = await client.request(method, path)
                    if missing.status_code != status.HTTP_404_NOT_FOUND:
                        pytest.fail(f"{method} {path} did not return 404")
                    if missing.json().get("code") != "not_found":
                        pytest.fail(f"{method} {path} lacked not_found code")

            missing_asset = await client.get("/assets/missing.js")
            if missing_asset.status_code != status.HTTP_404_NOT_FOUND:
                pytest.fail("A missing built asset did not return 404")

    asyncio.run(check_routes())
