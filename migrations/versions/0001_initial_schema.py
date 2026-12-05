"""Initial Syloria schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05

The migration mirrors ``docs/database.md``. It intentionally contains no
business logic and no secrets.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", UUID, nullable=False),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("blocked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("telegram_user_id", name="uq_users_telegram_user_id"),
    )
    op.create_index("ix_users_created_at", "users", ["created_at"])

    op.create_table(
        "business_connections",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("telegram_connection_id", sa.Text(), nullable=False),
        sa.Column(
            "is_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "rights",
            JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_business_connections"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_business_connections_user",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_business_connections_user_id_id"),
        sa.UniqueConstraint(
            "telegram_connection_id",
            name="uq_business_connections_telegram_connection_id",
        ),
    )
    op.create_index(
        "ix_business_connections_user_enabled",
        "business_connections",
        ["user_id", "is_enabled"],
    )

    op.create_table(
        "chats",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("business_connection_id", UUID, nullable=False),
        sa.Column("telegram_chat_id", sa.BigInteger(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("username", sa.Text(), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_chats"),
        sa.ForeignKeyConstraint(
            ["user_id", "business_connection_id"],
            ["business_connections.user_id", "business_connections.id"],
            name="fk_chats_connection",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_chats_user_id_id"),
        sa.UniqueConstraint(
            "user_id",
            "business_connection_id",
            "telegram_chat_id",
            name="uq_chats_user_connection_chat",
        ),
    )
    op.create_index(
        "ix_chats_user_telegram_chat",
        "chats",
        ["user_id", "telegram_chat_id"],
    )

    op.create_table(
        "messages",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("chat_id", UUID, nullable=False),
        sa.Column("telegram_message_id", sa.BigInteger(), nullable=False),
        sa.Column("date", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "sender",
            JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("caption", sa.Text(), nullable=True),
        sa.Column(
            "entities",
            JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "payload",
            JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "is_deleted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_messages"),
        sa.ForeignKeyConstraint(
            ["user_id", "chat_id"],
            ["chats.user_id", "chats.id"],
            name="fk_messages_chat",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_messages_user_id_id"),
        sa.UniqueConstraint(
            "user_id",
            "chat_id",
            "telegram_message_id",
            name="uq_messages_user_chat_telegram_message",
        ),
    )
    op.execute("CREATE INDEX ix_messages_user_chat_date ON messages (user_id, chat_id, date DESC)")

    op.create_table(
        "admin_users",
        sa.Column("id", UUID, nullable=False),
        sa.Column("login", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_admin_users"),
    )
    op.create_index("ix_admin_users_created_at", "admin_users", ["created_at"])
    op.execute("CREATE UNIQUE INDEX uq_admin_users_login_lower ON admin_users (lower(login))")

    op.create_table(
        "processing_events",
        sa.Column("id", UUID, nullable=False),
        sa.Column("telegram_update_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", UUID, nullable=True),
        sa.Column("business_connection_id", UUID, nullable=True),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_processing_events"),
        sa.ForeignKeyConstraint(
            ["user_id", "business_connection_id"],
            ["business_connections.user_id", "business_connections.id"],
            name="fk_processing_events_connection",
            ondelete="SET NULL (business_connection_id)",
        ),
        sa.UniqueConstraint(
            "telegram_update_id",
            name="uq_processing_events_telegram_update_id",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_processing_events_user_id_id"),
        sa.CheckConstraint(
            "attempts >= 0",
            name="ck_processing_events_attempts_non_negative",
        ),
    )
    op.create_index(
        "ix_processing_events_status_received",
        "processing_events",
        ["status", "received_at"],
    )

    op.create_table(
        "message_versions",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("message_id", UUID, nullable=True),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_event_id", UUID, nullable=True),
        sa.Column(
            "snapshot",
            JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_message_versions"),
        sa.ForeignKeyConstraint(
            ["user_id", "message_id"],
            ["messages.user_id", "messages.id"],
            name="fk_message_versions_message",
            ondelete="SET NULL (message_id)",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "source_event_id"],
            ["processing_events.user_id", "processing_events.id"],
            name="fk_message_versions_source_event",
            ondelete="SET NULL (source_event_id)",
        ),
        sa.UniqueConstraint(
            "user_id",
            "message_id",
            "version_no",
            name="uq_message_versions_message_version",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_message_versions_user_id_id"),
        sa.CheckConstraint(
            "version_no > 0",
            name="ck_message_versions_version_no_positive",
        ),
    )
    op.create_index(
        "ix_message_versions_user_saved",
        "message_versions",
        ["user_id", "saved_at"],
    )
    op.create_index(
        "ix_message_versions_user_message_saved",
        "message_versions",
        ["user_id", "message_id", "saved_at"],
    )

    op.create_table(
        "message_attachments",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("message_version_id", UUID, nullable=True),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("telegram_file_id", sa.Text(), nullable=True),
        sa.Column("telegram_file_unique_id", sa.Text(), nullable=True),
        sa.Column("object_key", sa.Text(), nullable=True),
        sa.Column("mime_type", sa.Text(), nullable=True),
        sa.Column("file_size", sa.BigInteger(), nullable=True),
        sa.Column(
            "download_status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "metadata",
            JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_message_attachments"),
        sa.ForeignKeyConstraint(
            ["user_id", "message_version_id"],
            ["message_versions.user_id", "message_versions.id"],
            name="fk_message_attachments_version",
            ondelete="SET NULL (message_version_id)",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_message_attachments_user_id_id"),
    )
    op.create_index(
        "ix_message_attachments_user_saved",
        "message_attachments",
        ["user_id", "saved_at"],
    )
    op.create_index(
        "ix_message_attachments_user_version",
        "message_attachments",
        ["user_id", "message_version_id"],
    )
    op.create_index(
        "ix_message_attachments_file_unique_id",
        "message_attachments",
        ["telegram_file_unique_id"],
    )

    op.create_table(
        "deleted_messages",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("business_connection_id", UUID, nullable=False),
        sa.Column("chat_id", UUID, nullable=True),
        sa.Column("telegram_chat_id", sa.BigInteger(), nullable=False),
        sa.Column("telegram_message_id", sa.BigInteger(), nullable=False),
        sa.Column("event_id", UUID, nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("matched_message_id", UUID, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_deleted_messages"),
        sa.ForeignKeyConstraint(
            ["user_id", "business_connection_id"],
            ["business_connections.user_id", "business_connections.id"],
            name="fk_deleted_messages_connection",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "chat_id"],
            ["chats.user_id", "chats.id"],
            name="fk_deleted_messages_chat",
            ondelete="SET NULL (chat_id)",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "event_id"],
            ["processing_events.user_id", "processing_events.id"],
            name="fk_deleted_messages_event",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "matched_message_id"],
            ["messages.user_id", "messages.id"],
            name="fk_deleted_messages_matched_message",
            ondelete="SET NULL (matched_message_id)",
        ),
        sa.UniqueConstraint(
            "user_id",
            "event_id",
            "telegram_message_id",
            name="uq_deleted_messages_user_event_message",
        ),
    )
    op.create_index(
        "ix_deleted_messages_user_saved",
        "deleted_messages",
        ["user_id", "saved_at"],
    )
    op.create_index(
        "ix_deleted_messages_user_chat_message",
        "deleted_messages",
        ["user_id", "telegram_chat_id", "telegram_message_id"],
    )

    op.create_table(
        "subscriptions",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("plan", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider", sa.Text(), nullable=True),
        sa.Column("provider_reference", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_subscriptions"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_subscriptions_user",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_subscriptions_user_id_id"),
    )
    op.create_index(
        "ix_subscriptions_user_status_ends",
        "subscriptions",
        ["user_id", "status", "ends_at"],
    )
    op.create_index(
        "uq_subscriptions_trial_user",
        "subscriptions",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("plan = 'trial'"),
    )
    op.create_index(
        "uq_subscriptions_provider_reference",
        "subscriptions",
        ["provider", "provider_reference"],
        unique=True,
        postgresql_where=sa.text("provider_reference IS NOT NULL AND provider_reference <> ''"),
    )

    op.create_table(
        "access_grants",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("granted_by_admin_id", UUID, nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_access_grants"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_access_grants_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["granted_by_admin_id"],
            ["admin_users.id"],
            name="fk_access_grants_admin",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_access_grants_user_id_id"),
    )
    op.create_index(
        "ix_access_grants_user_scope_ends",
        "access_grants",
        ["user_id", "scope", "ends_at"],
    )
    op.create_index(
        "ix_access_grants_revoked_at",
        "access_grants",
        ["revoked_at"],
    )

    op.create_table(
        "admin_audit_logs",
        sa.Column("id", UUID, nullable=False),
        sa.Column("admin_user_id", UUID, nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("target_user_id", UUID, nullable=True),
        sa.Column("request_id", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "details",
            JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_admin_audit_logs"),
        sa.ForeignKeyConstraint(
            ["admin_user_id"],
            ["admin_users.id"],
            name="fk_admin_audit_logs_admin",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["target_user_id"],
            ["users.id"],
            name="fk_admin_audit_logs_target_user",
            ondelete="SET NULL",
        ),
    )
    op.create_index(
        "ix_admin_audit_logs_created_at",
        "admin_audit_logs",
        ["created_at"],
    )
    op.create_index(
        "ix_admin_audit_logs_target_created",
        "admin_audit_logs",
        ["target_user_id", "created_at"],
    )

    op.create_table(
        "daily_message_usage",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("subscription_id", UUID, nullable=False),
        sa.Column(
            "counted_messages",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "daily_limit",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("20"),
        ),
        sa.Column("limit_reached_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_daily_message_usage"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_daily_message_usage_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "subscription_id"],
            ["subscriptions.user_id", "subscriptions.id"],
            name="fk_daily_message_usage_subscription",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("user_id", "usage_date", name="uq_daily_message_usage_user_date"),
        sa.CheckConstraint(
            "counted_messages >= 0",
            name="ck_daily_message_usage_counted_non_negative",
        ),
        sa.CheckConstraint(
            "counted_messages <= daily_limit",
            name="ck_daily_message_usage_counted_within_limit",
        ),
    )
    op.create_index(
        "ix_daily_message_usage_user_date",
        "daily_message_usage",
        ["user_id", "usage_date"],
    )

    op.create_table(
        "message_quota_entries",
        sa.Column("id", UUID, nullable=False),
        sa.Column("user_id", UUID, nullable=False),
        sa.Column("subscription_id", UUID, nullable=False),
        sa.Column("business_connection_id", UUID, nullable=False),
        sa.Column("telegram_chat_id", sa.BigInteger(), nullable=False),
        sa.Column("telegram_message_id", sa.BigInteger(), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("event_id", UUID, nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_message_quota_entries"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_message_quota_entries_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "subscription_id"],
            ["subscriptions.user_id", "subscriptions.id"],
            name="fk_message_quota_entries_subscription",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "business_connection_id"],
            ["business_connections.user_id", "business_connections.id"],
            name="fk_message_quota_entries_connection",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "event_id"],
            ["processing_events.user_id", "processing_events.id"],
            name="fk_message_quota_entries_event",
        ),
        sa.UniqueConstraint(
            "user_id",
            "telegram_chat_id",
            "telegram_message_id",
            name="uq_message_quota_entries_user_chat_message",
        ),
        sa.CheckConstraint(
            "outcome IN ('counted', 'skipped_limit')",
            name="ck_message_quota_entries_outcome",
        ),
    )
    op.create_index(
        "ix_message_quota_entries_user_date",
        "message_quota_entries",
        ["user_id", "usage_date"],
    )
    op.create_index(
        "ix_message_quota_entries_user_saved",
        "message_quota_entries",
        ["user_id", "saved_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_message_quota_entries_user_saved",
        table_name="message_quota_entries",
    )
    op.drop_index(
        "ix_message_quota_entries_user_date",
        table_name="message_quota_entries",
    )
    op.drop_table("message_quota_entries")

    op.drop_index(
        "ix_daily_message_usage_user_date",
        table_name="daily_message_usage",
    )
    op.drop_table("daily_message_usage")

    op.drop_index(
        "ix_admin_audit_logs_target_created",
        table_name="admin_audit_logs",
    )
    op.drop_index(
        "ix_admin_audit_logs_created_at",
        table_name="admin_audit_logs",
    )
    op.drop_table("admin_audit_logs")

    op.drop_index(
        "ix_access_grants_revoked_at",
        table_name="access_grants",
    )
    op.drop_index(
        "ix_access_grants_user_scope_ends",
        table_name="access_grants",
    )
    op.drop_table("access_grants")

    op.drop_index(
        "uq_subscriptions_provider_reference",
        table_name="subscriptions",
    )
    op.drop_index(
        "uq_subscriptions_trial_user",
        table_name="subscriptions",
    )
    op.drop_index(
        "ix_subscriptions_user_status_ends",
        table_name="subscriptions",
    )
    op.drop_table("subscriptions")

    op.drop_index(
        "ix_deleted_messages_user_chat_message",
        table_name="deleted_messages",
    )
    op.drop_index(
        "ix_deleted_messages_user_saved",
        table_name="deleted_messages",
    )
    op.drop_table("deleted_messages")

    op.drop_index(
        "ix_message_attachments_file_unique_id",
        table_name="message_attachments",
    )
    op.drop_index(
        "ix_message_attachments_user_version",
        table_name="message_attachments",
    )
    op.drop_index(
        "ix_message_attachments_user_saved",
        table_name="message_attachments",
    )
    op.drop_table("message_attachments")

    op.drop_index(
        "ix_message_versions_user_message_saved",
        table_name="message_versions",
    )
    op.drop_index(
        "ix_message_versions_user_saved",
        table_name="message_versions",
    )
    op.drop_table("message_versions")

    op.drop_index(
        "ix_processing_events_status_received",
        table_name="processing_events",
    )
    op.drop_table("processing_events")

    op.execute("DROP INDEX uq_admin_users_login_lower")
    op.drop_index("ix_admin_users_created_at", table_name="admin_users")
    op.drop_table("admin_users")

    op.execute("DROP INDEX ix_messages_user_chat_date")
    op.drop_table("messages")

    op.drop_index(
        "ix_chats_user_telegram_chat",
        table_name="chats",
    )
    op.drop_table("chats")

    op.drop_index(
        "ix_business_connections_user_enabled",
        table_name="business_connections",
    )
    op.drop_table("business_connections")

    op.drop_index("ix_users_created_at", table_name="users")
    op.drop_table("users")
