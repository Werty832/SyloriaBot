from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from syloria.database.models import User
from syloria.database.session import Database


async def test_database_ping(database: Database) -> None:
    await database.ping()


async def test_session_can_execute_query(database: Database) -> None:
    async with database.session() as session:
        result = await session.execute(text("SELECT 1"))
        assert result.scalar_one() == 1


async def test_transaction_rolls_back_on_error(database: Database) -> None:
    user_id = uuid.uuid4()
    telegram_user_id = random.randint(1_000_000_000, 9_000_000_000)

    with pytest.raises(RuntimeError):
        async with database.transaction() as session:
            session.add(
                User(
                    id=user_id,
                    telegram_user_id=telegram_user_id,
                    created_at=datetime.now(UTC),
                )
            )
            raise RuntimeError("rollback")

    async with database.session() as session:
        assert await session.get(User, user_id) is None
