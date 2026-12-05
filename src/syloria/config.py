"""Typed application settings loaded from environment variables."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["development", "test", "production"]
BotMode = Literal["disabled", "polling", "webhook"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

_WEBHOOK_SECRET_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,256}$")
_PACKAGE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    """Application settings.

    Values are read from environment variables and, when present, from a local
    ``.env`` file. All timestamps and retention calculations inside the
    application are performed in UTC; ``TIMEZONE`` only documents the expected
    deployment timezone.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: AppEnv = "development"
    app_name: str = "Syloria"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = "INFO"

    bot_token: SecretStr
    bot_mode: BotMode = "disabled"
    telegram_webhook_secret: SecretStr | None = None
    telegram_webhook_url: str | None = None

    database_url: str
    storage_path: Path = Path("var/storage")
    timezone: str = "UTC"

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError(
                "DATABASE_URL must start with 'postgresql+asyncpg://'. "
                "Use the asyncpg driver for SQLAlchemy."
            )
        return value

    @field_validator("bot_token")
    @classmethod
    def _validate_bot_token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value().strip()
        if not token or ":" not in token:
            raise ValueError("BOT_TOKEN must look like '<digits>:<secret>'.")
        return value

    @field_validator("telegram_webhook_secret")
    @classmethod
    def _validate_webhook_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        secret = value.get_secret_value()
        if not _WEBHOOK_SECRET_PATTERN.fullmatch(secret):
            raise ValueError(
                "TELEGRAM_WEBHOOK_SECRET may contain only A-Z, a-z, 0-9, '_' and '-' "
                "and must be 1-256 characters long."
            )
        return value

    @field_validator("telegram_webhook_url")
    @classmethod
    def _validate_webhook_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("TELEGRAM_WEBHOOK_URL must be a valid https:// URL.")
        return value

    @field_validator("storage_path")
    @classmethod
    def _validate_storage_path(cls, value: Path) -> Path:
        path = value.expanduser()
        path = (Path.cwd() / path).resolve() if not path.is_absolute() else path.resolve()
        if path == _PACKAGE_DIR or _PACKAGE_DIR in path.parents:
            raise ValueError("STORAGE_PATH must not be located inside the application source.")
        return path

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown TIMEZONE: {value!r}.") from exc
        return value

    @model_validator(mode="after")
    def _validate_mode_requirements(self) -> Settings:
        if self.bot_mode == "webhook" and self.telegram_webhook_secret is None:
            raise ValueError("TELEGRAM_WEBHOOK_SECRET is required when BOT_MODE=webhook.")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_test(self) -> bool:
        return self.app_env == "test"

    @property
    def bot_token_value(self) -> str:
        return self.bot_token.get_secret_value()

    @property
    def webhook_secret_value(self) -> str | None:
        if self.telegram_webhook_secret is None:
            return None
        return self.telegram_webhook_secret.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    """Return cached settings built from the current environment."""

    return Settings()
