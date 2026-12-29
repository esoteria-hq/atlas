"""GeminiTransport: Files API upload, `mediaResolution: "LOW"`, `videoMetadata` offsets, and
chapter slicing for long videos."""

import base64
import json
from typing import Any

import httpx
import pytest

from atlas.harness import gemini_transport
from atlas.harness.gemini_transport import (
    ChapterOptions,
    GeminiTransport,
    chapter_segments,
    video_segment,
)
from atlas.harness.model_errors import ModelError
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.pictures import YOUTUBE_LINK, Picture, VideoSegment
from atlas.store.sessions import Message


async def _run(transport: GeminiTransport, request: ModelRequest) -> ModelReply:
    reply: ModelReply | None = None
    async for part in transport.stream(request):
        if isinstance(part, ModelReply):
            reply = part
    assert reply is not None
    return reply


def _request_with(picture: Picture, prompt: str = "What happens?") -> ModelRequest:
    return ModelRequest(
        instructions="Describe the video.",
        history=(Message(role="user", content=prompt, pictures=(picture,)),),
        tools=(),
        effort="low",
        answer_tokens=512,
        reasoning_summary="none",
        cache_scope="test",
        runs_own=False,
    )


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
    request = _request_with(Picture("video/mp4", base64.b64encode(big_video).decode()))

    reply = await _run(gemini, request)

    assert reply.text == "Watched the full video."
    assert poll_count == 1
    assert any(m == "POST" and "/models/gemini-3.8-flash:generateContent" in u for m, u in seen)
    assert ("DELETE", "https://generativelanguage.googleapis.com/v1beta/files/abc123") in seen
    assert sent_body["generationConfig"]["mediaResolution"] == "LOW"
    parts = sent_body["contents"][0]["parts"]
    assert {
        "file_data": {
            "mime_type": "video/mp4",
            "file_uri": "https://generativelanguage.googleapis.com/v1beta/files/abc123",
        }
    } in parts


@pytest.mark.anyio
async def test_large_uploaded_video_sends_video_metadata_offsets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gemini_transport, "INLINE_MAX_BYTES", 16)
    monkeypatch.setattr(gemini_transport, "POLL_SECONDS", 0.0)
    sent_body: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal sent_body
        if request.url.path.endswith("/upload/v1beta/files"):
            return httpx.Response(200, headers={"x-goog-upload-url": "https://upload.example/seg"})
        if str(request.url) == "https://upload.example/seg":
            return httpx.Response(
                200,
                json={
                    "file": {
                        "name": "files/seg1",
                        "uri": "https://generativelanguage.googleapis.com/v1beta/files/seg1",
                        "state": "ACTIVE",
                    }
                },
            )
        if request.method == "POST" and ":generateContent" in request.url.path:
            sent_body = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "Segment watched."}]}}],
                    "usageMetadata": {"promptTokenCount": 200, "candidatesTokenCount": 4},
                },
            )
        if request.method == "DELETE":
            return httpx.Response(200, json={})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))

    raw = Picture("video/mp4", base64.b64encode(b"1" * 64).decode())
    sliced = video_segment(
        raw, VideoSegment(start_seconds=600, end_seconds=1800, fps=0.5, duration_seconds=7200)
    )
    gemini = GeminiTransport("gem-key", model="gemini-3.1-pro", profile="test")

    reply = await _run(gemini, _request_with(sliced))

    assert reply.text == "Segment watched."
    assert sent_body["generationConfig"]["mediaResolution"] == "LOW"
    assert sent_body["contents"][0]["parts"][1] == {
        "file_data": {
            "mime_type": "video/mp4",
            "file_uri": "https://generativelanguage.googleapis.com/v1beta/files/seg1",
        },
        "videoMetadata": {
            "startOffset": "600s",
            "endOffset": "1800s",
            "fps": 0.5,
        },
    }


