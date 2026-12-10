"""HTTP gzip response compression and gzipped request decompression on the cloud computer."""

import gzip
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.gzip_requests import ACCEPT_GZIP_HEADER, AcceptGzipRequests
from cloud_computer.keys import hash_of
from tests.conftest import KEY


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {KEY}"}


def test_large_responses_are_gzipped_and_advertise_gzip_request_support(
    service: TestClient,
) -> None:
    owner = {"session_id": "gz-resp", "trigger": "chat", "task_id": "gz-resp-task"}
    payload = "line of compressible diagnostic output 0123456789\n" * 400
    written = service.post(
        "/files/write", json={**owner, "path": "work/report.txt", "content": payload}
    )
    assert written.status_code == 200, written.text
    assert written.headers.get(ACCEPT_GZIP_HEADER) == "1"

    lines = service.post("/files/lines", json={**owner, "path": "work/report.txt"})
    assert lines.status_code == 200, lines.text
    assert lines.headers.get("content-encoding") == "gzip"
    assert lines.headers.get(ACCEPT_GZIP_HEADER) == "1"
    assert len(lines.json()["lines"]) == 400

    downloaded = service.post(
        "/files/read", json={"task_id": owner["task_id"], "path": "work/report.txt"}
    )
    assert downloaded.status_code == 200
    assert downloaded.headers.get("content-encoding") == "gzip"
    assert downloaded.content == payload.encode()

    # Small responses stay uncompressed.
    activity = service.get("/activity")
    assert activity.status_code == 200
    assert activity.headers.get("content-encoding") is None
    assert activity.headers.get(ACCEPT_GZIP_HEADER) == "1"


def test_gzipped_request_body_is_decompressed_and_invalid_gzip_is_refused(
    service: TestClient,
) -> None:
    owner = {"session_id": "gz-req", "trigger": "chat", "task_id": "gz-req-task"}
    content = "hello compressed world\n" * 300
    raw = json.dumps({**owner, "path": "work/uploaded.txt", "content": content}).encode()
    compressed = gzip.compress(raw, compresslevel=6)
    assert len(compressed) < len(raw) // 5

    written = service.post(
        "/files/write",
        content=compressed,
        headers={**_auth(), "Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    assert written.status_code == 200, written.text
    assert written.json()["bytes"] == len(content.encode())

    read_back = service.post(
        "/files/read", json={"task_id": owner["task_id"], "path": "work/uploaded.txt"}
    )
    assert read_back.status_code == 200
    assert read_back.content == content.encode()

    corrupt = service.post(
        "/files/write",
        content=b"not-a-gzip-stream",
        headers={**_auth(), "Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    assert corrupt.status_code == 400

    truncated = service.post(
        "/files/write",
        content=compressed[: len(compressed) // 2],
        headers={**_auth(), "Content-Type": "application/json", "Content-Encoding": "gzip"},
    )
    assert truncated.status_code == 400


@pytest.mark.anyio
async def test_gzip_bomb_past_decompressed_limit_is_refused_with_413() -> None:
    seen: list[bytes] = []

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        del scope
        body = (await receive()).get("body", b"")
        seen.append(body)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    app = AcceptGzipRequests(inner, max_bytes=1024)
    bomb = gzip.compress(b"\x00" * 100_000, compresslevel=9)
    assert len(bomb) < 512

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://cloud.test"
    ) as client:
        refused = await client.post(
            "/files/write",
            content=bomb,
            headers={"Content-Encoding": "gzip", "Content-Type": "application/json"},
        )
        assert refused.status_code == 413
        assert refused.headers.get(ACCEPT_GZIP_HEADER) == "1"
        assert seen == []

        allowed = await client.post(
            "/files/write",
            content=gzip.compress(b"a" * 1024),
            headers={"Content-Encoding": "gzip", "Content-Type": "application/json"},
        )
        assert allowed.status_code == 200
        assert seen == [b"a" * 1024]


def test_private_fill_redaction_runs_before_gzip_compression(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cloud_computer import browsers as browsers_module

    secret = "hunter2-secret-value-9911"

    def _held(_self: browsers_module.Browsers) -> set[str]:
        return {secret}

    monkeypatch.setattr(browsers_module.Browsers, "held_fill_values", _held)
    app = create_app(data_dir=tmp_path, key_hash=hash_of(KEY), headless=True)

    owner = {"session_id": "redact", "trigger": "chat", "task_id": "redact-task"}
    with TestClient(app, headers=_auth()) as client:
        text = (f"normal line with {secret} inside it\n") * 50
        wrote = client.post(
            "/files/write", json={**owner, "path": "work/secret.txt", "content": text}
        )
        assert wrote.status_code == 200, wrote.text
        lines = client.post("/files/lines", json={**owner, "path": "work/secret.txt"})
        assert lines.status_code == 200
        assert lines.headers.get("content-encoding") == "gzip"
        body = lines.text
        assert secret not in body
        assert "[hidden]" in body
