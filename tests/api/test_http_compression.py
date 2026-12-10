"""HTTP compression middleware, gzip request decompression, ETag/304, and wire contract tests."""

from __future__ import annotations

import asyncio
import gzip
import json
import os
from collections.abc import AsyncIterator
from typing import Any

import brotli  # pyright: ignore[reportMissingTypeStubs] - brotli C extension ships without stubs
import httpx
import pytest
import zstandard
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.testclient import TestClient
from starlette.types import Message

from atlas import paths
from atlas.api import canvas_pages
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.artifacts import ArtifactView
from atlas.api.contracts.briefs import DocumentSummary
from atlas.api.contracts.executions import ExecutionCard, ExecutionOrigin
from atlas.api.contracts.stored_sessions import HistoryMessage
from atlas.api.contracts.tasks import TaskView
from atlas.api.contracts.trail import TrailRecord
from atlas.api.http_compression import HttpCompressionMiddleware, negotiate_encoding
from atlas.gateway import relay
from tests.api.rpc import Rpc
from tests.api.test_ws_shares import NOTES, path_of
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI


def _sample_app(*, max_decompressed_bytes: int = 1024 * 1024) -> FastAPI:
    app = FastAPI()
    app.add_middleware(
        HttpCompressionMiddleware,
        minimum_size=500,
        max_decompressed_bytes=max_decompressed_bytes,
    )

    @app.get("/large-json")
    async def large_json() -> JSONResponse:
        return JSONResponse(
            {"items": [{"id": i, "label": "atlas wire payload"} for i in range(40)]}
        )

    @app.get("/small")
    async def small() -> PlainTextResponse:
        return PlainTextResponse("tiny")

    @app.get("/media/{kind}")
    async def media(kind: str) -> Response:
        types = {
            "jpeg": "image/jpeg",
            "png": "image/png",
            "webp": "image/webp",
            "mp3": "audio/mpeg",
            "mp4": "video/mp4",
            "zip": "application/zip",
            "gzip": "application/gzip",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "svg": "image/svg+xml",
        }
        payload = b"<svg>" + (b"a" * 2000) + b"</svg>"
        return Response(content=payload, media_type=types[kind])

    @app.get("/pre-encoded")
    async def pre_encoded() -> Response:
        raw = gzip.compress(b"already compressed " * 100)
        return Response(
            content=raw,
            media_type="text/plain",
            headers={"Content-Encoding": "gzip"},
        )

    @app.get("/stream-text")
    async def stream_text() -> StreamingResponse:
        async def chunks() -> AsyncIterator[bytes]:
            for index in range(5):
                yield f"chunk-{index}: {'atlas ' * 60}\n".encode()

        return StreamingResponse(chunks(), media_type="text/plain")

    @app.post("/echo")
    async def echo(request: Request) -> JSONResponse:
        body = await request.body()
        return JSONResponse(
            {
                "body": body.decode("utf-8"),
                "content_encoding": request.headers.get("content-encoding"),
                "content_length": request.headers.get("content-length"),
            }
        )

    return app


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("", None),
        ("identity", None),
        ("gzip", "gzip"),
        ("x-gzip", "gzip"),
        ("br", "br"),
        ("zstd", "zstd"),
        ("gzip, deflate, br", "br"),
        ("gzip, deflate, br, zstd", "zstd"),
        ("zstd;q=0.5, br;q=0.9, gzip;q=0.8", "br"),
        ("zstd;q=0, br;q=0, gzip;q=1", "gzip"),
        ("zstd;q=0, *;q=0.5", "br"),
        ("gzip;q=bad, br;q=0.7", "br"),
        ("gzip;q=0, br;q=0, zstd;q=0", None),
    ],
)
def test_negotiate_encoding_prefers_highest_quality_then_zstd_br_gzip(
    header: str, expected: str | None
) -> None:
    assert negotiate_encoding(header) == expected


@pytest.mark.parametrize("encoding", ["gzip", "br", "zstd"])
def test_response_compression_negotiates_gzip_br_and_zstd(encoding: str) -> None:
    app = _sample_app()

    async def run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            plain = await client.get("/large-json", headers={"Accept-Encoding": "identity"})
            encoded = await client.get("/large-json", headers={"Accept-Encoding": encoding})

        assert plain.status_code == 200
        assert "content-encoding" not in plain.headers
        assert "Accept-Encoding" in plain.headers.get("vary", "")

        assert encoded.status_code == 200
        assert encoded.headers["content-encoding"] == encoding
        assert "Accept-Encoding" in encoded.headers.get("vary", "")
        assert encoded.json() == plain.json()
        assert int(encoded.headers["content-length"]) < len(plain.content) // 4

    asyncio.run(run())