@pytest.mark.anyio
async def test_youtube_chapter_sends_low_resolution_and_video_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and ":generateContent" in request.url.path:
            sent_bodies.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "candidates": [{"content": {"parts": [{"text": "Chapter summary."}]}}],
                    "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 5},
                },
            )
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))

    yt = Picture(YOUTUBE_LINK, "https://www.youtube.com/watch?v=longkeynote123")
    chapters = chapter_segments(
        yt, total_seconds=5400, options=ChapterOptions(chapter_seconds=1800)
    )
    assert len(chapters) == 3

    gemini = GeminiTransport("gem-key", model="gemini-3.1-pro", profile="test")
    reply = await _run(gemini, _request_with(chapters[1], "Summarize chapter 2."))

    assert reply.text == "Chapter summary."
    assert len(sent_bodies) == 1
    body = sent_bodies[0]
    assert body["generationConfig"]["mediaResolution"] == "LOW"
    assert body["contents"][0]["parts"][1] == {
        "file_data": {"file_uri": "https://www.youtube.com/watch?v=longkeynote123"},
        "videoMetadata": {"startOffset": "1800s", "endOffset": "3600s"},
    }


@pytest.mark.anyio
async def test_short_inline_video_omits_low_resolution_unless_requested(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent_bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Short clip."}]}}],
                "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 3},
            },
        )

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))

    clip = Picture("video/mp4", base64.b64encode(b"tiny").decode())
    default_gemini = GeminiTransport("gem-key", model="gemini-3.1-pro", profile="test")
    low_gemini = GeminiTransport(
        "gem-key", model="gemini-3.1-pro", profile="test"
    ).with_media_resolution("LOW")

    await _run(default_gemini, _request_with(clip))
    await _run(low_gemini, _request_with(clip))

    assert "mediaResolution" not in sent_bodies[0]["generationConfig"]
    assert sent_bodies[1]["generationConfig"]["mediaResolution"] == "LOW"


def test_chapter_segments_slices_multi_hour_video_with_optional_overlap() -> None:
    yt = Picture(YOUTUBE_LINK, "https://youtu.be/multihour99")
    chapters = chapter_segments(
        yt,
        total_seconds=9000,
        options=ChapterOptions(chapter_seconds=3600, overlap_seconds=60),
    )

    assert len(chapters) == 3
    bounds = [
        (chapter.video.start_seconds, chapter.video.end_seconds, chapter.video.low_resolution)
        for chapter in chapters
        if chapter.video is not None
    ]
    assert bounds == [
        (0.0, 3600.0, True),
        (3540.0, 7140.0, True),
        (7080.0, 9000.0, True),
    ]


def test_video_segment_and_chapter_segments_validate_bounds() -> None:
    yt = Picture(YOUTUBE_LINK, "https://youtu.be/badbounds")

    with pytest.raises(ValueError, match="non-negative"):
        video_segment(yt, VideoSegment(start_seconds=-1))
    with pytest.raises(ValueError, match="greater than start_seconds"):
        video_segment(yt, VideoSegment(start_seconds=60, end_seconds=60))
    with pytest.raises(ValueError, match="overlap_seconds"):
        chapter_segments(
            yt,
            total_seconds=1200,
            options=ChapterOptions(chapter_seconds=600, overlap_seconds=600),
        )


@pytest.mark.anyio
@pytest.mark.parametrize("status_code", [500, 404])
async def test_failed_files_api_poll_raises_instead_of_treating_file_as_active(
    monkeypatch: pytest.MonkeyPatch, status_code: int
) -> None:
    monkeypatch.setattr(gemini_transport, "INLINE_MAX_BYTES", 32)
    monkeypatch.setattr(gemini_transport, "POLL_SECONDS", 0.0)
    generate_called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal generate_called
        if request.url.path.endswith("/upload/v1beta/files"):
            return httpx.Response(
                200,
                headers={"x-goog-upload-url": "https://upload.example/resumable/err"},
            )
        if str(request.url) == "https://upload.example/resumable/err":
            return httpx.Response(
                200,
                json={
                    "file": {
                        "name": "files/err123",
                        "uri": "https://generativelanguage.googleapis.com/v1beta/files/err123",
                        "state": "PROCESSING",
                    }
                },
            )
        if request.method == "GET" and request.url.path.endswith("/files/err123"):
            return httpx.Response(status_code, json={"error": {"message": "poll failed"}})
        if request.method == "POST" and ":generateContent" in request.url.path:
            generate_called = True
            return httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "Should not happen."}]}}]},
            )
        if request.method == "DELETE":
            return httpx.Response(200, json={})
        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))

    big_video = b"0" * 64
    gemini = GeminiTransport("gem-key", model="gemini-3.8-flash", profile="test")
    request = _request_with(Picture("video/mp4", base64.b64encode(big_video).decode()))

    with pytest.raises(ModelError) as raised:
        await _run(gemini, request)

    assert raised.value.status == status_code
    assert generate_called is False
