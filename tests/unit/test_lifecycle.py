"""Lifespan tests for webhook and polling startup behaviour."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from syloria.app import create_app
from syloria.config import Settings
from syloria.core import lifecycle

WEBHOOK_URL = "https://bot.example.com/telegram/webhook"


class _FakeSession:
    def __init__(self) -> None:
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class _FakeBot:
    """Minimal Bot stand-in: records set_webhook calls, can fail on demand."""

    def __init__(self, error: Exception | None = None) -> None:
        self.session = _FakeSession()
        self.error = error
        self.set_webhook_calls: list[dict[str, object]] = []

    async def set_webhook(self, **kwargs: object) -> None:
        self.set_webhook_calls.append(kwargs)
        if self.error is not None:
            raise self.error


class _FakeDispatcher:
    """Records start_polling arguments and runs until cancelled."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.cancelled = False
        self.workflow_data: dict[str, object] = {}

    def __setitem__(self, key: str, value: object) -> None:
        self.workflow_data[key] = value

    def __getitem__(self, key: str) -> object:
        return self.workflow_data[key]

    async def start_polling(self, _bot: object, **kwargs: object) -> None:
        self.calls.append(kwargs)
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise


def _webhook_settings(tmp_path: Path, webhook_url: str | None = WEBHOOK_URL) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        bot_token="123456:TEST_TOKEN",
        bot_mode="webhook",
        telegram_webhook_secret="test-secret",
        telegram_webhook_url=webhook_url,
        database_url="postgresql+asyncpg://user:pass@localhost:59999/syloria_test",
        storage_path=tmp_path / "storage",
    )


async def test_webhook_registration_uses_url_secret_and_allowed_updates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bot = _FakeBot()
    monkeypatch.setattr(lifecycle, "create_bot", lambda _settings: bot)

    application = create_app(_webhook_settings(tmp_path))
    async with application.router.lifespan_context(application):
        pass

    assert len(bot.set_webhook_calls) == 1
    call = bot.set_webhook_calls[0]
    assert call["url"] == WEBHOOK_URL
    assert call["secret_token"] == "test-secret"
    assert call["allowed_updates"] == [
        "business_connection",
        "business_message",
        "edited_business_message",
        "deleted_business_messages",
    ]
    assert bot.session.closed is True


async def test_failed_webhook_registration_stops_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bot = _FakeBot(error=RuntimeError("telegram unavailable"))
    monkeypatch.setattr(lifecycle, "create_bot", lambda _settings: bot)

    application = create_app(_webhook_settings(tmp_path))
    with pytest.raises(RuntimeError, match="telegram unavailable"):
        async with application.router.lifespan_context(application):
            pytest.fail("lifespan must not yield when webhook registration fails")

    assert len(bot.set_webhook_calls) == 1
    # The finally block must still release acquired resources.
    assert bot.session.closed is True


async def test_webhook_mode_without_url_does_not_register(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bot = _FakeBot()
    monkeypatch.setattr(lifecycle, "create_bot", lambda _settings: bot)

    application = create_app(_webhook_settings(tmp_path, webhook_url=None))
    async with application.router.lifespan_context(application):
        pass

    assert bot.set_webhook_calls == []
    assert bot.session.closed is True


async def test_disabled_mode_never_touches_telegram(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bot = _FakeBot()
    create_bot_calls: list[object] = []

    def _factory(_settings: Settings) -> _FakeBot:
        create_bot_calls.append(object())
        return bot

    monkeypatch.setattr(lifecycle, "create_bot", _factory)

    settings = Settings(
        _env_file=None,
        app_env="test",
        bot_token="123456:TEST_TOKEN",
        bot_mode="disabled",
        database_url="postgresql+asyncpg://user:pass@localhost:59999/syloria_test",
        storage_path=tmp_path / "storage",
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        pass

    # create_bot is only called for polling/webhook modes.
    assert create_bot_calls == []
    assert bot.set_webhook_calls == []


async def test_polling_mode_starts_and_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bot = _FakeBot()
    dispatcher = _FakeDispatcher()
    monkeypatch.setattr(lifecycle, "create_bot", lambda _settings: bot)
    monkeypatch.setattr(lifecycle, "create_dispatcher", lambda: dispatcher)

    settings = Settings(
        _env_file=None,
        app_env="development",
        bot_token="123456:TEST_TOKEN",
        bot_mode="polling",
        database_url="postgresql+asyncpg://user:pass@localhost:59999/syloria_test",
        storage_path=tmp_path / "storage",
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        await asyncio.sleep(0)

    assert len(dispatcher.calls) == 1
    assert dispatcher.calls[0]["allowed_updates"] == [
        "business_connection",
        "business_message",
        "edited_business_message",
        "deleted_business_messages",
    ]
    assert dispatcher.calls[0]["handle_signals"] is False
    assert dispatcher.cancelled is True
    assert bot.set_webhook_calls == []
    assert bot.session.closed is True
