"""Shared pytest fixtures.

Integration tests use a dedicated PostgreSQL database. It is dropped and
recreated at the start of the session, then migrated with Alembic. Real project
data is never touched.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import asyncpg
import httpx
import pytest

from syloria.app import create_app
from syloria.config import Settings
from syloria.database.session import Database

PROJECT_ROOT = Path(__file__).resolve().parents[1]

TEST_DB_NAME = os.getenv("TEST_DB_NAME", "syloria_test")
TEST_PGHOST = os.getenv("TEST_PGHOST", "localhost")
TEST_PGPORT = int(os.getenv("TEST_PGPORT", "5432"))
TEST_PGUSER = os.getenv("TEST_PGUSER", "postgres")
TEST_PGPASSWORD = os.getenv("TEST_PGPASSWORD", "postgres")
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    f"postgresql+asyncpg://{TEST_PGUSER}:{TEST_PGPASSWORD}"
    f"@{TEST_PGHOST}:{TEST_PGPORT}/{TEST_DB_NAME}",
)


async def _reset_database() -> None:
    connection = await asyncpg.connect(
        host=TEST_PGHOST,
        port=TEST_PGPORT,
        user=TEST_PGUSER,
        password=TEST_PGPASSWORD,
        database="postgres",
    )
    try:
        await connection.execute(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}" WITH (FORCE)')
        await connection.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await connection.close()


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> str:
    asyncio.run(_reset_database())
    environment = os.environ.copy()
    environment["DATABASE_URL"] = TEST_DATABASE_URL
    environment["PYTHONPATH"] = str(PROJECT_ROOT / "src")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=PROJECT_ROOT,
        env=environment,
        check=True,
    )
    return TEST_DATABASE_URL


@pytest.fixture
def settings(tmp_path: Path, migrated_database: str) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        app_name="Syloria Test",
        app_host="127.0.0.1",
        app_port=8000,
        log_level="DEBUG",
        bot_token="123456:TEST_TOKEN",
        bot_mode="disabled",
        telegram_webhook_secret="test-secret",
        database_url=migrated_database,
        storage_path=tmp_path / "storage",
        timezone="UTC",
    )


@pytest.fixture
async def app(settings: Settings):
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


@pytest.fixture
async def database(migrated_database: str):
    db = Database(migrated_database)
    try:
        yield db
    finally:
        await db.dispose()