@pytest.mark.parametrize("encoding", ["gzip", "br", "zstd"])
def test_streaming_text_responses_compress_cleanly(encoding: str) -> None:
    app = _sample_app()

    async def run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            plain = await client.get("/stream-text", headers={"Accept-Encoding": "identity"})
            encoded = await client.get("/stream-text", headers={"Accept-Encoding": encoding})

        assert encoded.status_code == 200
        assert encoded.headers["content-encoding"] == encoding
        assert encoded.text == plain.text
        assert encoded.num_bytes_downloaded < len(plain.content) // 4

    asyncio.run(run())


def test_small_responses_and_pre_encoded_responses_are_untouched() -> None:
    app = _sample_app()
    client = TestClient(app)

    tiny = client.get("/small", headers={"Accept-Encoding": "zstd, br, gzip"})
    assert tiny.status_code == 200
    assert tiny.text == "tiny"
    assert "content-encoding" not in tiny.headers

    already = client.get("/pre-encoded", headers={"Accept-Encoding": "zstd, br, gzip"})
    assert already.status_code == 200
    assert already.headers["content-encoding"] == "gzip"
    assert already.text == "already compressed " * 100


@pytest.mark.parametrize("kind", ["jpeg", "png", "webp", "mp3", "mp4", "zip", "gzip", "docx"])
def test_already_compressed_media_types_are_never_recompressed(kind: str) -> None:
    client = TestClient(_sample_app())

    resp = client.get(f"/media/{kind}", headers={"Accept-Encoding": "zstd, br, gzip"})

    assert resp.status_code == 200
    assert "content-encoding" not in resp.headers
    assert int(resp.headers["content-length"]) == 2011


def test_svg_images_are_compressed() -> None:
    client = TestClient(_sample_app())

    resp = client.get("/media/svg", headers={"Accept-Encoding": "br"})

    assert resp.status_code == 200
    assert resp.headers["content-encoding"] == "br"
    assert int(resp.headers["content-length"]) < 200


def test_sse_responses_are_never_buffered_or_compressed() -> None:
    gate = asyncio.Event()
    sent: list[Message] = []

    async def sse_app(scope: Any, receive: Any, send: Any) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/event-stream; charset=utf-8")],
            }
        )
        await send({"type": "http.response.body", "body": b"data: first\n\n", "more_body": True})
        await gate.wait()
        await send({"type": "http.response.body", "body": b"data: second\n\n", "more_body": False})

    wrapped = HttpCompressionMiddleware(sse_app)

    async def run() -> None:
        first_seen = asyncio.Event()

        async def receive() -> Message:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Message) -> None:
            sent.append(message)
            if message["type"] == "http.response.body" and b"first" in message.get("body", b""):
                first_seen.set()

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/events",
            "headers": [(b"accept-encoding", b"zstd, br, gzip")],
        }
        task = asyncio.create_task(wrapped(scope, receive, send))
        await asyncio.wait_for(first_seen.wait(), timeout=2.0)
        assert sent[0]["type"] == "http.response.start"
        header_names = {k.lower() for k, _ in sent[0]["headers"]}
        assert b"content-encoding" not in header_names
        assert sent[1]["body"] == b"data: first\n\n"
        gate.set()
        await asyncio.wait_for(task, timeout=2.0)
        assert sent[2]["body"] == b"data: second\n\n"

    asyncio.run(run())


