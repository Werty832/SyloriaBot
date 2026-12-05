"""Security helpers."""

from __future__ import annotations

import hmac


def verify_webhook_secret(expected: str | None, provided: str | None) -> bool:
    """Compare the Telegram webhook secret in constant time."""

    if not expected or not provided:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))


__all__ = ["verify_webhook_secret"]
