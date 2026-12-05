from __future__ import annotations

import logging

from syloria.core.logging import RedactionFilter, redact_text


def test_redacts_known_secret_values() -> None:
    result = redact_text(
        "token is SUPERSECRET and again SUPERSECRET",
        secrets=["SUPERSECRET"],
    )
    assert "SUPERSECRET" not in result
    assert result.count("[REDACTED]") == 2


def test_redacts_bot_tokens_and_database_passwords() -> None:
    result = redact_text(
        "bot123456:ABCDEF postgresql+asyncpg://user:hunter2@localhost/db password=hunter2"
    )
    assert "ABCDEF" not in result
    assert "hunter2" not in result


def test_plain_text_is_unchanged() -> None:
    assert redact_text("hello world") == "hello world"


def test_redaction_filter_preserves_non_string_arg_types() -> None:
    record = logging.LogRecord(
        name="httpx",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="HTTP Request: %s %s %d",
        args=("GET", "http://test", 200),
        exc_info=None,
    )
    assert RedactionFilter().filter(record) is True
    assert record.args == ("GET", "http://test", 200)
    assert record.getMessage() == "HTTP Request: GET http://test 200"


def test_redaction_filter_redacts_secret_string_args() -> None:
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="token=%s",
        args=("SUPERSECRET",),
        exc_info=None,
    )
    assert RedactionFilter(secrets=["SUPERSECRET"]).filter(record) is True
    assert record.args == ("[REDACTED]",)
