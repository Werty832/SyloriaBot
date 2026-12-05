"""Repository foundations.

Repositories never accept a user id from an untrusted request parameter. A
tenant-scoped repository receives ``user_id`` from the verified application
context and must include it in every query.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession


class BaseRepository:
    """Base repository bound to one database session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @property
    def session(self) -> AsyncSession:
        return self._session


class TenantRepository(BaseRepository):
    """Repository that always operates within one verified tenant."""

    def __init__(self, session: AsyncSession, user_id: uuid.UUID) -> None:
        if not isinstance(user_id, uuid.UUID):
            raise TypeError("user_id must be a UUID from a verified context.")
        super().__init__(session)
        self._user_id = user_id

    @property
    def user_id(self) -> uuid.UUID:
        return self._user_id
