"""Idempotent inbox for Telegram Updates.

Every Update is recorded in ``processing_events`` before handlers run.
``telegram_update_id`` is unique, so redelivery of the same Update never
creates a second row. Updates that are already ``processed`` are skipped;
``received`` (crashed mid-processing) and ``failed`` rows are retried because
all downstream writes are idempotent.
"""

from __future__ import annotations

import uuid
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import Update

from syloria.database.session import Database
from syloria.repositories import ProcessingEventRepository

_BUSINESS_EVENT_TYPES: tuple[tuple[str, str], ...] = (
    ("business_connection", "business_connection"),
    ("business_message", "business_message"),
    ("edited_business_message", "edited_business_message"),
    ("deleted_business_messages", "deleted_business_messages"),
)


def update_event_type(update: Update) -> str:
    """Return the stable event type stored in ``processing_events``."""

    for field, event_type in _BUSINESS_EVENT_TYPES:
        if getattr(update, field, None) is not None:
            return event_type
    return "unsupported"


class InboxMiddleware(BaseMiddleware):
    """Deduplicate Updates and track their processing status.

    Expects ``data["database"]`` (a :class:`Database`) provided through
    dispatcher workflow data. On success the domain service marks the event
    ``processed`` inside its own transaction; this middleware only provides a
    fallback for updates no handler claimed.
    """

    async def __call__(
        self,
        handler: Any,
        event: Update,
        data: dict[str, Any],
    ) -> Any:
        database: Database = data["database"]
        repository = ProcessingEventRepository

        async with database.session() as session:
            entry = await repository(session).begin(
                telegram_update_id=event.update_id,
                event_type=update_event_type(event),
            )
            await session.commit()

        if not entry.should_process:
            return None

        data["processing_event_id"] = entry.event_id
        try:
            result = await handler(event, data)
        except Exception as exc:
            # Only the exception type is stored: messages may contain data.
            async with database.session() as session:
                await repository(session).fail(entry.event_id, type(exc).__name__)
                await session.commit()
            raise

        async with database.session() as session:
            await repository(session).ensure_processed(entry.event_id)
            await session.commit()
        return result


def event_uuid(data: dict[str, Any]) -> uuid.UUID:
    """Extract the inbox event id injected by :class:`InboxMiddleware`."""

    value = data.get("processing_event_id")
    if not isinstance(value, uuid.UUID):
        raise RuntimeError("processing_event_id is missing from update context")
    return value


__all__ = ["InboxMiddleware", "event_uuid", "update_event_type"]
