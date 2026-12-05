"""Business connection upsert service.

``business_connections`` stores connection facts and rights only; trial and
subscription state live in ``subscriptions`` and are handled in a later stage.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from aiogram.types import BusinessConnection

from syloria.database.models import BusinessConnection as BusinessConnectionRow
from syloria.database.session import Database
from syloria.repositories import (
    BusinessConnectionRepository,
    ProcessingEventRepository,
    UserRepository,
)


class UnknownBusinessConnectionError(Exception):
    """Raised when an update references a connection we never registered."""


async def upsert_business_connection(
    database: Database,
    *,
    business_connection: BusinessConnection,
    event_id: uuid.UUID,
) -> BusinessConnectionRow:
    """Create or refresh the connection row and mark the event processed."""

    now = datetime.now(UTC)
    async with database.transaction() as session:
        users = UserRepository(session)
        user = await users.get_or_create(telegram_user_id=business_connection.user.id, now=now)

        connections = BusinessConnectionRepository(session)
        row = await connections.find_by_telegram_id(business_connection.id)
        if row is None:
            row = BusinessConnectionRow(
                id=uuid.uuid4(),
                user_id=user.id,
                telegram_connection_id=business_connection.id,
                is_enabled=business_connection.is_enabled,
                rights=(
                    business_connection.rights.model_dump(mode="json", exclude_none=True)
                    if business_connection.rights is not None
                    else {}
                ),
                connected_at=business_connection.date,
                updated_at=now,
            )
            session.add(row)
        else:
            row.is_enabled = business_connection.is_enabled
            row.rights = (
                business_connection.rights.model_dump(mode="json", exclude_none=True)
                if business_connection.rights is not None
                else {}
            )
            row.updated_at = now
        await session.flush()

        await ProcessingEventRepository(session).complete(
            event_id,
            user_id=user.id,
            business_connection_id=row.id,
            now=now,
        )
        return row


async def resolve_connection(
    database: Database, telegram_connection_id: str
) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Return ``(user_id, connection_id)`` for a Telegram connection id."""

    async with database.session() as session:
        row = await BusinessConnectionRepository(session).find_by_telegram_id(
            telegram_connection_id
        )
        if row is None:
            return None
        return row.user_id, row.id


__all__ = [
    "UnknownBusinessConnectionError",
    "resolve_connection",
    "upsert_business_connection",
]
