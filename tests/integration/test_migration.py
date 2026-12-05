from __future__ import annotations

from sqlalchemy import text

from syloria.database.session import Database

EXPECTED_TABLES = {
    "users",
    "business_connections",
    "chats",
    "messages",
    "message_versions",
    "message_attachments",
    "deleted_messages",
    "subscriptions",
    "access_grants",
    "admin_users",
    "admin_audit_logs",
    "processing_events",
    "daily_message_usage",
    "message_quota_entries",
}


async def test_initial_migration_creates_all_tables(database: Database) -> None:
    async with database.engine.connect() as connection:
        result = await connection.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        )
        tables = {row[0] for row in result}
    assert tables >= EXPECTED_TABLES


async def test_alembic_version_is_initial_revision(database: Database) -> None:
    async with database.engine.connect() as connection:
        result = await connection.execute(text("SELECT version_num FROM alembic_version"))
        version = result.scalar_one()
    assert version == "0001_initial_schema"
