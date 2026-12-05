"""Telegram Business update handlers.

Each handler delegates to a domain service. Dependencies arrive through
aiogram workflow data: ``bot`` (provided by aiogram), ``database`` and
``storage`` (set on the dispatcher in the lifespan), and
``processing_event_id`` (injected by the inbox middleware).
"""

from __future__ import annotations

import uuid

from aiogram import Bot, Router
from aiogram.types import (
    BusinessConnection,
    BusinessMessagesDeleted,
    Message,
)

from syloria.database.session import Database
from syloria.services.archive import ArchiveService
from syloria.services.connections import upsert_business_connection
from syloria.services.deletions import record_business_deletions
from syloria.storage import Storage


def create_business_router() -> Router:
    """Create a router with all Business Update handlers attached."""

    router = Router(name="business")

    @router.business_connection()
    async def on_business_connection(
        event: BusinessConnection,
        database: Database,
        processing_event_id: uuid.UUID,
    ) -> None:
        await upsert_business_connection(
            database, business_connection=event, event_id=processing_event_id
        )

    @router.business_message()
    async def on_new_business_message(
        event: Message,
        bot: Bot,
        database: Database,
        storage: Storage,
        processing_event_id: uuid.UUID,
    ) -> None:
        """Handle new business messages.

        Note: Quota accounting (20 new business_message per UTC day) will be
        implemented on Stage 4. Currently the message is archived without
        quota deduction.
        """
        service = ArchiveService(database, storage)
        await service.archive_message(bot=bot, message=event, event_id=processing_event_id)

    @router.edited_business_message()
    async def on_edited_business_message(
        event: Message,
        bot: Bot,
        database: Database,
        storage: Storage,
        processing_event_id: uuid.UUID,
    ) -> None:
        """Handle edited business messages.

        Note: Quota accounting will be implemented on Stage 4.
        Edited messages are archived for history but do NOT consume quota.
        """
        # Edit date is set by Telegram; we still archive the message for
        # version history, but we do NOT consume additional quota since the
        # original message was already counted.
        service = ArchiveService(database, storage)
        await service.archive_message(bot=bot, message=event, event_id=processing_event_id)

    @router.deleted_business_messages()
    async def on_deleted_business_messages(
        event: BusinessMessagesDeleted,
        database: Database,
        processing_event_id: uuid.UUID,
    ) -> None:
        await record_business_deletions(database, update=event, event_id=processing_event_id)

    return router


__all__ = ["create_business_router"]
