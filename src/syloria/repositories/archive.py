"""Tenant-scoped repositories for the archive domain.

Every repository that touches client data accepts ``user_id`` from a verified
context and includes it in every query. Lookups that must happen before the
tenant is known (by Telegram identifiers) live on ``BaseRepository`` and are
only used to *resolve* the tenant, never to read client content.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update

from syloria.database.models import (
    BusinessConnection,
    Chat,
    Message,
    MessageAttachment,
    MessageVersion,
    User,
)
from syloria.repositories.base import BaseRepository, TenantRepository


class UserRepository(BaseRepository):
    """User lookup/creation by Telegram id (pre-tenant resolution)."""

    async def find_by_telegram_id(self, telegram_user_id: int) -> User | None:
        result = await self.session.execute(
            select(User).where(User.telegram_user_id == telegram_user_id)
        )
        return result.scalar_one_or_none()

    async def get_or_create(self, *, telegram_user_id: int, now: datetime) -> User:
        user = await self.find_by_telegram_id(telegram_user_id)
        if user is not None:
            return user
        user = User(id=uuid.uuid4(), telegram_user_id=telegram_user_id, created_at=now)
        self.session.add(user)
        await self.session.flush()
        return user


class BusinessConnectionRepository(BaseRepository):
    """Connection lookup by Telegram id, then tenant-scoped access."""

    async def find_by_telegram_id(self, telegram_connection_id: str) -> BusinessConnection | None:
        result = await self.session.execute(
            select(BusinessConnection).where(
                BusinessConnection.telegram_connection_id == telegram_connection_id
            )
        )
        return result.scalar_one_or_none()


class ChatRepository(TenantRepository):
    """Tenant-scoped chat storage."""

    async def find_by_telegram_chat(
        self, *, business_connection_id: uuid.UUID, telegram_chat_id: int
    ) -> Chat | None:
        result = await self.session.execute(
            select(Chat).where(
                Chat.user_id == self.user_id,
                Chat.business_connection_id == business_connection_id,
                Chat.telegram_chat_id == telegram_chat_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_or_create(
        self,
        *,
        business_connection_id: uuid.UUID,
        telegram_chat_id: int,
        chat_type: str,
        title: str | None,
        username: str | None,
        now: datetime,
    ) -> Chat:
        chat = await self.find_by_telegram_chat(
            business_connection_id=business_connection_id,
            telegram_chat_id=telegram_chat_id,
        )
        if chat is not None:
            chat.chat_type = chat_type
            chat.title = title
            chat.username = username
            chat.last_seen_at = now
            return chat

        chat = Chat(
            id=uuid.uuid4(),
            user_id=self.user_id,
            business_connection_id=business_connection_id,
            telegram_chat_id=telegram_chat_id,
            chat_type=chat_type,
            title=title,
            username=username,
            last_seen_at=now,
        )
        self.session.add(chat)
        await self.session.flush()
        return chat


class MessageRepository(TenantRepository):
    """Tenant-scoped message projection storage."""

    async def find_by_telegram_id(
        self,
        *,
        chat_id: uuid.UUID,
        telegram_message_id: int,
        for_update: bool = False,
    ) -> Message | None:
        query = select(Message).where(
            Message.user_id == self.user_id,
            Message.chat_id == chat_id,
            Message.telegram_message_id == telegram_message_id,
        )
        if for_update:
            query = query.with_for_update()
        result = await self.session.execute(query)
        return result.scalar_one_or_none()

    async def get_or_create(
        self,
        *,
        chat_id: uuid.UUID,
        telegram_message_id: int,
        date: datetime,
        sender: dict,
        content_type: str,
        text: str | None,
        caption: str | None,
        entities: list,
        payload: dict,
        now: datetime,
    ) -> Message:
        message = await self.find_by_telegram_id(
            chat_id=chat_id,
            telegram_message_id=telegram_message_id,
            for_update=True,
        )
        if message is not None:
            message.date = date
            message.sender = sender
            message.content_type = content_type
            message.text = text
            message.caption = caption
            message.entities = entities
            message.payload = payload
            message.is_deleted = False
            message.updated_at = now
            return message

        message = Message(
            id=uuid.uuid4(),
            user_id=self.user_id,
            chat_id=chat_id,
            telegram_message_id=telegram_message_id,
            date=date,
            sender=sender,
            content_type=content_type,
            text=text,
            caption=caption,
            entities=entities,
            payload=payload,
            is_deleted=False,
            updated_at=now,
            saved_at=now,
        )
        self.session.add(message)
        await self.session.flush()
        return message

    async def mark_deleted(self, message_id: uuid.UUID) -> None:
        await self.session.execute(
            update(Message)
            .where(Message.id == message_id, Message.user_id == self.user_id)
            .values(is_deleted=True)
        )


class MessageVersionRepository(TenantRepository):
    """Immutable message version storage."""

    async def latest_for_message(self, message_id: uuid.UUID) -> MessageVersion | None:
        result = await self.session.execute(
            select(MessageVersion)
            .where(
                MessageVersion.user_id == self.user_id,
                MessageVersion.message_id == message_id,
            )
            .order_by(MessageVersion.version_no.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def next_version_no(self, message_id: uuid.UUID) -> int:
        latest = await self.latest_for_message(message_id)
        return 1 if latest is None else latest.version_no + 1

    async def create(
        self,
        *,
        message_id: uuid.UUID,
        version_no: int,
        observed_at: datetime,
        saved_at: datetime,
        source_event_id: uuid.UUID | None,
        snapshot: dict,
    ) -> MessageVersion:
        version = MessageVersion(
            id=uuid.uuid4(),
            user_id=self.user_id,
            message_id=message_id,
            version_no=version_no,
            observed_at=observed_at,
            saved_at=saved_at,
            source_event_id=source_event_id,
            snapshot=snapshot,
        )
        self.session.add(version)
        await self.session.flush()
        return version


class MessageAttachmentRepository(TenantRepository):
    """Tenant-scoped attachment metadata storage."""

    async def create(
        self,
        *,
        attachment_id: uuid.UUID,
        message_version_id: uuid.UUID,
        saved_at: datetime,
        kind: str,
        telegram_file_id: str | None,
        telegram_file_unique_id: str | None,
        object_key: str | None,
        mime_type: str | None,
        file_size: int | None,
        download_status: str,
        metadata: dict,
    ) -> MessageAttachment:
        attachment = MessageAttachment(
            id=attachment_id,
            user_id=self.user_id,
            message_version_id=message_version_id,
            saved_at=saved_at,
            kind=kind,
            telegram_file_id=telegram_file_id,
            telegram_file_unique_id=telegram_file_unique_id,
            object_key=object_key,
            mime_type=mime_type,
            file_size=file_size,
            download_status=download_status,
            metadata_=metadata,
        )
        self.session.add(attachment)
        await self.session.flush()
        return attachment


__all__ = [
    "BusinessConnectionRepository",
    "ChatRepository",
    "MessageAttachmentRepository",
    "MessageRepository",
    "MessageVersionRepository",
    "UserRepository",
]
