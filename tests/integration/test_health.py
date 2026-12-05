from __future__ import annotations

from pathlib import Path

import httpx
from fastapi import FastAPI

from syloria.app import create_app
from syloria.config import Settings


def _collect_paths(routes) -> set[str]:
    paths: set[str] = set()
    for route in routes:
        path = getattr(route, "path", None)
        if path is not None:
            paths.add(path)
        # FastAPI >=0.165 wraps included routers in _IncludedRouter objects
        # that expose the original APIRouter instead of a flat route list.
        nested = getattr(getattr(route, "original_router", None), "routes", None)
        if nested:
            paths |= _collect_paths(nested)
    return paths


def test_create_app(settings: Settings) -> None:
    application = create_app(settings)
    assert isinstance(application, FastAPI)
    paths = _collect_paths(application.routes)
    assert "/health/live" in paths
    assert "/health/ready" in paths
    assert "/telegram/webhook" in paths


async def test_health_live(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_health_ready_with_database(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


async def test_request_id_header(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live", headers={"X-Request-ID": "test-request"})
    assert response.headers["x-request-id"] == "test-request"


async def test_health_ready_returns_503_when_database_is_down(
    tmp_path: Path, migrated_database: str
) -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        bot_token="123456:TEST_TOKEN",
        bot_mode="disabled",
        database_url="postgresql+asyncpg://postgres:postgres@localhost:59999/syloria_test",
        storage_path=tmp_path / "storage",
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


async def test_webhook_is_hidden_when_mode_is_disabled(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post(
        "/telegram/webhook",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "test-secret"},
    )
    assert response.status_code == 404


async def test_webhook_rejects_wrong_secret(tmp_path: Path, migrated_database: str) -> None:
    settings = _webhook_settings(tmp_path, migrated_database)
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/telegram/webhook",
                json={"update_id": 1},
                headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
            )
    assert response.status_code == 403


async def test_webhook_accepts_valid_update(tmp_path: Path, migrated_database: str) -> None:
    settings = _webhook_settings(tmp_path, migrated_database)
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/telegram/webhook",
                json={"update_id": 1},
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-secret"},
            )
    assert response.status_code == 200
    assert response.json() == {"ok": True}


async def test_request_body_limit(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/telegram/webhook",
        content=b"x" * (1_048_576 + 1),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413


def _webhook_settings(tmp_path: Path, database_url: str) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        bot_token="123456:TEST_TOKEN",
        bot_mode="webhook",
        telegram_webhook_secret="test-secret",
        database_url=database_url,
        storage_path=tmp_path / "storage",
    )
