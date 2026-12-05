from __future__ import annotations

import random
import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from syloria.database.models import (
    Chat,
    DailyMessageUsage,
    Message,
    MessageAttachment,
    MessageQuotaEntry,
    MessageVersion,
    ProcessingEvent,
    Subscription,
    User,
)
from syloria.database.session import Database
from tests.helpers import seed_tenant


async def test_chat_cannot_mix_two_tenants(database: Database) -> None:
    first = await seed_tenant(database)
    second = await seed_tenant(database)
    now = datetime.now(UTC)

    with pytest.raises(IntegrityError):
        async with database.transaction() as session:
            session.add(
                Chat(
                    id=uuid.uuid4(),
                    user_id=first.user_id,
                    business_connection_id=second.connection_id,
                    telegram_chat_id=random.randint(1_000_000_000, 9_000_000_000),
                    chat_type="private",
                    last_seen_at=now,
                )
            )


async def test_deleting_message_keeps_version_tenant_and_nulls_reference(
    database: Database,
) -> None:
    seed = await seed_tenant(database)

    async with database.transaction() as session:
        await session.execute(delete(Message).where(Message.id == seed.message_id))

    async with database.session() as session:
        version = await session.get(MessageVersion, seed.version_id)
        assert version is not None
        assert version.message_id is None
        assert version.user_id == seed.user_id


async def test_deleting_version_keeps_attachment_tenant_and_nulls_reference(
    database: Database,
) -> None:
    seed = await seed_tenant(database)

    async with database.transaction() as session:
        await session.execute(delete(MessageVersion).where(MessageVersion.id == seed.version_id))

    async with database.session() as session:
        attachment = await session.get(MessageAttachment, seed.attachment_id)
        assert attachment is not None
        assert attachment.message_version_id is None
        assert attachment.user_id == seed.user_id


async def test_trial_is_unique_per_user(database: Database) -> None:
    seed = await seed_tenant(database)
    now = datetime.now(UTC)

    with pytest.raises(IntegrityError):
        async with database.transaction() as session:
            session.add(
                Subscription(
                    id=uuid.uuid4(),
                    user_id=seed.user_id,
                    plan="trial",
                    status="active",
                    started_at=now,
                )
            )

    async with database.transaction() as session:
        session.add(
            Subscription(
                id=uuid.uuid4(),
                user_id=seed.user_id,
                plan="paid",
                status="active",
                started_at=now,
            )
        )
        session.add(
            Subscription(
                id=uuid.uuid4(),
                user_id=seed.user_id,
                plan="paid",
                status="active",
                started_at=now,
            )
        )


async def test_telegram_user_id_is_unique(database: Database) -> None:
    seed = await seed_tenant(database)

    with pytest.raises(IntegrityError):
        async with database.transaction() as session:
            session.add(
                User(
                    id=uuid.uuid4(),
                    telegram_user_id=seed.telegram_user_id,
                    created_at=datetime.now(UTC),
                )
            )


async def test_telegram_update_id_is_unique(database: Database) -> None:
    seed = await seed_tenant(database)
    now = datetime.now(UTC)

    async with database.session() as session:
        event = await session.get(ProcessingEvent, seed.event_id)
        assert event is not None
        update_id = event.telegram_update_id

    with pytest.raises(IntegrityError):
        async with database.transaction() as session:
            session.add(
                ProcessingEvent(
                    id=uuid.uuid4(),
                    telegram_update_id=update_id,
                    user_id=None,
                    business_connection_id=None,
                    event_type="business_message",
                    received_at=now,
                    status="received",
                    attempts=0,
                    saved_at=now,
                )
            )


async def test_daily_usage_uniqueness_and_limit_check(database: Database) -> None:
    seed = await seed_tenant(database)
    now = datetime.now(UTC)
    usage_date = date(2026, 12, 5)

    async with database.transaction() as session:
        session.add(
            DailyMessageUsage(
                id=uuid.uuid4(),
                user_id=seed.user_id,
                usage_date=usage_date,
                subscription_id=seed.subscription_id,
                counted_messages=0,
                daily_limit=20,
                saved_at=now,
            )
        )

    with pytest.raises(IntegrityError):
        async with database.transaction() as session:
            session.add(
                DailyMessageUsage(
                    id=uuid.uuid4(),
                    user_id=seed.user_id,
                    usage_date=usage_date,
                    subscription_id=seed.subscription_id,
                    counted_messages=0,
                    daily_limit=20,
                    saved_at=now,
                )
            )

    with pytest.raises(IntegrityError):
        async with database.transaction() as session:
            session.add(
                DailyMessageUsage(
                    id=uuid.uuid4(),
                    user_id=seed.user_id,
                    usage_date=date(2026, 12, 6),
                    subscription_id=seed.subscription_id,
                    counted_messages=21,
                    daily_limit=20,
                    saved_at=now,
                )
            )


async def test_quota_entry_uniqueness_and_outcome_check(database: Database) -> None:
    seed = await seed_tenant(database)
    now = datetime.now(UTC)
    usage_date = date(2026, 12, 5)

    async with database.transaction() as session:
        session.add(
            MessageQuotaEntry(
                id=uuid.uuid4(),
                user_id=seed.user_id,
                subscription_id=seed.subscription_id,
                business_connection_id=seed.connection_id,
                telegram_chat_id=seed.telegram_chat_id,
                telegram_message_id=seed.telegram_message_id,
                usage_date=usage_date,
                event_id=seed.event_id,
                outcome="counted",
                saved_at=now,
            )
        )

    with pytest.raises(IntegrityError):
        async with database.transaction() as session:
            session.add(
                MessageQuotaEntry(
                    id=uuid.uuid4(),
                    user_id=seed.user_id,
                    subscription_id=seed.subscription_id,
                    business_connection_id=seed.connection_id,
                    telegram_chat_id=seed.telegram_chat_id,
                    telegram_message_id=seed.telegram_message_id,
                    usage_date=usage_date,
                    event_id=seed.event_id,
                    outcome="counted",
                    saved_at=now,
                )
            )

    with pytest.raises(IntegrityError):
        async with database.transaction() as session:
            session.add(
                MessageQuotaEntry(
                    id=uuid.uuid4(),
                    user_id=seed.user_id,
                    subscription_id=seed.subscription_id,
                    business_connection_id=seed.connection_id,
                    telegram_chat_id=seed.telegram_chat_id,
                    telegram_message_id=seed.telegram_message_id + 1,
                    usage_date=usage_date,
                    event_id=seed.event_id,
                    outcome="invalid",
                    saved_at=now,
                )
            )
