"""Repository for the processing_events inbox table.

This repository is intentionally not tenant-scoped: an Update arrives before
the owning user is known. Tenant fields are attached later, inside the same
transaction that writes the archived data.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from syloria.database.models import ProcessingEvent
from syloria.repositories.base import BaseRepository

EVENT_RECEIVED = "received"
EVENT_PROCESSED = "processed"
EVENT_FAILED = "failed"

RETRYABLE_STATUSES = frozenset({EVENT_RECEIVED, EVENT_FAILED})


@dataclass(frozen=True, slots=True)
class InboxEntry:
    """Result of the idempotent inbox insert."""

    event_id: uuid.UUID
    is_new: bool
    should_process: bool


class ProcessingEventRepository(BaseRepository):
    """Idempotent inbox operations on ``processing_events``."""

    async def begin(
        self,
        *,
        telegram_update_id: int,
        event_type: str,
        now: datetime | None = None,
    ) -> InboxEntry:
        """Insert the inbox row or decide whether an existing one may retry.

        ``telegram_update_id`` is unique, so a repeated delivery of the same
        Update never creates a second row. A row that is already ``processed``
        is skipped; ``received`` (crashed mid-processing) and ``failed`` rows
        are retried because every downstream write is idempotent.
        """

        current = now or datetime.now(UTC)
        inserted = await self.session.scalar(
            pg_insert(ProcessingEvent)
            .values(
                telegram_update_id=telegram_update_id,
                event_type=event_type,
                received_at=current,
                status=EVENT_RECEIVED,
                attempts=0,
                saved_at=current,
            )
            .on_conflict_do_nothing(index_elements=["telegram_update_id"])
            .returning(ProcessingEvent.id)
        )
        if inserted is not None:
            return InboxEntry(event_id=inserted, is_new=True, should_process=True)

        existing = (
            await self.session.execute(
                select(ProcessingEvent.id, ProcessingEvent.status, ProcessingEvent.attempts).where(
                    ProcessingEvent.telegram_update_id == telegram_update_id
                )
            )
        ).one()

        if existing.status == EVENT_PROCESSED:
            return InboxEntry(event_id=existing.id, is_new=False, should_process=False)

        await self.session.execute(
            update(ProcessingEvent)
            .where(ProcessingEvent.id == existing.id)
            .values(
                status=EVENT_RECEIVED,
                attempts=existing.attempts + 1,
                last_error=None,
            )
        )
        return InboxEntry(event_id=existing.id, is_new=False, should_process=True)

    async def attach_tenant(
        self,
        event_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        business_connection_id: uuid.UUID | None,
    ) -> None:
        """Fill tenant fields so tenant-scoped FKs to this event resolve."""

        await self.session.execute(
            update(ProcessingEvent)
            .where(ProcessingEvent.id == event_id)
            .values(
                user_id=user_id,
                business_connection_id=business_connection_id,
            )
        )

    async def complete(
        self,
        event_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        business_connection_id: uuid.UUID | None = None,
        now: datetime | None = None,
    ) -> None:
        """Mark the event processed inside the domain transaction.

        Called by services within the same transaction that writes the
        archived rows, so message/version/attachment rows and the processed
        mark commit atomically.
        """

        current = now or datetime.now(UTC)
        await self.session.execute(
            update(ProcessingEvent)
            .where(ProcessingEvent.id == event_id)
            .values(
                status=EVENT_PROCESSED,
                processed_at=current,
                user_id=user_id,
                business_connection_id=business_connection_id,
                last_error=None,
            )
        )

    async def fail(self, event_id: uuid.UUID, error: str, *, now: datetime | None = None) -> None:
        """Mark the event failed. *error* must be a sanitized short string."""

        await self.session.execute(
            update(ProcessingEvent)
            .where(ProcessingEvent.id == event_id)
            .values(status=EVENT_FAILED, last_error=error[:500], processed_at=None)
        )

    async def ensure_processed(self, event_id: uuid.UUID, *, now: datetime | None = None) -> None:
        """Fallback mark for updates no domain handler claimed."""

        current = now or datetime.now(UTC)
        await self.session.execute(
            update(ProcessingEvent)
            .where(ProcessingEvent.id == event_id, ProcessingEvent.status != EVENT_PROCESSED)
            .values(status=EVENT_PROCESSED, processed_at=current, last_error=None)
        )
