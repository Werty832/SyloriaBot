"""Tenant-scoped repositories."""

from syloria.repositories.archive import (
    BusinessConnectionRepository,
    ChatRepository,
    MessageAttachmentRepository,
    MessageRepository,
    MessageVersionRepository,
    UserRepository,
)
from syloria.repositories.base import BaseRepository, TenantRepository
from syloria.repositories.deletions import DeletedMessageRepository
from syloria.repositories.processing_events import ProcessingEventRepository

__all__ = [
    "BaseRepository",
    "BusinessConnectionRepository",
    "ChatRepository",
    "DeletedMessageRepository",
    "MessageAttachmentRepository",
    "MessageRepository",
    "MessageVersionRepository",
    "ProcessingEventRepository",
    "TenantRepository",
    "UserRepository",
]
