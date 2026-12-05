"""Test data helpers."""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from syloria.database.models import (
    BusinessConnection,
    Chat,
    Message,
    MessageAttachment,
    MessageVersion,
    ProcessingEvent,
    Subscription,
    User,
)
from syloria.database.session import Database


@dataclass(frozen=True)
class TenantSeed:
    user_id: uuid.UUID
    telegram_user_id: int
    connection_id: uuid.UUID
    telegram_connection_id: str
    chat_id: uuid.UUID
    telegram_chat_id: int
    message_id: uuid.UUID
    telegram_message_id: int
    version_id: uuid.UUID
    attachment_id: uuid.UUID
    subscription_id: uuid.UUID
    event_id: uuid.UUID


async def seed_tenant(db: Database) -> TenantSeed:
    """Insert one complete tenant graph for integration tests."""

    now = datetime.now(UTC)
    user_id = uuid.uuid4()
    connection_id = uuid.uuid4()
    chat_id = uuid.uuid4()
    message_id = uuid.uuid4()
    version_id = uuid.uuid4()
    attachment_id = uuid.uuid4()
    subscription_id = uuid.uuid4()
    event_id = uuid.uuid4()
    telegram_user_id = random.randint(1_000_000_000, 9_000_000_000)
    telegram_connection_id = f"connection-{uuid.uuid4().hex}"
    telegram_chat_id = random.randint(1_000_000_000, 9_000_000_000)
    telegram_message_id = random.randint(1, 2_000_000_000)

    async with db.transaction() as session:
        # Flush after every insert: the unit of work does not guarantee
        # table-level FK ordering for pending objects on this SQLAlchemy
        # version, so each row must hit the database before its dependents.
        session.add(User(id=user_id, telegram_user_id=telegram_user_id, created_at=now))
        await session.flush()
        session.add(
            BusinessConnection(
                id=connection_id,
                user_id=user_id,
                telegram_connection_id=telegram_connection_id,
                is_enabled=True,
                rights={},
                connected_at=now,
                updated_at=now,
            )
        )
        await session.flush()
        session.add(
            Chat(
                id=chat_id,
                user_id=user_id,
                business_connection_id=connection_id,
                telegram_chat_id=telegram_chat_id,
                chat_type="private",
                title=None,
                username=None,
                last_seen_at=now,
            )
        )
        await session.flush()
        session.add(
            Message(
                id=message_id,
                user_id=user_id,
                chat_id=chat_id,
                telegram_message_id=telegram_message_id,
                date=now,
                sender={},
                content_type="text",
                text="example",
                caption=None,
                entities=[],
                payload={},
                is_deleted=False,
                updated_at=now,
                saved_at=now,
            )
        )
        await session.flush()
        session.add(
            MessageVersion(
                id=version_id,
                user_id=user_id,
                message_id=message_id,
                version_no=1,
                observed_at=now,
                saved_at=now,
                source_event_id=None,
                snapshot={},
            )
        )
        await session.flush()
        session.add(
            MessageAttachment(
                id=attachment_id,
                user_id=user_id,
                message_version_id=version_id,
                saved_at=now,
                kind="document",
                telegram_file_id="file-id",
                telegram_file_unique_id=f"unique-{uuid.uuid4().hex}",
                object_key=None,
                mime_type=None,
                file_size=None,
                download_status="stored",
                metadata_={},
            )
        )
        await session.flush()
        session.add(
            Subscription(
                id=subscription_id,
                user_id=user_id,
                plan="trial",
                status="active",
                started_at=now,
                ends_at=None,
                provider=None,
                provider_reference=None,
            )
        )
        await session.flush()
        session.add(
            ProcessingEvent(
                id=event_id,
                telegram_update_id=random.randint(1, 9_000_000_000),
                user_id=user_id,
                business_connection_id=connection_id,
                event_type="business_message",
                received_at=now,
                status="processed",
                attempts=0,
                processed_at=now,
                saved_at=now,
                last_error=None,
            )
        )
        await session.flush()

    return TenantSeed(
        user_id=user_id,
        telegram_user_id=telegram_user_id,
        connection_id=connection_id,
        telegram_connection_id=telegram_connection_id,
        chat_id=chat_id,
        telegram_chat_id=telegram_chat_id,
        message_id=message_id,
        telegram_message_id=telegram_message_id,
        version_id=version_id,
        attachment_id=attachment_id,
        subscription_id=subscription_id,
        event_id=event_id,
    )
