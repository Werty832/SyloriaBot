"""Repository for deletion markers (deleted_messages).

Markers are minimal technical records: Telegram's deleted-business-messages
update carries identifiers only, never the removed content.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.dialects.postgresql import insert as pg_insert

from syloria.database.models import DeletedMessage
from syloria.repositories.base import TenantRepository


class DeletedMessageRepository(TenantRepository):
    """Tenant-scoped storage of deletion markers."""

    async def record(
        self,
        *,
        business_connection_id: uuid.UUID,
        chat_id: uuid.UUID | None,
        telegram_chat_id: int,
        telegram_message_id: int,
        event_id: uuid.UUID,
        deleted_at: datetime,
        saved_at: datetime,
        matched_message_id: uuid.UUID | None,
    ) -> None:
        """Insert a deletion marker idempotently.

        ``ON CONFLICT DO NOTHING`` on (user_id, event_id,
        telegram_message_id) makes redelivery of the same update safe.
        """

        await self.session.execute(
            pg_insert(DeletedMessage)
            .values(
                id=uuid.uuid4(),
                user_id=self.user_id,
                business_connection_id=business_connection_id,
                chat_id=chat_id,
                telegram_chat_id=telegram_chat_id,
                telegram_message_id=telegram_message_id,
                event_id=event_id,
                deleted_at=deleted_at,
                saved_at=saved_at,
                matched_message_id=matched_message_id,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "event_id", "telegram_message_id"])
        )


__all__ = ["DeletedMessageRepository"]
