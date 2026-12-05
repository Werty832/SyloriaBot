"""SQLAlchemy models for the approved Syloria data model.

The model intentionally mirrors ``docs/database.md``. Business logic (archive,
trial, quota) is not implemented here; this module only defines persistence
shape, tenant-scoped foreign keys, uniqueness and retention timestamps.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    text as sa_text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from syloria.database.base import Base

_JSON_OBJECT_DEFAULT = sa_text("'{}'::jsonb")
_JSON_ARRAY_DEFAULT = sa_text("'[]'::jsonb")


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("telegram_user_id", name="uq_users_telegram_user_id"),
        Index("ix_users_created_at", "created_at"),
    )


class BusinessConnection(Base):
    __tablename__ = "business_connections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    telegram_connection_id: Mapped[str] = mapped_column(Text, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa_text("true")
    )
    rights: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=_JSON_OBJECT_DEFAULT
    )
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_business_connections_user",
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_business_connections_user_id_id"),
        UniqueConstraint(
            "telegram_connection_id",
            name="uq_business_connections_telegram_connection_id",
        ),
        Index("ix_business_connections_user_enabled", "user_id", "is_enabled"),
    )


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    business_connection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    telegram_chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    chat_type: Mapped[str] = mapped_column("type", Text, nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    username: Mapped[str | None] = mapped_column(Text)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "business_connection_id"],
            ["business_connections.user_id", "business_connections.id"],
            name="fk_chats_connection",
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_chats_user_id_id"),
        UniqueConstraint(
            "user_id",
            "business_connection_id",
            "telegram_chat_id",
            name="uq_chats_user_connection_chat",
        ),
        Index("ix_chats_user_telegram_chat", "user_id", "telegram_chat_id"),
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    chat_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    telegram_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sender: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=_JSON_OBJECT_DEFAULT
    )
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str | None] = mapped_column(Text)
    caption: Mapped[str | None] = mapped_column(Text)
    entities: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=_JSON_ARRAY_DEFAULT
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=_JSON_OBJECT_DEFAULT
    )
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=sa_text("false")
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "chat_id"],
            ["chats.user_id", "chats.id"],
            name="fk_messages_chat",
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_messages_user_id_id"),
        UniqueConstraint(
            "user_id",
            "chat_id",
            "telegram_message_id",
            name="uq_messages_user_chat_telegram_message",
        ),
        Index(
            "ix_messages_user_chat_date",
            "user_id",
            "chat_id",
            sa_text("date DESC"),
        ),
    )


class MessageVersion(Base):
    __tablename__ = "message_versions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    message_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_event_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=_JSON_OBJECT_DEFAULT
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "message_id"],
            ["messages.user_id", "messages.id"],
            name="fk_message_versions_message",
            # PostgreSQL 15+ column-list SET NULL: keep user_id intact while
            # releasing the expired parent message reference.
            ondelete="SET NULL (message_id)",
        ),
        ForeignKeyConstraint(
            ["user_id", "source_event_id"],
            ["processing_events.user_id", "processing_events.id"],
            name="fk_message_versions_source_event",
            ondelete="SET NULL (source_event_id)",
        ),
        UniqueConstraint(
            "user_id", "message_id", "version_no", name="uq_message_versions_message_version"
        ),
        UniqueConstraint("user_id", "id", name="uq_message_versions_user_id_id"),
        CheckConstraint("version_no > 0", name="ck_message_versions_version_no_positive"),
        Index("ix_message_versions_user_saved", "user_id", "saved_at"),
        Index(
            "ix_message_versions_user_message_saved",
            "user_id",
            "message_id",
            "saved_at",
        ),
    )


class MessageAttachment(Base):
    __tablename__ = "message_attachments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    message_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    telegram_file_id: Mapped[str | None] = mapped_column(Text)
    telegram_file_unique_id: Mapped[str | None] = mapped_column(Text)
    object_key: Mapped[str | None] = mapped_column(Text)
    mime_type: Mapped[str | None] = mapped_column(Text)
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    download_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=sa_text("'pending'")
    )
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default=_JSON_OBJECT_DEFAULT
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "message_version_id"],
            ["message_versions.user_id", "message_versions.id"],
            name="fk_message_attachments_version",
            ondelete="SET NULL (message_version_id)",
        ),
        UniqueConstraint("user_id", "id", name="uq_message_attachments_user_id_id"),
        Index("ix_message_attachments_user_saved", "user_id", "saved_at"),
        Index(
            "ix_message_attachments_user_version",
            "user_id",
            "message_version_id",
        ),
        Index(
            "ix_message_attachments_file_unique_id",
            "telegram_file_unique_id",
        ),
    )


class DeletedMessage(Base):
    __tablename__ = "deleted_messages"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    business_connection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    chat_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    telegram_chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    telegram_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    matched_message_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "business_connection_id"],
            ["business_connections.user_id", "business_connections.id"],
            name="fk_deleted_messages_connection",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "chat_id"],
            ["chats.user_id", "chats.id"],
            name="fk_deleted_messages_chat",
            ondelete="SET NULL (chat_id)",
        ),
        # event_id is mandatory and the marker has its own retention period,
        # so the link intentionally stays NO ACTION: the processing event must
        # not be deleted while a live deletion marker references it.
        ForeignKeyConstraint(
            ["user_id", "event_id"],
            ["processing_events.user_id", "processing_events.id"],
            name="fk_deleted_messages_event",
        ),
        ForeignKeyConstraint(
            ["user_id", "matched_message_id"],
            ["messages.user_id", "messages.id"],
            name="fk_deleted_messages_matched_message",
            ondelete="SET NULL (matched_message_id)",
        ),
        UniqueConstraint(
            "user_id",
            "event_id",
            "telegram_message_id",
            name="uq_deleted_messages_user_event_message",
        ),
        Index("ix_deleted_messages_user_saved", "user_id", "saved_at"),
        Index(
            "ix_deleted_messages_user_chat_message",
            "user_id",
            "telegram_chat_id",
            "telegram_message_id",
        ),
    )


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    plan: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider: Mapped[str | None] = mapped_column(Text)
    provider_reference: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_subscriptions_user",
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_subscriptions_user_id_id"),
        Index("ix_subscriptions_user_status_ends", "user_id", "status", "ends_at"),
        Index(
            "uq_subscriptions_trial_user",
            "user_id",
            unique=True,
            postgresql_where=sa_text("plan = 'trial'"),
        ),
        Index(
            "uq_subscriptions_provider_reference",
            "provider",
            "provider_reference",
            unique=True,
            postgresql_where=sa_text("provider_reference IS NOT NULL AND provider_reference <> ''"),
        ),
    )


class AdminUser(Base):
    __tablename__ = "admin_users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    login: Mapped[str] = mapped_column(Text, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_admin_users_created_at", "created_at"),)


# Normalised (case-insensitive) uniqueness for administrator logins.
Index("uq_admin_users_login_lower", func.lower(AdminUser.login), unique=True)


class AccessGrant(Base):
    __tablename__ = "access_grants"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    granted_by_admin_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_access_grants_user",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["granted_by_admin_id"],
            ["admin_users.id"],
            name="fk_access_grants_admin",
            ondelete="SET NULL",
        ),
        UniqueConstraint("user_id", "id", name="uq_access_grants_user_id_id"),
        Index(
            "ix_access_grants_user_scope_ends",
            "user_id",
            "scope",
            "ends_at",
        ),
        Index("ix_access_grants_revoked_at", "revoked_at"),
    )


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    admin_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(Text, nullable=False)
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    request_id: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=_JSON_OBJECT_DEFAULT
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["admin_user_id"],
            ["admin_users.id"],
            name="fk_admin_audit_logs_admin",
            ondelete="SET NULL",
        ),
        ForeignKeyConstraint(
            ["target_user_id"],
            ["users.id"],
            name="fk_admin_audit_logs_target_user",
            ondelete="SET NULL",
        ),
        Index("ix_admin_audit_logs_created_at", "created_at"),
        Index(
            "ix_admin_audit_logs_target_created",
            "target_user_id",
            "created_at",
        ),
    )


class ProcessingEvent(Base):
    __tablename__ = "processing_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    telegram_update_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    business_connection_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "business_connection_id"],
            ["business_connections.user_id", "business_connections.id"],
            name="fk_processing_events_connection",
            ondelete="SET NULL (business_connection_id)",
        ),
        UniqueConstraint("telegram_update_id", name="uq_processing_events_telegram_update_id"),
        UniqueConstraint("user_id", "id", name="uq_processing_events_user_id_id"),
        CheckConstraint("attempts >= 0", name="ck_processing_events_attempts_non_negative"),
        Index("ix_processing_events_status_received", "status", "received_at"),
    )


class DailyMessageUsage(Base):
    __tablename__ = "daily_message_usage"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    usage_date: Mapped[date] = mapped_column(Date, nullable=False)
    subscription_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    counted_messages: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=sa_text("0")
    )
    daily_limit: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("20"))
    limit_reached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_daily_message_usage_user",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "subscription_id"],
            ["subscriptions.user_id", "subscriptions.id"],
            name="fk_daily_message_usage_subscription",
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "usage_date", name="uq_daily_message_usage_user_date"),
        CheckConstraint(
            "counted_messages >= 0",
            name="ck_daily_message_usage_counted_non_negative",
        ),
        CheckConstraint(
            "counted_messages <= daily_limit",
            name="ck_daily_message_usage_counted_within_limit",
        ),
        Index("ix_daily_message_usage_user_date", "user_id", "usage_date"),
    )


class MessageQuotaEntry(Base):
    __tablename__ = "message_quota_entries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    subscription_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    business_connection_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    telegram_chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    telegram_message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    usage_date: Mapped[date] = mapped_column(Date, nullable=False)
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_message_quota_entries_user",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "subscription_id"],
            ["subscriptions.user_id", "subscriptions.id"],
            name="fk_message_quota_entries_subscription",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "business_connection_id"],
            ["business_connections.user_id", "business_connections.id"],
            name="fk_message_quota_entries_connection",
            ondelete="CASCADE",
        ),
        # Quota entries have their own retention and a mandatory event link;
        # NO ACTION prevents losing accounting rows together with the event.
        ForeignKeyConstraint(
            ["user_id", "event_id"],
            ["processing_events.user_id", "processing_events.id"],
            name="fk_message_quota_entries_event",
        ),
        UniqueConstraint(
            "user_id",
            "telegram_chat_id",
            "telegram_message_id",
            name="uq_message_quota_entries_user_chat_message",
        ),
        CheckConstraint(
            "outcome IN ('counted', 'skipped_limit')",
            name="ck_message_quota_entries_outcome",
        ),
        Index("ix_message_quota_entries_user_date", "user_id", "usage_date"),
        Index("ix_message_quota_entries_user_saved", "user_id", "saved_at"),
    )
