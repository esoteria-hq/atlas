"""ReadMessageFile reads `.zip` listings in-memory without a cloud computer."""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import zipfile
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import message_files
from atlas.store.db import connect
from atlas.tools import message_files as message_file_tools
from atlas.tools.registry import ToolContext
from atlas.tools.untrusted import FROM_OTHERS


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as db:
        yield db


def _zip_bytes(entries: list[tuple[str, bytes | None]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            if data is None:
                archive.writestr(zipfile.ZipInfo(name), b"")
            else:
                archive.writestr(name, data)
    return buf.getvalue()


def _store_file(
    db: sqlite3.Connection,
    name: str,
    content: bytes,
    media_type: str = "application/zip",
    session_id: str = "s-zip",
) -> message_files.MessageFile:
    started = message_files.start(db, session_id, name, media_type, len(content), now=0)
    message_files.write(db, started.id, 0, content)
    return message_files.finish(db, started.id, hashlib.sha256(content).hexdigest())


def _context(db: sqlite3.Connection, session_id: str = "s-zip") -> ToolContext:
    return ToolContext(session_id, MemoryStore(), db)


@pytest.mark.anyio
async def test_read_message_file_lists_zip_without_cloud_computer(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(message_file_tools, "cloud_computer_configured", lambda: False)
    content = _zip_bytes([("src/", None), ("src/app.py", b"print('hi')\n"), ("README.md", b"# Hi")])
    stored = _store_file(database, "project.zip", content, "application/zip")

    assert message_file_tools.reads_itself(stored) is True
    raw = await message_file_tools.message_file_read({"file_id": stored.id}, _context(database))
    result = json.loads(raw)

    assert "error" not in result
    assert result["name"] == "project.zip"
    assert result["note"] == FROM_OTHERS
    assert "3 entries" in result["text"]
    assert "src/ [folder]" in result["text"]
    assert "src/app.py (12 bytes)" in result["text"]
    assert "README.md (4 bytes)" in result["text"]
    assert "16 bytes uncompressed" in result["text"]


@pytest.mark.anyio
async def test_read_message_file_handles_x_zip_compressed_mime_without_extension(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(message_file_tools, "cloud_computer_configured", lambda: False)
    content = _zip_bytes([("notes.txt", b"hello")])
    stored = _store_file(database, "download", content, "application/x-zip-compressed")

    assert message_file_tools.reads_itself(stored) is True
    raw = await message_file_tools.message_file_read({"file_id": stored.id}, _context(database))
    result = json.loads(raw)

    assert "error" not in result
    assert result["note"] == FROM_OTHERS
    assert "notes.txt (5 bytes)" in result["text"]


@pytest.mark.anyio
async def test_read_message_file_handles_empty_corrupt_and_large_zips(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(message_file_tools, "cloud_computer_configured", lambda: False)
    ctx = _context(database)

    empty = _store_file(database, "empty.zip", _zip_bytes([]))
    empty_res = json.loads(await message_file_tools.message_file_read({"file_id": empty.id}, ctx))
    assert "error" not in empty_res
    assert empty_res["note"] == FROM_OTHERS
    assert "0 entries" in empty_res["text"]

    corrupt = _store_file(database, "broken.zip", b"not actually a zip archive")
    corrupt_res = json.loads(
        await message_file_tools.message_file_read({"file_id": corrupt.id}, ctx)
    )
    assert "error" in corrupt_res
    assert "broken.zip" in corrupt_res["error"]

    large = _store_file(
        database, "many.zip", _zip_bytes([(f"f{i:03d}.txt", b"ab") for i in range(225)])
    )
    large_res = json.loads(await message_file_tools.message_file_read({"file_id": large.id}, ctx))
    assert "error" not in large_res
    assert "225 entries" in large_res["text"]
    assert "450 bytes uncompressed" in large_res["text"]
    assert "... and 25 more entries" in large_res["text"]
    assert "f200.txt" not in large_res["text"]


def test_cant_read_no_longer_lists_unzip_as_requiring_cloud_computer() -> None:
    wording = message_file_tools.cant_read("model.blend", cloud_computer=True)
    assert "unzip" not in wording.lower()
    assert "CopyToCloudComputer" in wording
