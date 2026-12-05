"""Deletion event service.

``deleted_business_messages`` carries chat and message identifiers only —
never the removed content. For every id we store a minimal marker; when the
message exists in the archive we link it and flag ``is_deleted``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from aiogram.types import BusinessMessagesDeleted

from syloria.database.session import Database
from syloria.repositories import (
    ChatRepository,
    DeletedMessageRepository,
    MessageRepository,
    ProcessingEventRepository,
)
from syloria.services.connections import UnknownBusinessConnectionError, resolve_connection


async def record_business_deletions(
    database: Database,
    *,
    update: BusinessMessagesDeleted,
    event_id: uuid.UUID,
) -> None:
    """Store deletion markers for every id in the update, idempotently."""

    resolved = await resolve_connection(database, update.business_connection_id)
    if resolved is None:
        raise UnknownBusinessConnectionError(
            f"Unknown business connection: {update.business_connection_id}"
        )
    user_id, connection_id = resolved

    now = datetime.now(UTC)
    async with database.transaction() as session:
        chat = await ChatRepository(session, user_id).find_by_telegram_chat(
            business_connection_id=connection_id,
            telegram_chat_id=update.chat.id,
        )
        message_repo = MessageRepository(session, user_id)
        deletion_repo = DeletedMessageRepository(session, user_id)

        # complete() attaches tenant ids to the inbox event before markers
        # reference it through the composite (user_id, event_id) FK.
        await ProcessingEventRepository(session).complete(
            event_id,
            user_id=user_id,
            business_connection_id=connection_id,
            now=now,
        )

        for telegram_message_id in update.message_ids:
            matched_id: uuid.UUID | None = None
            if chat is not None:
                archived = await message_repo.find_by_telegram_id(
                    chat_id=chat.id, telegram_message_id=telegram_message_id
                )
                if archived is not None:
                    matched_id = archived.id
                    await message_repo.mark_deleted(archived.id)

            await deletion_repo.record(
                business_connection_id=connection_id,
                chat_id=chat.id if chat is not None else None,
                telegram_chat_id=update.chat.id,
                telegram_message_id=telegram_message_id,
                event_id=event_id,
                deleted_at=now,
                saved_at=now,
                matched_message_id=matched_id,
            )


__all__ = ["record_business_deletions"]
