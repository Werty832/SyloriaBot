from __future__ import annotations

from pathlib import Path

import pytest

from syloria.core.exceptions import StorageObjectNotFound, StoragePathError
from syloria.storage.base import build_object_key
from syloria.storage.local import LocalStorage


def test_build_object_key() -> None:
    assert build_object_key("users", "u1", "file.bin") == "users/u1/file.bin"


@pytest.mark.parametrize("bad_part", ["", ".", "..", "a/b", "a\\b"])
def test_build_object_key_rejects_unsafe_parts(bad_part: str) -> None:
    with pytest.raises(StoragePathError):
        build_object_key("users", bad_part, "file.bin")


async def test_save_read_size_exists_delete(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "store")
    await storage.ensure_ready()

    stored = await storage.save("users/u1/file.bin", b"hello")
    assert stored.size == 5
    assert await storage.exists("users/u1/file.bin")
    assert await storage.size("users/u1/file.bin") == 5
    assert await storage.read("users/u1/file.bin") == b"hello"

    assert await storage.delete("users/u1/file.bin") is True
    assert await storage.delete("users/u1/file.bin") is False
    assert not await storage.exists("users/u1/file.bin")

    with pytest.raises(StorageObjectNotFound):
        await storage.read("users/u1/file.bin")


async def test_atomic_overwrite_leaves_no_temporary_files(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "store")
    await storage.ensure_ready()

    await storage.save("users/u1/file.bin", b"one")
    await storage.save("users/u1/file.bin", b"two")

    assert await storage.read("users/u1/file.bin") == b"two"
    files = [entry.name for entry in (tmp_path / "store" / "users" / "u1").iterdir()]
    assert files == ["file.bin"]


@pytest.mark.parametrize(
    "bad_key",
    [
        "",
        "../evil.bin",
        "a/../../evil.bin",
        "/etc/passwd",
        "C:\\Windows\\win.ini",
        "..\\evil.bin",
        "a//b.bin",
    ],
)
async def test_path_traversal_is_rejected(tmp_path: Path, bad_key: str) -> None:
    storage = LocalStorage(tmp_path / "store")
    await storage.ensure_ready()

    with pytest.raises(StoragePathError):
        await storage.save(bad_key, b"payload")
