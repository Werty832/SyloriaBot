"""Local filesystem storage implementation."""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
from contextlib import suppress
from pathlib import Path

from syloria.core.exceptions import StorageObjectNotFound, StoragePathError
from syloria.storage.base import Storage, StoredObject

_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class LocalStorage(Storage):
    """Store files under a dedicated root directory.

    Keys are always relative. The resolved target must remain inside the root,
    which also protects against symlink escapes and path traversal.
    """

    def __init__(self, root: Path) -> None:
        self._root = root.expanduser().resolve()

    @property
    def root(self) -> Path:
        return self._root

    def _resolve(self, object_key: str) -> Path:
        key = object_key.replace("\\", "/")
        if not key or key.startswith("/") or _DRIVE_RE.match(key):
            raise StoragePathError("Object key must be a relative path.")
        parts = key.split("/")
        if any(part in {"", ".", ".."} for part in parts):
            raise StoragePathError("Object key must not contain empty or parent segments.")

        target = (self._root / key).resolve()
        if target == self._root or self._root not in target.parents:
            raise StoragePathError("Object key escapes the storage root.")
        return target

    async def ensure_ready(self) -> None:
        await asyncio.to_thread(self._root.mkdir, parents=True, exist_ok=True)

    async def save(self, object_key: str, data: bytes) -> StoredObject:
        target = self._resolve(object_key)
        await asyncio.to_thread(self._atomic_write, target, data)
        return StoredObject(object_key=object_key, size=len(data))

    def _atomic_write(self, target: Path, data: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".syloria-", suffix=".tmp", dir=target.parent
        )
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, target)
        except BaseException:
            with suppress(OSError):
                os.unlink(temporary_name)
            raise

    async def read(self, object_key: str) -> bytes:
        target = self._resolve(object_key)
        try:
            return await asyncio.to_thread(target.read_bytes)
        except FileNotFoundError as exc:
            raise StorageObjectNotFound() from exc

    async def delete(self, object_key: str) -> bool:
        target = self._resolve(object_key)

        def _delete() -> bool:
            try:
                target.unlink()
            except FileNotFoundError:
                return False
            return True

        return await asyncio.to_thread(_delete)

    async def exists(self, object_key: str) -> bool:
        target = self._resolve(object_key)
        return await asyncio.to_thread(target.is_file)

    async def size(self, object_key: str) -> int:
        target = self._resolve(object_key)
        try:
            stat = await asyncio.to_thread(target.stat)
        except FileNotFoundError as exc:
            raise StorageObjectNotFound() from exc
        return stat.st_size
