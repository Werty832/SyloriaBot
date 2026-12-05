"""Storage abstraction and object-key helpers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from syloria.core.exceptions import StoragePathError

_RESERVED_PARTS = {"", ".", ".."}


@dataclass(frozen=True, slots=True)
class StoredObject:
    """Metadata returned after a successful save."""

    object_key: str
    size: int


def build_object_key(*parts: str) -> str:
    """Build a safe relative object key from path parts.

    Each part must be a single path segment. Separators, parent references and
    empty segments are rejected so a caller cannot escape the storage root.
    """

    cleaned: list[str] = []
    for part in parts:
        if not part or part in _RESERVED_PARTS:
            raise StoragePathError("Object key parts must be non-empty path segments.")
        if "/" in part or "\\" in part:
            raise StoragePathError("Object key parts must not contain path separators.")
        if part in {".", ".."}:
            raise StoragePathError("Object key parts must not contain '.' or '..'.")
        cleaned.append(part)
    if not cleaned:
        raise StoragePathError("Object key must not be empty.")
    return "/".join(cleaned)


class Storage(ABC):
    """Asynchronous storage interface.

    Implementations must isolate objects, reject unsafe keys and never execute
    stored files.
    """

    @abstractmethod
    async def ensure_ready(self) -> None:
        """Prepare the storage backend for use."""

    @abstractmethod
    async def save(self, object_key: str, data: bytes) -> StoredObject:
        """Atomically store *data* under *object_key*."""

    @abstractmethod
    async def read(self, object_key: str) -> bytes:
        """Read the full object content."""

    @abstractmethod
    async def delete(self, object_key: str) -> bool:
        """Delete an object. Return ``False`` when it did not exist."""

    @abstractmethod
    async def exists(self, object_key: str) -> bool:
        """Return whether the object exists."""

    @abstractmethod
    async def size(self, object_key: str) -> int:
        """Return the object size in bytes."""
