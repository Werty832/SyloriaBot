"""Centralised logging configuration with secret redaction."""

from __future__ import annotations

import logging
import re
import sys
import time
from collections.abc import Iterable
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_BOT_TOKEN_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]+")
_DATABASE_URL_RE = re.compile(r"(postgresql(?:\+asyncpg)?://[^:/\s]+:)[^@\s]+(@)")
_KEY_VALUE_RE = re.compile(r"(?i)\b(password|secret|token|api[_-]?key)=([^\s&,;]+)")


def redact_text(text: str, secrets: Iterable[str] = ()) -> str:
    """Remove known secret values and common secret patterns from *text*."""

    result = text
    for secret in secrets:
        if secret:
            result = result.replace(secret, "[REDACTED]")
    result = _BOT_TOKEN_RE.sub("bot[REDACTED]", result)
    result = _DATABASE_URL_RE.sub(r"\1[REDACTED]\2", result)
    result = _KEY_VALUE_RE.sub(r"\1=[REDACTED]", result)
    return result


class RequestIdFilter(logging.Filter):
    """Attach the current request id to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class RedactionFilter(logging.Filter):
    """Redact secrets from log messages and formatting arguments."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = tuple(secret for secret in secrets if secret)

    def _redact_arg(self, value: object) -> object:
        # Non-string args must keep their type: ``msg % args`` relies on it
        # (e.g. httpx logs the status code with ``%d``). Only substitute a
        # redacted string when the rendered value actually contained a secret.
        if isinstance(value, str):
            return redact_text(value, self._secrets)
        rendered = str(value)
        redacted = redact_text(rendered, self._secrets)
        return redacted if redacted != rendered else value

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_text(str(record.msg), self._secrets)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {key: self._redact_arg(value) for key, value in record.args.items()}
            else:
                record.args = tuple(self._redact_arg(value) for value in record.args)
        return True


class UTCFormatter(logging.Formatter):
    """Formatter that always prints UTC timestamps."""

    converter = time.gmtime

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        created = self.converter(record.created)
        if datefmt is not None:
            return time.strftime(datefmt, created)
        milliseconds = int(record.msecs)
        return f"{time.strftime('%Y-%m-%dT%H:%M:%S', created)}.{milliseconds:03d}Z"


def setup_logging(
    *,
    level: str = "INFO",
    secrets: Iterable[str] = (),
    stream: object | None = None,
) -> None:
    """Configure root logging once, with UTC timestamps and secret redaction."""

    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(
        UTCFormatter("%(asctime)s %(levelname)s %(name)s request_id=%(request_id)s %(message)s")
    )
    handler.addFilter(RequestIdFilter())
    handler.addFilter(RedactionFilter(secrets))

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    root.addHandler(handler)

    # Keep uvicorn/aiogram messages in the same format and redact them too.
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access", "aiogram"):
        logger = logging.getLogger(logger_name)
        logger.handlers.clear()
        logger.propagate = True
