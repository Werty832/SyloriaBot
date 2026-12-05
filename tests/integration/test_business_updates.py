"""Integration tests for Business Update handling and archiving.

Updates are fed through a real aiogram Dispatcher with the inbox middleware,
against the dedicated ``syloria_test`` database. The Bot instance is real but
no Telegram API call is made: text-only updates need no downloads, and the
oversized-file test short-circuits before ``getFile``.

The test database is migrated once per session and rows persist between
tests, so every test uses unique ``update_id`` and ``telegram_message_id``
values and scopes row-count assertions to its own message.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import Update
from sqlalchemy import func, select

from syloria.bot.dispatcher import create_dispatcher
from syloria.config import Settings
from syloria.database.models import (
    BusinessConnection,
    Chat,
    DeletedMessage,
    Message,
    MessageAttachment,
    MessageVersion,
    ProcessingEvent,
    User,
)
from syloria.database.session import Database
from syloria.services.archive import MAX_DOWNLOAD_BYTES
from syloria.services.connections import UnknownBusinessConnectionError
from syloria.storage.local import LocalStorage

CONNECTION_ID = "biz-conn-1"
OWNER_TG_ID = 900001
CHAT_TG_ID = 900100

_update_ids = itertools.count(1000)


def new_update_id() -> int:
    return next(_update_ids)


@dataclass
class FeedContext:
    dispatcher: Dispatcher
    bot: Bot
    database: Database
    storage: LocalStorage


@pytest.fixture
async def feed_context(database: Database, settings: Settings, tmp_path: Path):
    storage = LocalStorage(tmp_path / "archive-storage")
    await storage.ensure_ready()
    dispatcher = create_dispatcher()
    dispatcher["database"] = database
    dispatcher["storage"] = storage
    bot = Bot(token="123456:TEST_TOKEN")
    try:
        yield FeedContext(dispatcher=dispatcher, bot=bot, database=database, storage=storage)
    finally:
        await bot.session.close()


async def feed(ctx: FeedContext, payload: dict[str, Any]) -> None:
    update = Update.model_validate(payload)
    await ctx.dispatcher.feed_update(ctx.bot, update)


def connection_payload(
    update_id: int,
    *,
    connection_id: str = CONNECTION_ID,
    is_enabled: bool = True,
    rights: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "business_connection": {
            "id": connection_id,
            "user": {"id": OWNER_TG_ID, "is_bot": False, "first_name": "Owner"},
            "user_chat_id": 555000,
            "date": 1700000000,
            "is_enabled": is_enabled,
            "rights": rights
            if rights is not None
            else {"can_reply": True, "can_read_messages": True},
            "can_reply": True,
        },
    }


def message_payload(
    update_id: int,
    *,
    message_id: int,
    text: str | None = "hello",
    edited: bool = False,
    connection_id: str = CONNECTION_ID,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    message: dict[str, Any] = {
        "message_id": message_id,
        "date": 1700000100,
        "chat": {"id": CHAT_TG_ID, "type": "private", "first_name": "Peer"},
        "from": {"id": 900200, "is_bot": False, "first_name": "Sender"},
        "business_connection_id": connection_id,
    }
    if text is not None:
        message["text"] = text
    if extra:
        message.update(extra)
    key = "edited_business_message" if edited else "business_message"
    return {"update_id": update_id, key: message}


async def connect(
    ctx: FeedContext,
    update_id: int | None = None,
    *,
    connection_id: str = CONNECTION_ID,
) -> int:
    uid = update_id if update_id is not None else new_update_id()
    await feed(ctx, connection_payload(uid, connection_id=connection_id))
    return uid


async def count(session, model, **filters) -> int:
    stmt = select(func.count()).select_from(model)
    for key, value in filters.items():
        stmt = stmt.where(getattr(model, key) == value)
    return (await session.execute(stmt)).scalar_one()


async def get_message(session, telegram_message_id: int) -> Message:
    return (
        await session.execute(
            select(Message).where(Message.telegram_message_id == telegram_message_id)
        )
    ).scalar_one()


async def test_connection_creates_user_and_connection(feed_context: FeedContext) -> None:
    ctx = feed_context
    uid = await connect(ctx)

    async with ctx.database.session() as session:
        user = (
            await session.execute(select(User).where(User.telegram_user_id == OWNER_TG_ID))
        ).scalar_one()
        connection = (
            await session.execute(
                select(BusinessConnection).where(
                    BusinessConnection.telegram_connection_id == CONNECTION_ID
                )
            )
        ).scalar_one()
        assert connection.user_id == user.id
        assert connection.is_enabled is True
        assert connection.rights["can_reply"] is True
        assert connection.connected_at is not None

        event = (
            await session.execute(
                select(ProcessingEvent).where(ProcessingEvent.telegram_update_id == uid)
            )
        ).scalar_one()
        assert event.status == "processed"
        assert event.user_id == user.id
        assert event.business_connection_id == connection.id


async def test_connection_rights_and_disable_are_updated(
    feed_context: FeedContext,
) -> None:
    ctx = feed_context
    await connect(ctx)
    await feed(
        ctx,
        connection_payload(
            new_update_id(),
            is_enabled=False,
            rights={"can_reply": False, "can_read_messages": True},
        ),
    )

    async with ctx.database.session() as session:
        rows = (
            (
                await session.execute(
                    select(BusinessConnection).where(
                        BusinessConnection.telegram_connection_id == CONNECTION_ID
                    )
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1
        assert rows[0].is_enabled is False
        assert rows[0].rights["can_reply"] is False


async def test_duplicate_update_id_is_processed_once(feed_context: FeedContext) -> None:
    ctx = feed_context
    uid = new_update_id()
    payload = connection_payload(uid, connection_id="biz-conn-dup")
    await feed(ctx, payload)
    await feed(ctx, payload)

    async with ctx.database.session() as session:
        assert await count(session, ProcessingEvent, telegram_update_id=uid) == 1
        assert (
            await count(
                session,
                BusinessConnection,
                telegram_connection_id="biz-conn-dup",
            )
            == 1
        )


async def test_business_message_is_archived(feed_context: FeedContext) -> None:
    ctx = feed_context
    await connect(ctx)
    uid = new_update_id()
    await feed(ctx, message_payload(uid, message_id=101, text="hello archive"))

    async with ctx.database.session() as session:
        message = await get_message(session, 101)
        assert message.content_type == "text"
        assert message.text == "hello archive"
        assert message.is_deleted is False

        chat = await session.get(Chat, message.chat_id)
        assert chat is not None
        assert chat.telegram_chat_id == CHAT_TG_ID

        version = (
            await session.execute(
                select(MessageVersion).where(MessageVersion.message_id == message.id)
            )
        ).scalar_one()
        assert version.version_no == 1
        assert version.snapshot["text"] == "hello archive"
        assert version.source_event_id is not None

        event = (
            await session.execute(
                select(ProcessingEvent).where(ProcessingEvent.telegram_update_id == uid)
            )
        ).scalar_one()
        assert event.status == "processed"
        assert event.user_id == message.user_id


async def test_forward_and_media_group_metadata_is_kept(feed_context: FeedContext) -> None:
    ctx = feed_context
    await connect(ctx)
    await feed(
        ctx,
        message_payload(
            new_update_id(),
            message_id=102,
            text="album item",
            extra={
                "media_group_id": "album-42",
                "forward_origin": {
                    "type": "user",
                    "sender_user": {"id": 1, "is_bot": False, "first_name": "Orig"},
                    "date": 1699999999,
                },
            },
        ),
    )

    async with ctx.database.session() as session:
        message = await get_message(session, 102)
        assert message.payload["media_group_id"] == "album-42"
        assert message.payload["forward_origin"]["type"] == "user"
        assert message.payload["business_connection_id"] == CONNECTION_ID


async def test_edit_creates_new_version_only_on_change(feed_context: FeedContext) -> None:
    ctx = feed_context
    await connect(ctx)
    await feed(ctx, message_payload(new_update_id(), message_id=103, text="v1"))
    await feed(
        ctx,
        message_payload(new_update_id(), message_id=103, text="v2", edited=True),
    )
    # Same content again via another edited update: no new version.
    await feed(
        ctx,
        message_payload(new_update_id(), message_id=103, text="v2", edited=True),
    )

    async with ctx.database.session() as session:
        message = await get_message(session, 103)
        assert message.text == "v2"

        versions = (
            (
                await session.execute(
                    select(MessageVersion)
                    .where(MessageVersion.message_id == message.id)
                    .order_by(MessageVersion.version_no)
                )
            )
            .scalars()
            .all()
        )
        assert [v.version_no for v in versions] == [1, 2]
        assert versions[0].snapshot["text"] == "v1"
        assert versions[1].snapshot["text"] == "v2"
        # Each version keeps its own saved_at and source event.
        assert versions[0].saved_at is not None
        assert versions[1].source_event_id is not None


async def test_repeated_business_message_does_not_duplicate(
    feed_context: FeedContext,
) -> None:
    ctx = feed_context
    await connect(ctx)
    uid = new_update_id()
    payload = message_payload(uid, message_id=104, text="once")
    await feed(ctx, payload)
    await feed(ctx, payload)

    async with ctx.database.session() as session:
        assert await count(session, Message, telegram_message_id=104) == 1
        message = await get_message(session, 104)
        assert await count(session, MessageVersion, message_id=message.id) == 1


async def test_deleted_messages_marks_archived_and_records_unknown(
    feed_context: FeedContext,
) -> None:
    ctx = feed_context
    await connect(ctx)
    await feed(
        ctx,
        message_payload(new_update_id(), message_id=105, text="bye soon"),
    )
    deletion_uid = new_update_id()
    await feed(
        ctx,
        {
            "update_id": deletion_uid,
            "deleted_business_messages": {
                "business_connection_id": CONNECTION_ID,
                "chat": {"id": CHAT_TG_ID, "type": "private", "first_name": "Peer"},
                "message_ids": [105, 999],
            },
        },
    )

    async with ctx.database.session() as session:
        archived = await get_message(session, 105)
        assert archived.is_deleted is True
        # Content is retained: versions are untouched by the deletion event.
        assert await count(session, MessageVersion, message_id=archived.id) == 1

        markers = (
            (
                await session.execute(
                    select(DeletedMessage).order_by(DeletedMessage.telegram_message_id)
                )
            )
            .scalars()
            .all()
        )
        assert len(markers) == 2
        by_tg = {m.telegram_message_id: m for m in markers}
        assert by_tg[105].matched_message_id == archived.id
        assert by_tg[105].chat_id == archived.chat_id
        assert by_tg[999].matched_message_id is None
        assert by_tg[999].chat_id is not None  # chat itself is known

        event = (
            await session.execute(
                select(ProcessingEvent).where(ProcessingEvent.telegram_update_id == deletion_uid)
            )
        ).scalar_one()
        assert event.status == "processed"


async def test_oversized_attachment_keeps_metadata_without_download(
    feed_context: FeedContext,
) -> None:
    ctx = feed_context
    await connect(ctx)
    await feed(
        ctx,
        message_payload(
            new_update_id(),
            message_id=106,
            text=None,
            extra={
                "document": {
                    "file_id": "big-file-id",
                    "file_unique_id": "big-unique",
                    "file_name": "huge.bin",
                    "mime_type": "application/octet-stream",
                    "file_size": MAX_DOWNLOAD_BYTES + 1,
                }
            },
        ),
    )

    async with ctx.database.session() as session:
        message = await get_message(session, 106)
        assert message.content_type == "document"

        attachment = (await session.execute(select(MessageAttachment))).scalar_one()
        assert attachment.download_status == "unavailable_too_large"
        assert attachment.telegram_file_id == "big-file-id"
        assert attachment.telegram_file_unique_id == "big-unique"
        assert attachment.object_key is None
        assert attachment.file_size == MAX_DOWNLOAD_BYTES + 1

        # The message itself is archived normally.
        assert await count(session, MessageVersion, message_id=message.id) == 1


async def test_failed_update_is_retried_on_redelivery(
    feed_context: FeedContext,
) -> None:
    """A message for an unknown connection fails, then succeeds on retry."""

    ctx = feed_context
    late_connection = "biz-conn-late"
    uid = new_update_id()
    message_update = message_payload(
        uid, message_id=107, text="late", connection_id=late_connection
    )

    # No business_connection exists yet -> processing fails and propagates.
    with pytest.raises(UnknownBusinessConnectionError):
        await feed(ctx, message_update)
    async with ctx.database.session() as session:
        event = (
            await session.execute(
                select(ProcessingEvent).where(ProcessingEvent.telegram_update_id == uid)
            )
        ).scalar_one()
        assert event.status == "failed"

    # Connection arrives, then Telegram redelivers the same update.
    await connect(ctx, connection_id=late_connection)
    await feed(ctx, message_update)

    async with ctx.database.session() as session:
        event = (
            await session.execute(
                select(ProcessingEvent).where(ProcessingEvent.telegram_update_id == uid)
            )
        ).scalar_one()
        assert event.status == "processed"
        message = await get_message(session, 107)
        assert await count(session, MessageVersion, message_id=message.id) == 1


async def test_unknown_update_type_is_recorded_not_dropped(
    feed_context: FeedContext,
) -> None:
    ctx = feed_context
    # An Update with no business payload is still recorded in the inbox.
    uid = new_update_id()
    await feed(ctx, {"update_id": uid})

    async with ctx.database.session() as session:
        event = (
            await session.execute(
                select(ProcessingEvent).where(ProcessingEvent.telegram_update_id == uid)
            )
        ).scalar_one()
        assert event.event_type == "unsupported"
        assert event.status == "processed"
