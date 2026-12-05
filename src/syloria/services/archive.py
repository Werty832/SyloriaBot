"""Business message archiving service.

Pipeline for ``business_message`` and ``edited_business_message``:

1. Resolve the tenant from ``message.business_connection_id``.
2. Read-only check: if the latest stored version snapshot equals the incoming
   one, the update is a duplicate — only the inbox event is completed.
3. Download attachments *outside* the DB transaction (network I/O must not
   hold a transaction open). Files over the 20 MB Bot API download limit are
   never fetched; their metadata is kept with status ``unavailable_too_large``.
4. One transaction writes chat, message projection, immutable version,
   attachment rows and the processed mark on the inbox event.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from aiogram import Bot
from aiogram.types import Message

from syloria.database.session import Database
from syloria.repositories import (
    BusinessConnectionRepository,
    ChatRepository,
    MessageAttachmentRepository,
    MessageRepository,
    MessageVersionRepository,
    ProcessingEventRepository,
)
from syloria.services.connections import UnknownBusinessConnectionError
from syloria.storage import Storage, build_object_key

# Bot API cloud download limit. Files above it keep metadata only.
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024
DOWNLOAD_TIMEOUT = 30

ATTACHMENT_KINDS: tuple[str, ...] = (
    "photo",
    "document",
    "video",
    "animation",
    "audio",
    "voice",
    "video_note",
    "sticker",
)

# Message fields that indicate a service/action update rather than content.
SERVICE_FIELDS: tuple[str, ...] = (
    "new_chat_members",
    "left_chat_member",
    "new_chat_title",
    "new_chat_photo",
    "delete_chat_photo",
    "group_chat_created",
    "supergroup_chat_created",
    "channel_chat_created",
    "migrate_to_chat_id",
    "migrate_from_chat_id",
    "pinned_message",
    "video_chat_scheduled",
    "video_chat_started",
    "video_chat_ended",
    "video_chat_participants_invited",
    "forum_topic_created",
    "forum_topic_edited",
    "forum_topic_closed",
    "forum_topic_reopened",
    "general_forum_topic_hidden",
    "general_forum_topic_unhidden",
    "giveaway_created",
    "giveaway",
    "giveaway_winners",
    "giveaway_completed",
    "paid_message_price_changed",
    "write_access_allowed",
    "users_shared",
    "chat_shared",
    "story",
)

STATUS_STORED = "stored"
STATUS_UNAVAILABLE_TOO_LARGE = "unavailable_too_large"
STATUS_FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AttachmentSpec:
    """Download-independent description of one message attachment."""

    kind: str
    file_id: str
    file_unique_id: str | None
    mime_type: str | None
    file_size: int | None
    extra: dict[str, Any]


@dataclass(frozen=True, slots=True)
class PreparedAttachment:
    """Attachment after the download phase."""

    spec: AttachmentSpec
    attachment_id: uuid.UUID
    object_key: str | None
    download_status: str
    file_size: int | None


@dataclass(frozen=True, slots=True)
class _DownloadOutcome:
    kind: str  # "ok" | "too_large" | "failed"
    data: bytes | None = None


def _dump(value: Any) -> Any:
    if value is None:
        return None
    return value.model_dump(mode="json", exclude_none=True)


def detect_content_type(message: Message) -> str:
    """Classify the message into a stable content type string."""

    for kind in ATTACHMENT_KINDS:
        if getattr(message, kind, None):
            return kind
    if message.text:
        return "text"
    for field in SERVICE_FIELDS:
        if getattr(message, field, None) is not None:
            return "service"
    return "unsupported"


def extract_attachment_specs(message: Message) -> list[AttachmentSpec]:
    """Collect file references for every media field Telegram sent."""

    specs: list[AttachmentSpec] = []
    for kind in ATTACHMENT_KINDS:
        value = getattr(message, kind, None)
        if not value:
            continue
        if kind == "photo":
            # Telegram sends several sizes; the last one is the largest.
            candidates = [value[-1]] if isinstance(value, list) else [value]
        else:
            candidates = [value]
        for file_obj in candidates:
            specs.append(
                AttachmentSpec(
                    kind=kind,
                    file_id=file_obj.file_id,
                    file_unique_id=file_obj.file_unique_id,
                    mime_type=getattr(file_obj, "mime_type", None),
                    file_size=getattr(file_obj, "file_size", None),
                    extra={
                        key: val
                        for key, val in {
                            "file_name": getattr(file_obj, "file_name", None),
                            "emoji": getattr(file_obj, "emoji", None),
                            "duration": getattr(file_obj, "duration", None),
                            "width": getattr(file_obj, "width", None),
                            "height": getattr(file_obj, "height", None),
                        }.items()
                        if val is not None
                    },
                )
            )
    return specs


def build_message_fields(message: Message) -> dict[str, Any]:
    """Normalise the Telegram Message into projection column values."""

    content_type = detect_content_type(message)
    entities = message.entities or message.caption_entities or []

    payload: dict[str, Any] = {}
    if message.business_connection_id:
        payload["business_connection_id"] = message.business_connection_id
    if message.media_group_id:
        payload["media_group_id"] = message.media_group_id
    if message.forward_origin is not None:
        payload["forward_origin"] = _dump(message.forward_origin)
    if content_type in {"service", "unsupported"}:
        payload["raw"] = message.model_dump(mode="json", exclude_none=True)

    sender = _dump(message.from_user) or {}

    return {
        "content_type": content_type,
        "text": message.text,
        "caption": message.caption,
        "entities": [_dump(entity) for entity in entities],
        "sender": sender,
        "payload": payload,
    }


def build_snapshot(message: Message, specs: list[AttachmentSpec]) -> dict[str, Any]:
    """Build the immutable version snapshot used for change detection."""

    fields = build_message_fields(message)
    return {
        **fields,
        "date": message.date.isoformat(),
        "attachments": [
            {
                "kind": spec.kind,
                "file_unique_id": spec.file_unique_id,
                "file_size": spec.file_size,
                "mime_type": spec.mime_type,
            }
            for spec in specs
        ],
    }


class ArchiveService:
    """Archives business messages with version history and attachments."""

    def __init__(self, database: Database, storage: Storage) -> None:
        self._database = database
        self._storage = storage

    async def archive_message(
        self,
        *,
        bot: Bot,
        message: Message,
        event_id: uuid.UUID,
    ) -> None:
        """Archive one business message (new or edited). Idempotent."""

        connection = await self._resolve_connection(message.business_connection_id)
        user_id, connection_id = connection

        fields = build_message_fields(message)
        specs = extract_attachment_specs(message)
        snapshot = build_snapshot(message, specs)

        if await self._is_duplicate(user_id, connection_id, message, snapshot):
            await self._complete_duplicate(user_id, connection_id, event_id)
            return

        prepared = await self._prepare_attachments(bot=bot, specs=specs, user_id=user_id)

        now = datetime.now(UTC)
        async with self._database.transaction() as session:
            chat = await ChatRepository(session, user_id).get_or_create(
                business_connection_id=connection_id,
                telegram_chat_id=message.chat.id,
                chat_type=message.chat.type,
                title=message.chat.title,
                username=message.chat.username,
                now=now,
            )
            message_row = await MessageRepository(session, user_id).get_or_create(
                chat_id=chat.id,
                telegram_message_id=message.message_id,
                date=message.date,
                sender=fields["sender"],
                content_type=fields["content_type"],
                text=fields["text"],
                caption=fields["caption"],
                entities=fields["entities"],
                payload=fields["payload"],
                now=now,
            )

            # complete() attaches the tenant ids to the inbox event; it must
            # run before version/attachment inserts because their FKs to
            # processing_events are composite (user_id, event_id).
            await ProcessingEventRepository(session).complete(
                event_id,
                user_id=user_id,
                business_connection_id=connection_id,
                now=now,
            )

            version_repo = MessageVersionRepository(session, user_id)
            latest = await version_repo.latest_for_message(message_row.id)
            if latest is not None and latest.snapshot == snapshot:
                # A concurrent delivery already stored this exact version.
                return

            version = await version_repo.create(
                message_id=message_row.id,
                version_no=1 if latest is None else latest.version_no + 1,
                observed_at=now,
                saved_at=now,
                source_event_id=event_id,
                snapshot=snapshot,
            )

            attachment_repo = MessageAttachmentRepository(session, user_id)
            for item in prepared:
                await attachment_repo.create(
                    attachment_id=item.attachment_id,
                    message_version_id=version.id,
                    saved_at=now,
                    kind=item.spec.kind,
                    telegram_file_id=item.spec.file_id,
                    telegram_file_unique_id=item.spec.file_unique_id,
                    object_key=item.object_key,
                    mime_type=item.spec.mime_type,
                    file_size=item.file_size,
                    download_status=item.download_status,
                    metadata=item.spec.extra,
                )

    async def _resolve_connection(self, telegram_connection_id: str) -> tuple[uuid.UUID, uuid.UUID]:
        async with self._database.session() as session:
            row = await BusinessConnectionRepository(session).find_by_telegram_id(
                telegram_connection_id
            )
            if row is None:
                raise UnknownBusinessConnectionError(
                    f"Unknown business connection: {telegram_connection_id}"
                )
            return row.user_id, row.id

    async def _is_duplicate(
        self,
        user_id: uuid.UUID,
        connection_id: uuid.UUID,
        message: Message,
        snapshot: dict[str, Any],
    ) -> bool:
        """True when the latest stored version already equals this snapshot."""

        async with self._database.session() as session:
            chat = await ChatRepository(session, user_id).find_by_telegram_chat(
                business_connection_id=connection_id,
                telegram_chat_id=message.chat.id,
            )
            if chat is None:
                return False
            message_row = await MessageRepository(session, user_id).find_by_telegram_id(
                chat_id=chat.id, telegram_message_id=message.message_id
            )
            if message_row is None:
                return False
            latest = await MessageVersionRepository(session, user_id).latest_for_message(
                message_row.id
            )
            return latest is not None and latest.snapshot == snapshot

    async def _complete_duplicate(
        self, user_id: uuid.UUID, connection_id: uuid.UUID, event_id: uuid.UUID
    ) -> None:
        async with self._database.transaction() as session:
            await ProcessingEventRepository(session).complete(
                event_id,
                user_id=user_id,
                business_connection_id=connection_id,
            )

    async def _prepare_attachments(
        self, *, bot: Bot, specs: list[AttachmentSpec], user_id: uuid.UUID
    ) -> list[PreparedAttachment]:
        prepared: list[PreparedAttachment] = []
        for spec in specs:
            attachment_id = uuid.uuid4()
            object_key = build_object_key(str(user_id), "attachments", str(attachment_id))
            status = STATUS_STORED
            stored_key: str | None = None
            stored_size = spec.file_size

            outcome = await self._download(bot, spec)
            if outcome.kind == "too_large":
                status = STATUS_UNAVAILABLE_TOO_LARGE
                object_key = ""
            elif outcome.kind == "failed":
                status = STATUS_FAILED
                object_key = ""
            else:
                await self._storage.save(object_key, outcome.data)
                stored_key = object_key
                stored_size = len(outcome.data)

            prepared.append(
                PreparedAttachment(
                    spec=spec,
                    attachment_id=attachment_id,
                    object_key=stored_key,
                    download_status=status,
                    file_size=stored_size,
                )
            )
        return prepared

    async def _download(self, bot: Bot, spec: AttachmentSpec) -> _DownloadOutcome:
        """Download via the official Bot API, enforcing the 20 MB cap.

        A declared ``file_size`` above the limit short-circuits before any
        network call; the downloaded byte count is checked again defensively.
        """

        if spec.file_size is not None and spec.file_size > MAX_DOWNLOAD_BYTES:
            return _DownloadOutcome(kind="too_large")
        try:
            telegram_file = await bot.get_file(spec.file_id, request_timeout=DOWNLOAD_TIMEOUT)
            if telegram_file.file_size is not None and telegram_file.file_size > MAX_DOWNLOAD_BYTES:
                return _DownloadOutcome(kind="too_large")
            stream = await bot.download(telegram_file, timeout=DOWNLOAD_TIMEOUT)
            if stream is None:
                return _DownloadOutcome(kind="failed")
            data = stream.read()
        except Exception:
            return _DownloadOutcome(kind="failed")
        if len(data) > MAX_DOWNLOAD_BYTES:
            return _DownloadOutcome(kind="too_large")
        return _DownloadOutcome(kind="ok", data=data)


__all__ = [
    "ArchiveService",
    "AttachmentSpec",
    "MAX_DOWNLOAD_BYTES",
    "build_message_fields",
    "build_snapshot",
    "detect_content_type",
    "extract_attachment_specs",
]
