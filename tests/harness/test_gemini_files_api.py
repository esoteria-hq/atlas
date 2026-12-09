"""GeminiTransport: Files API upload for large media and custom Gemini models."""

import base64
import json
from typing import Any

import httpx
import pytest

from atlas.harness import gemini_transport
from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.pictures import Picture
from atlas.store.sessions import Message


async def _run(transport: GeminiTransport, request: ModelRequest) -> ModelReply:
    reply: ModelReply | None = None
    async for part in transport.stream(request):
        if isinstance(part, ModelReply):
            reply = part
    assert reply is not None
    return reply


@pytest.mark.anyio
async def test_large_video_uses_gemini_files_api_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gemini_transport, "INLINE_MAX_BYTES", 32)
    monkeypatch.setattr(gemini_transport, "POLL_SECONDS", 0.0)
    seen: list[tuple[str, str]] = []
    poll_count = 0
    sent_body: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal poll_count, sent_body
        seen.append((request.method, str(request.url)))
        if request.url.path.endswith("/upload/v1beta/files"):
            assert request.headers["x-goog-upload-command"] == "start"
            return httpx.Response(
                200,
                headers={"x-goog-upload-url": "https://upload.example/resumable/1"},
            )
        if str(request.url) == "https://upload.example/resumable/1":
            assert request.headers["x-goog-upload-command"] == "upload, finalize"
            return httpx.Response(
                200,
                json={
                    "file": {
                        "name": "files/abc123",
                        "uri": "https://generativelanguage.googleapis.com/v1beta/files/abc123",
                        "state": "PROCESSING",
                    }
                },
            )
        if request.method == "GET" and request.url.path.endswith("/files/abc123"):
            poll_count += 1
            return httpx.Response(200, json={"name": "files/abc123", "state": "ACTIVE"})
        if request.method == "POST" and ":generateContent" in request.url.path:
            sent_body = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "Watched the full video."}]}}],
                    "usageMetadata": {"promptTokenCount": 500, "candidatesTokenCount": 5},
                },
            )
        if request.method == "DELETE" and request.url.path.endswith("/files/abc123"):
            return httpx.Response(200, json={})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))

    big_video = b"0" * 64
    gemini = GeminiTransport("gem-key", model="gemini-3.8-flash", profile="test")
    request = ModelRequest(
        instructions="Describe the video.",
        history=(
            Message(
                role="user",
                content="What happens?",
                pictures=(Picture("video/mp4", base64.b64encode(big_video).decode()),),
            ),
        ),
        tools=(),
        effort="low",
        answer_tokens=512,
        reasoning_summary="none",
        cache_scope="test",
        runs_own=False,
    )

    reply = await _run(gemini, request)

    assert reply.text == "Watched the full video."
    assert poll_count == 1
    assert any(m == "POST" and "/models/gemini-3.8-flash:generateContent" in u for m, u in seen)
    assert ("DELETE", "https://generativelanguage.googleapis.com/v1beta/files/abc123") in seen
    parts = sent_body["contents"][0]["parts"]
    assert {
        "file_data": {
            "mime_type": "video/mp4",
            "file_uri": "https://generativelanguage.googleapis.com/v1beta/files/abc123",
        }
    } in parts
