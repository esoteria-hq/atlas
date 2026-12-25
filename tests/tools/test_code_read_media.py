"""Tests for image and PDF reading support in `CodeRead` and `code_local_exec.read_file`."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

import atlas.tools
from atlas.devices.devices import Answered
from atlas.memory.store import MemoryStore
from atlas.pictures import Picture
from atlas.store import code_sessions, sessions
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.tools import code_local_exec
from atlas.tools.code_tools import code_read
from atlas.tools.tool_context import JsonObject, ServiceContext, ToolContext

assert atlas.tools


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _bind_session(
    db: sqlite3.Connection,
    workspace: Path,
    *,
    session_id: str = "s-media",
    device_id: str | None = None,
) -> None:
    if sessions.find_session(db, session_id) is None:
        sessions.create_session(
            db,
            session_id,
            source="chat",
            model="test-model",
            now=1_700_000_000.0,
            surface="code",
        )
    code_sessions.upsert(
        db,
        CodeSession(
            session_id=session_id,
            workspace_root=str(workspace),
            device_id=device_id,
            approval_mode="auto",
            updated_at=1_700_000_000.0,
        ),
    )


def _ctx(
    db: sqlite3.Connection,
    *,
    session_id: str = "s-media",
    services: ServiceContext | None = None,
) -> ToolContext:
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=db,
        services=services or ServiceContext(),
    )


def _make_image_bytes(fmt: str, *, size: tuple[int, int] = (24, 16)) -> bytes:
    buf = io.BytesIO()
    mode = "RGB" if fmt == "JPEG" else "RGBA"
    color: tuple[int, ...] = (20, 120, 220) if mode == "RGB" else (20, 120, 220, 255)
    img = Image.new(mode, size, color)
    img.save(buf, format=fmt)
    return buf.getvalue()


def _make_pdf_bytes(pages: list[str]) -> bytes:
    buf = io.BytesIO()
    c: Any = canvas.Canvas(buf, pagesize=letter)
    for page_text in pages:
        c.setFont("Helvetica", 12)
        c.drawString(50, 720, page_text)
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.mark.parametrize(
    ("filename", "fmt", "expected_mime"),
    [
        ("diagram.png", "PNG", "image/png"),
        ("photo.jpg", "JPEG", "image/jpeg"),
        ("photo.jpeg", "JPEG", "image/jpeg"),
        ("mock.webp", "WEBP", "image/webp"),
        ("anim.gif", "GIF", "image/gif"),
    ],
)
def test_code_read_local_images_use_vision_path(
    db: sqlite3.Connection,
    tmp_path: Path,
    filename: str,
    fmt: str,
    expected_mime: str,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / filename).write_bytes(_make_image_bytes(fmt))
    _bind_session(db, workspace)

    seen_calls: list[tuple[Picture, str, bool]] = []

    async def fake_look(picture: Picture, question: str, *, rep_file: bool = False) -> str:
        seen_calls.append((picture, question, rep_file))
        return f"Blue rectangle from {filename}"

    raw = asyncio.run(
        code_read(
            {"path": filename, "question": "What color is the box?"},
            _ctx(db, services=ServiceContext(look_at=fake_look)),
        )
    )
    parsed = json.loads(raw)

    assert parsed["path"] == filename
    assert parsed["kind"] == "image"
    assert parsed["media_type"] == expected_mime
    assert parsed["binary"] is False
    assert f"Blue rectangle from {filename}" in parsed["content"]
    assert parsed["picture"] == f"Blue rectangle from {filename}"
    assert len(seen_calls) == 1
    pic, prompt, rep_file = seen_calls[0]
    assert pic.media_type == expected_mime
    assert "What color is the box?" in prompt
    assert rep_file is True


def test_code_read_image_errors_without_vision_or_on_corrupt_bytes_or_oversize(
    db: sqlite3.Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "shot.png").write_bytes(_make_image_bytes("PNG"))
    (workspace / "corrupt.png").write_bytes(b"definitely not a png")
    outside = tmp_path / "outside.png"
    outside.write_bytes(_make_image_bytes("PNG"))
    (workspace / "escape.png").symlink_to(outside)
    _bind_session(db, workspace)

    async def fake_look(picture: Picture, question: str, *, rep_file: bool = False) -> str:
        _ = (picture, question, rep_file)
        return "seen"

    # Without look_at service, image read returns a clear error.
    no_vision = json.loads(asyncio.run(code_read({"path": "shot.png"}, _ctx(db))))
    assert "error" in no_vision
    assert "picture" in no_vision["error"].lower()

    # Corrupt image bytes fail cleanly.
    corrupt = json.loads(
        asyncio.run(
            code_read({"path": "corrupt.png"}, _ctx(db, services=ServiceContext(look_at=fake_look)))
        )
    )
    assert "error" in corrupt

    # Symlink escape and path traversal are refused.
    esc = json.loads(
        asyncio.run(
            code_read({"path": "escape.png"}, _ctx(db, services=ServiceContext(look_at=fake_look)))
        )
    )
    assert "escapes workspace root" in esc["error"]
    trav = json.loads(
        asyncio.run(
            code_read(
                {"path": "../outside.png"}, _ctx(db, services=ServiceContext(look_at=fake_look))
            )
        )
    )
    assert "escapes workspace root" in trav["error"]

    # Size limit enforced before reading.
    monkeypatch.setattr(code_local_exec, "MAX_MEDIA_READ_BYTES", 10)
    too_big = json.loads(
        asyncio.run(
            code_read({"path": "shot.png"}, _ctx(db, services=ServiceContext(look_at=fake_look)))
        )
    )
    assert "error" in too_big
    assert "limit" in too_big["error"].lower()


def test_code_read_local_pdf_extracts_text_and_supports_pages_and_limits(
    db: sqlite3.Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    pdf_bytes = _make_pdf_bytes(
        [
            "Architecture Spec Page One: Auth Gateway",
            "Architecture Spec Page Two: Rate Limiter 500 RPS",
        ]
    )
    (workspace / "spec.pdf").write_bytes(pdf_bytes)
    outside = tmp_path / "secret.pdf"
    outside.write_bytes(pdf_bytes)
    (workspace / "link.pdf").symlink_to(outside)
    _bind_session(db, workspace)

    full = json.loads(asyncio.run(code_read({"path": "spec.pdf"}, _ctx(db))))
    assert full["path"] == "spec.pdf"
    assert full["kind"] == "pdf"
    assert full["binary"] is False
    assert "Auth Gateway" in full["content"]
    assert "Rate Limiter 500 RPS" in full["content"]

    page2 = json.loads(asyncio.run(code_read({"path": "spec.pdf", "pages": "2"}, _ctx(db))))
    assert "Rate Limiter 500 RPS" in page2["content"]
    assert "Auth Gateway" not in page2["content"]

    # Local executor read_file returns bounded PDF data URI for remote/node parity.
    direct = code_local_exec.read_file(workspace, "spec.pdf")
    assert direct["binary"] is True
    assert direct["content"].startswith("data:application/pdf;base64,")

    # Workspace boundary checks enforced on PDFs too.
    esc = json.loads(asyncio.run(code_read({"path": "link.pdf"}, _ctx(db))))
    assert "escapes workspace root" in esc["error"]

    # Safe size limit enforced on PDFs.
    monkeypatch.setattr(code_local_exec, "MAX_MEDIA_READ_BYTES", 32)
    too_big = json.loads(asyncio.run(code_read({"path": "spec.pdf"}, _ctx(db))))
    assert "error" in too_big
    assert "limit" in too_big["error"].lower()


def test_code_read_remote_device_decodes_image_and_pdf_data_uris(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "remote-repo"
    _bind_session(db, workspace, session_id="s-remote-media", device_id="mac-1")

    png_b64 = base64.b64encode(_make_image_bytes("PNG")).decode("ascii")
    pdf_b64 = base64.b64encode(_make_pdf_bytes(["Remote PDF Payload 9876"])).decode("ascii")

    class _FakeDevices:
        async def ask(
            self,
            _connector: str,
            _method: str,
            params: JsonObject,
            **_kwargs: object,
        ) -> Answered:
            path = str(params["path"])
            if path.endswith(".png"):
                content = f"data:image/png;base64,{png_b64}"
            else:
                content = f"data:application/pdf;base64,{pdf_b64}"
            return Answered(
                "mac-1",
                "Dev Mac",
                {
                    "path": path,
                    "content": content,
                    "total_lines": 0,
                    "start_line": 1,
                    "end_line": 0,
                    "truncated": False,
                    "binary": True,
                    "spilled_path": None,
                },
            )

    async def fake_look(picture: Picture, question: str, *, rep_file: bool = False) -> str:
        _ = question
        assert picture.media_type == "image/png"
        assert rep_file is True
        return "Remote UI screenshot"

    ctx = _ctx(
        db,
        session_id="s-remote-media",
        services=ServiceContext(
            devices=_FakeDevices(),  # pyright: ignore[reportArgumentType] - test double implements ask()
            look_at=fake_look,
        ),
    )

    img_res = json.loads(asyncio.run(code_read({"path": "ui.png"}, ctx)))
    assert img_res["kind"] == "image"
    assert img_res["binary"] is False
    assert img_res["picture"] == "Remote UI screenshot"

    pdf_res = json.loads(asyncio.run(code_read({"path": "doc.pdf"}, ctx)))
    assert pdf_res["kind"] == "pdf"
    assert pdf_res["binary"] is False
    assert "Remote PDF Payload 9876" in pdf_res["content"]