def test_gzipped_request_body_is_decompressed_and_headers_updated() -> None:
    client = TestClient(_sample_app())
    payload = json.dumps({"hello": "atlas", "items": list(range(100))}).encode()
    compressed = gzip.compress(payload)

    resp = client.post(
        "/echo",
        content=compressed,
        headers={"Content-Type": "application/json", "Content-Encoding": "gzip"},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["body"] == payload.decode()
    assert data["content_encoding"] is None
    assert data["content_length"] == str(len(payload))


def test_concatenated_gzip_request_body_is_decompressed() -> None:
    client = TestClient(_sample_app())
    combined = gzip.compress(b"part-one:") + gzip.compress(b"part-two")

    resp = client.post("/echo", content=combined, headers={"Content-Encoding": "x-gzip"})

    assert resp.status_code == 200
    assert resp.json()["body"] == "part-one:part-two"


@pytest.mark.parametrize(
    "bad_body",
    [
        b"not-gzip-bytes",
        gzip.compress(b"truncated payload")[:8],
        b"",
    ],
)
def test_invalid_gzip_request_returns_400(bad_body: bytes) -> None:
    client = TestClient(_sample_app())

    resp = client.post("/echo", content=bad_body, headers={"Content-Encoding": "gzip"})

    assert resp.status_code == 400


def test_oversized_gzip_request_returns_413_without_expanding_past_limit() -> None:
    client = TestClient(_sample_app(max_decompressed_bytes=4096))
    bomb = gzip.compress(b"A" * 65536)

    resp = client.post("/echo", content=bomb, headers={"Content-Encoding": "gzip"})

    assert resp.status_code == 413


def test_engine_crash_upload_accepts_gzipped_body(client: TestClient) -> None:
    raw = os.urandom(256) + b"MINIDUMP" * 500
    compressed = gzip.compress(raw)
    assert len(compressed) < len(raw)

    resp = client.post(
        "/client/crashes",
        content=compressed,
        headers={
            "Content-Type": "application/octet-stream",
            "Content-Encoding": "gzip",
        },
    )

    assert resp.status_code == 200
    receipt = resp.json()
    stored = paths.desktop_crashes_dir() / f"{receipt['id']}.dmp"
    assert stored.read_bytes() == raw


def test_canvas_page_etag_and_304_not_modified() -> None:
    runtime = "window.AtlasCanvas = { mount() {} }; " + ("/* pad */" * 100)
    module = "exports.default = () => null;"

    first = canvas_pages.drawn(runtime, module, "Q4 pipeline", "light", {"sources": {"a": 1}})
    assert first.status_code == 200
    etag = first.headers["etag"]
    assert first.headers["cache-control"] == "private, no-cache"
    assert '"sources":{"a":1}' in bytes(first.body).decode()

    unchanged = canvas_pages.drawn(
        runtime,
        module,
        "Q4 pipeline",
        "light",
        {"sources": {"a": 1}},
        if_none_match=etag,
    )
    assert unchanged.status_code == 304
    assert unchanged.headers["etag"] == etag
    assert unchanged.body == b""

    strong_match = canvas_pages.drawn(
        runtime,
        module,
        "Q4 pipeline",
        "light",
        {"sources": {"a": 1}},
        if_none_match=f'"other", {etag.removeprefix("W/")}',
    )
    assert strong_match.status_code == 304

    dark = canvas_pages.drawn(
        runtime,
        module,
        "Q4 pipeline",
        "dark",
        {"sources": {"a": 1}},
        if_none_match=etag,
    )
    assert dark.status_code == 200
    assert dark.headers["etag"] != etag


def test_shared_file_download_returns_etag_and_304_when_unchanged(
    served: Any, fake_openai: FakeOpenAI, hosted_rpc: Rpc, browser: TestClient
) -> None:
    del served
    file_id = run_tool(fake_openai, hosted_rpc, "WriteDocument", NOTES).result["file"]["id"]
    share = hosted_rpc.call("share.create", {"file_id": file_id, "expires_in_days": 7})["share"]
    url = path_of(share["url"]) + "?download=1"

    first = browser.get(url)
    assert first.status_code == 200
    etag = first.headers["etag"]
    assert first.headers["cache-control"] == "no-store"

    second = browser.get(url, headers={"If-None-Match": etag})
    assert second.status_code == 304
    assert second.headers["etag"] == etag
    assert second.content == b""


def test_webhook_relay_uses_compact_json_and_gzip() -> None:
    cfg = relay.RelayConfig(
        public_url="https://hooks.example.com",
        tokens={"tok-1": "tenant-1"},
    )
    app = relay.create_app(cfg)
    client = TestClient(app)

    with client.websocket_connect("/ws/relay", headers={"Authorization": "Bearer tok-1"}) as ws:
        hello_raw = ws.receive_text()
        assert ": " not in hello_raw and ", " not in hello_raw
        ws.send_json({"type": "rpc", "id": "r1", "op": "forget", "connection_id": "c1"})
        rpc_raw = ws.receive_text()
        assert ": " not in rpc_raw and ", " not in rpc_raw


def test_approval_and_execution_contracts_omit_defaults_and_round_trip() -> None:
    card = ApprovalCard(
        id="card-1",
        session_id="sess-1",
        kind="tool.action",
        account="user@acme.com",
        summary="Update deal",
        status="pending",
        edited=False,
        problem=None,
        link=None,
        email=None,
        calendar=None,
        request=None,
        slack=None,
        crm=None,
        note=None,
        text_message=None,
        spend=None,
        app_action=None,
        campaign=None,
        app_launch=None,
        browser=None,
        finance=None,
        purchase=None,
        proposed_at=1700000000.0,
        click_only=False,
        yes_word="Allow",
    )
    card_json = card.model_dump_json()
    card_data = json.loads(card_json)
    assert "quote" not in card_data
    assert "state_revision" not in card_data
    assert "never_allow" not in card_data
    assert "no_word" not in card_data
    assert ApprovalCard.model_validate_json(card_json) == card

    task = TaskView(
        id="t1",
        session_id="s1",
        instruction="Check pipeline",
        parent_id=None,
        status="completed",
        wait_reason=None,
        result="Done",
        stop_requested=False,
        iterations=1,
        spent_usd=0.02,
        created_at=1.0,
        updated_at=2.0,
    )
    task_data = json.loads(task.model_dump_json())
    assert "campaigns" not in task_data and "checkpoint" not in task_data
    assert TaskView.model_validate_json(task.model_dump_json()) == task

    execution = ExecutionCard(
        id="e1",
        routine_id=None,
        origin=ExecutionOrigin(kind="routine", id="r1"),
        title="Morning check",
        scheduled_at=1.0,
        task=task,
    )
    exec_data = json.loads(execution.model_dump_json())
    assert "evidence" not in exec_data and "files" not in exec_data and "about" not in exec_data
    assert ExecutionCard.model_validate_json(execution.model_dump_json()) == execution

    raw = card_json.encode() * 10
    assert brotli.decompress(brotli.compress(raw)) == raw  # pyright: ignore[reportUnknownMemberType] - brotli ships without stubs
    assert zstandard.ZstdDecompressor().decompress(zstandard.ZstdCompressor().compress(raw)) == raw


def test_document_trail_artifact_and_history_contracts_omit_defaults_and_round_trip() -> None:
    doc = DocumentSummary(
        id="d1",
        kind="morning",
        title="Morning brief",
        for_date="2026-12-10",
        created_at=1.0,
        task_id="t1",
    )
    doc_data = json.loads(doc.model_dump_json())
    assert "meeting_id" not in doc_data and "made_in" not in doc_data and "page" not in doc_data
    assert DocumentSummary.model_validate_json(doc.model_dump_json()) == doc

    trail_row = TrailRecord(
        id="tr1",
        kind="did",
        at=1.0,
        text="Sent email",
        detail=None,
        origin="email_draft",
        live=None,
        link=None,
        out=True,
        by=None,
        value=None,
        answer=False,
        sent=None,
        run=None,
        seen=False,
        opens=None,
        went_without_card=False,
    )
    trail_data = json.loads(trail_row.model_dump_json())
    assert "done_for_you" not in trail_data and "changed" not in trail_data
    assert TrailRecord.model_validate_json(trail_row.model_dump_json()) == trail_row

    artifact = ArtifactView(
        id="a1",
        task_id="t1",
        session_id="s1",
        reply_id=None,
        name="report.pdf",
        kind="pdf",
        media_type="application/pdf",
        size=100,
        digest="abc",
        created_at=1.0,
    )
    art_data = json.loads(artifact.model_dump_json())
    assert "area" not in art_data and "verification" not in art_data
    assert ArtifactView.model_validate_json(artifact.model_dump_json()) == artifact

    msg = HistoryMessage(
        id=1,
        role="atlas",
        text="Hello",
        created_at=1.0,
        parts=[],
        interrupted=False,
        compacted=False,
    )
    msg_data = json.loads(msg.model_dump_json())
    assert "call_ids" not in msg_data and "comeback" not in msg_data and "card" not in msg_data
    assert HistoryMessage.model_validate_json(msg.model_dump_json()) == msg
