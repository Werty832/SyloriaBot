from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

import syloria
from syloria.config import Settings


def test_valid_settings_load() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        bot_token="123456:TEST_TOKEN",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
        storage_path=Path("var/storage"),
    )

    assert settings.app_name == "Syloria"
    assert settings.bot_mode == "disabled"
    assert settings.storage_path.is_absolute()
    assert settings.bot_token_value == "123456:TEST_TOKEN"


def test_missing_bot_token_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT_TOKEN", raising=False)

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
            storage_path=Path("var/storage"),
        )


def test_invalid_database_url_fails() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            bot_token="123456:TEST_TOKEN",
            database_url="postgresql://user:pass@localhost:5432/db",
            storage_path=Path("var/storage"),
        )


def test_webhook_mode_requires_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            bot_token="123456:TEST_TOKEN",
            bot_mode="webhook",
            telegram_webhook_secret=None,
            database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
            storage_path=Path("var/storage"),
        )


def test_storage_path_inside_source_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            bot_token="123456:TEST_TOKEN",
            database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
            storage_path=Path(syloria.__file__).parent,
        )


def test_invalid_webhook_secret_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            bot_token="123456:TEST_TOKEN",
            bot_mode="webhook",
            telegram_webhook_secret="bad secret!",
            database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
            storage_path=Path("var/storage"),
        )


def test_webhook_url_is_optional() -> None:
    settings = Settings(
        _env_file=None,
        bot_token="123456:TEST_TOKEN",
        bot_mode="webhook",
        telegram_webhook_secret="test-secret",
        telegram_webhook_url=None,
        database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
        storage_path=Path("var/storage"),
    )
    assert settings.telegram_webhook_url is None


def test_webhook_url_accepts_https() -> None:
    settings = Settings(
        _env_file=None,
        bot_token="123456:TEST_TOKEN",
        bot_mode="webhook",
        telegram_webhook_secret="test-secret",
        telegram_webhook_url="https://bot.example.com/telegram/webhook",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
        storage_path=Path("var/storage"),
    )
    assert settings.telegram_webhook_url == "https://bot.example.com/telegram/webhook"


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://bot.example.com/telegram/webhook",
        "bot.example.com/telegram/webhook",
        "ftp://bot.example.com/telegram/webhook",
    ],
)
def test_webhook_url_rejects_non_https(bad_url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            bot_token="123456:TEST_TOKEN",
            bot_mode="webhook",
            telegram_webhook_secret="test-secret",
            telegram_webhook_url=bad_url,
            database_url="postgresql+asyncpg://user:pass@localhost:5432/db",
            storage_path=Path("var/storage"),
        )
