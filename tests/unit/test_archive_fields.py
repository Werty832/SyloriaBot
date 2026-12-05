"""Unit tests for message field extraction and attachment preparation."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from aiogram.types import Message

from syloria.services.archive import (
    MAX_DOWNLOAD_BYTES,
    ArchiveService,
    AttachmentSpec,
    build_message_fields,
    build_snapshot,
    detect_content_type,
    extract_attachment_specs,
)
from syloria.storage.local import LocalStorage


def _message(**overrides: object) -> Message:
    payload: dict[str, object] = {
        "message_id": 42,
        "date": datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        "chat": {"id": 555, "type": "private", "first_name": "Peer"},
        "from": {"id": 777, "is_bot": False, "first_name": "Sender"},
        "business_connection_id": "conn-1",
    }
    payload.update(overrides)
    return Message.model_validate(payload)


def test_detect_content_type_text() -> None:
    assert detect_content_type(_message(text="hello")) == "text"


def test_detect_content_type_photo() -> None:
    message = _message(
        photo=[
            {"file_id": "s", "file_unique_id": "u1", "width": 90, "height": 90},
            {"file_id": "l", "file_unique_id": "u2", "width": 800, "height": 800},
        ],
        caption="pic",
    )
    assert detect_content_type(message) == "photo"


def test_detect_content_type_service() -> None:
    message = _message(new_chat_members=[{"id": 1, "is_bot": False, "first_name": "A"}])
    assert detect_content_type(message) == "service"


def test_detect_content_type_unsupported() -> None:
    # A message carrying only unrecognised optional content.
    message = _message(unknown_future_field={"x": 1})
    assert detect_content_type(message) == "unsupported"


def test_extract_attachment_specs_photo_uses_largest() -> None:
    message = _message(
        photo=[
            {"file_id": "small", "file_unique_id": "u-small", "width": 90, "height": 90},
            {
                "file_id": "large",
                "file_unique_id": "u-large",
                "width": 800,
                "height": 800,
                "file_size": 12345,
            },
        ]
    )
    specs = extract_attachment_specs(message)
    assert len(specs) == 1
    assert specs[0].file_id == "large"
    assert specs[0].file_unique_id == "u-large"
    assert specs[0].file_size == 12345
    assert specs[0].kind == "photo"


def test_extract_attachment_specs_document_metadata() -> None:
    message = _message(
        document={
            "file_id": "doc-1",
            "file_unique_id": "doc-u1",
            "file_name": "report.pdf",
            "mime_type": "application/pdf",
            "file_size": 2048,
        }
    )
    specs = extract_attachment_specs(message)
    assert len(specs) == 1
    spec = specs[0]
    assert spec.kind == "document"
    assert spec.mime_type == "application/pdf"
    assert spec.extra["file_name"] == "report.pdf"


def test_message_fields_forward_and_media_group() -> None:
    message = _message(
        text="fwd",
        media_group_id="album-1",
        forward_origin={
            "type": "user",
            "sender_user": {"id": 999, "is_bot": False, "first_name": "Orig"},
            "date": 1700000000,
        },
    )
    fields = build_message_fields(message)
    assert fields["payload"]["media_group_id"] == "album-1"
    assert fields["payload"]["forward_origin"]["type"] == "user"
    assert fields["payload"]["business_connection_id"] == "conn-1"
    assert "raw" not in fields["payload"]


def test_message_fields_unsupported_keeps_raw_dump() -> None:
    message = _message()
    # Force unsupported by removing recognised content: build manually.
    message = Message.model_validate(
        {
            "message_id": 43,
            "date": datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
            "chat": {"id": 555, "type": "private", "first_name": "Peer"},
            "business_connection_id": "conn-1",
        }
    )
    fields = build_message_fields(message)
    assert fields["content_type"] == "unsupported"
    assert "raw" in fields["payload"]
    assert fields["payload"]["raw"]["message_id"] == 43


def test_snapshot_is_stable_for_identical_input() -> None:
    message = _message(text="same", media_group_id="g1")
    specs = extract_attachment_specs(message)
    assert build_snapshot(message, specs) == build_snapshot(message, specs)


class _FakeBot:
    """Duck-typed Bot for the download path."""

    def __init__(self, *, file_size: int | None, data: bytes, get_file_fails=False):
        self._file_size = file_size
        self._data = data
        self._get_file_fails = get_file_fails
        self.get_file_calls = 0

    async def get_file(self, file_id: str, request_timeout: int | None = None):
        self.get_file_calls += 1
        if self._get_file_fails:
            raise RuntimeError("telegram error")
        return SimpleNamespace(file_size=self._file_size, file_path="files/x.bin")

    async def download(self, file, timeout: int = 30):
        return io.BytesIO(self._data)


def _spec(file_size: int | None = None) -> AttachmentSpec:
    return AttachmentSpec(
        kind="document",
        file_id="fid",
        file_unique_id="fuid",
        mime_type="application/pdf",
        file_size=file_size,
        extra={},
    )


async def test_prepare_attachment_stores_small_file(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "store")
    await storage.ensure_ready()
    service = ArchiveService(database=None, storage=storage)  # type: ignore[arg-type]
    bot = _FakeBot(file_size=5, data=b"hello")

    prepared = await service._prepare_attachments(
        bot=bot, specs=[_spec(file_size=5)], user_id=uuid.uuid4()
    )

    assert prepared[0].download_status == "stored"
    assert prepared[0].object_key is not None
    assert await storage.read(prepared[0].object_key) == b"hello"
    assert prepared[0].file_size == 5


async def test_prepare_attachment_too_large_by_declared_size(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "store")
    await storage.ensure_ready()
    service = ArchiveService(database=None, storage=storage)  # type: ignore[arg-type]
    bot = _FakeBot(file_size=MAX_DOWNLOAD_BYTES + 1, data=b"x" * 10)

    prepared = await service._prepare_attachments(
        bot=bot, specs=[_spec(file_size=MAX_DOWNLOAD_BYTES + 1)], user_id=uuid.uuid4()
    )

    assert prepared[0].download_status == "unavailable_too_large"
    assert prepared[0].object_key is None
    # Declared oversize short-circuits before any Telegram call.
    assert bot.get_file_calls == 0


async def test_prepare_attachment_too_large_by_telegram_metadata(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "store")
    await storage.ensure_ready()
    service = ArchiveService(database=None, storage=storage)  # type: ignore[arg-type]
    bot = _FakeBot(file_size=MAX_DOWNLOAD_BYTES + 1, data=b"x")

    prepared = await service._prepare_attachments(
        bot=bot, specs=[_spec(file_size=None)], user_id=uuid.uuid4()
    )

    assert prepared[0].download_status == "unavailable_too_large"
    assert bot.get_file_calls == 1


async def test_prepare_attachment_failed_download(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "store")
    await storage.ensure_ready()
    service = ArchiveService(database=None, storage=storage)  # type: ignore[arg-type]
    bot = _FakeBot(file_size=None, data=b"", get_file_fails=True)

    prepared = await service._prepare_attachments(bot=bot, specs=[_spec()], user_id=uuid.uuid4())

    assert prepared[0].download_status == "failed"
    assert prepared[0].object_key is None
