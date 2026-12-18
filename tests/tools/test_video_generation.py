"""Interactive video generation tool (`GenerateVideo`) and its provider routing."""

import asyncio
import base64
import hashlib
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest

from atlas.integrations import video_gen_providers
from atlas.memory.store import MemoryStore
from atlas.store import message_files, published_files, sessions, tasks
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, dispatch
from atlas.tools.tool_context import RunContext

AT = datetime(2026, 12, 16, 14, 30, 0, tzinfo=UTC)
FAKE_MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x01\x02\x03\x04" * 16
FAKE_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _clear_video_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    def _none(_name: str) -> str | None:
        return None

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(video_gen_providers.provider_keys, "value", _none)


def _with_keys(monkeypatch: pytest.MonkeyPatch, **keys: str) -> None:
    def _lookup(name: str) -> str | None:
        return keys.get(name)

    monkeypatch.setattr(video_gen_providers.provider_keys, "value", _lookup)


async def _instant_wait(_seconds: float) -> None:
    return None


def _mock_client(
    handler: Callable[[httpx2.Request], httpx2.Response],
) -> Callable[[float], httpx2.AsyncClient]:
    def _factory(timeout: float = 300.0) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(handler), timeout=timeout)

    return _factory


def _make_context(database: sqlite3.Connection) -> tuple[ToolContext, str, tasks.Task]:
    session_id = "video-test-session"
    sessions.create_session(
        database, session_id, source="chat", model="test-model", now=AT.timestamp()
    )
    message_id = sessions.add_message(
        database,
        session_id,
        sessions.Message(role="user", content="Make a short video."),
        now=AT.timestamp(),
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Make a short video.",
        trigger="chat",
        toolset="chat",
        owner="worker-test",
        now=AT.timestamp(),
    )
    context = ToolContext(
        session_id,
        MemoryStore(),
        database,
        clock=lambda: AT,
        run_state=RunContext(trigger="chat", task=task),
    )
    return context, session_id, task


def _run_generate_video(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    outcome = asyncio.run(
        dispatch("GenerateVideo", json.dumps(args), context, offered={"GenerateVideo"})
    )
    return json.loads(outcome.output)


def test_gemini_veo_generates_polls_and_publishes_mp4(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_keys(monkeypatch, GEMINI_API_KEY="gem-secret-key-12345")
    monkeypatch.setattr(video_gen_providers, "wait", _instant_wait)
    seen: list[tuple[str, str, dict[str, Any] | None]] = []
    polls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal polls
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        seen.append((request.method, path, body))
        assert request.headers.get("x-goog-api-key") == "gem-secret-key-12345"
        if path.endswith(":predictLongRunning"):
            return httpx2.Response(200, json={"name": "operations/veo-op-42"})
        if path.endswith("/operations/veo-op-42"):
            polls += 1
            if polls == 1:
                return httpx2.Response(200, json={"name": "operations/veo-op-42", "done": False})
            return httpx2.Response(
                200,
                json={
                    "name": "operations/veo-op-42",
                    "done": True,
                    "response": {
                        "generateVideoResponse": {
                            "generatedSamples": [
                                {
                                    "video": {
                                        "uri": "https://generativelanguage.googleapis.com/v1beta/files/v42:download"
                                    }
                                }
                            ]
                        }
                    },
                },
            )
        if path.endswith("/files/v42:download"):
            return httpx2.Response(200, content=FAKE_MP4, headers={"content-type": "video/mp4"})
        return httpx2.Response(404)

    monkeypatch.setattr(video_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, session_id, _task = _make_context(database)
        result = _run_generate_video(
            context,
            {
                "prompt": "A paper sailboat gliding across a sunlit pond at golden hour.",
                "aspect_ratio": "16:9",
                "duration_seconds": 6,
                "filename": "../clips/pond-boat",
            },
        )
        stored = published_files.find(database, result["file_id"])
        assert stored is not None
        assert stored.name == "pond-boat.mp4"
        assert stored.kind == "video"
        assert stored.session_id == session_id
        assert published_files.whole(database, stored) == FAKE_MP4

    assert result["name"] == "pond-boat.mp4"
    assert result["size"] == len(FAKE_MP4)
    assert result["provider"] == "Google Gemini"
    assert result["model"] == video_gen_providers.GEMINI_VEO_MODEL
    assert result["aspect_ratio"] == "16:9"
    assert result["duration_seconds"] == 6
    assert "SendToUser" in result["note"]
    assert polls == 2
    assert seen[0][0] == "POST"
    assert seen[0][2] is not None
    assert seen[0][2]["parameters"] == {"aspectRatio": "16:9", "durationSeconds": 6}


def test_openai_video_flow_generates_polls_and_downloads_mp4(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _with_keys(monkeypatch, OPENAI_API_KEY="sk-openai-video-9999")
    monkeypatch.setattr(video_gen_providers, "wait", _instant_wait)
    seen: list[tuple[str, str]] = []
    status_calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal status_calls
        seen.append((request.method, request.url.path))
        assert request.headers.get("authorization") == "Bearer sk-openai-video-9999"
        if request.method == "POST" and request.url.path == "/v1/videos":
            payload = json.loads(request.content)
            assert payload["model"] == video_gen_providers.OPENAI_VIDEO_MODEL
            assert payload["size"] == "720x1280"
            assert payload["seconds"] == "8"
            return httpx2.Response(200, json={"id": "vid_123", "status": "queued"})
        if request.method == "GET" and request.url.path == "/v1/videos/vid_123":
            status_calls += 1
            state = "in_progress" if status_calls == 1 else "completed"
            return httpx2.Response(200, json={"id": "vid_123", "status": state})
        if request.method == "GET" and request.url.path == "/v1/videos/vid_123/content":
            return httpx2.Response(200, content=FAKE_MP4, headers={"content-type": "video/mp4"})
        return httpx2.Response(404)

    monkeypatch.setattr(video_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, _session_id, _task = _make_context(database)
        result = _run_generate_video(
            context,
            {
                "prompt": "Vertical time-lapse of rain clearing over city rooftops.",
                "aspect_ratio": "9:16",
                "duration_seconds": 8,
            },
        )
        stored = published_files.find(database, result["file_id"])
        assert stored is not None
        assert stored.name == "video-20261216-143000.mp4"
        assert published_files.whole(database, stored) == FAKE_MP4

    assert result["provider"] == "OpenAI"
    assert result["model"] == video_gen_providers.OPENAI_VIDEO_MODEL
    assert result["aspect_ratio"] == "9:16"
    assert result["duration_seconds"] == 8
    assert seen == [
        ("POST", "/v1/videos"),
        ("GET", "/v1/videos/vid_123"),
        ("GET", "/v1/videos/vid_123"),
        ("GET", "/v1/videos/vid_123/content"),
    ]


def test_image_to_video_reference_passes_published_image_to_gemini(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _with_keys(monkeypatch, GEMINI_API_KEY="gem-ref-key-12345")
    monkeypatch.setattr(video_gen_providers, "wait", _instant_wait)
    captured_body: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith(":predictLongRunning"):
            captured_body.update(json.loads(request.content))
            return httpx2.Response(200, json={"name": "operations/veo-i2v"})
        if request.url.path.endswith("/operations/veo-i2v"):
            return httpx2.Response(
                200,
                json={
                    "name": "operations/veo-i2v",
                    "done": True,
                    "response": {
                        "videos": [{"bytesBase64Encoded": base64.b64encode(FAKE_MP4).decode()}]
                    },
                },
            )
        return httpx2.Response(404)

    monkeypatch.setattr(video_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, session_id, task = _make_context(database)
        ref = published_files.publish(
            database,
            task_id=task.id,
            session_id=session_id,
            name="hero.png",
            content=FAKE_PNG,
            digest=hashlib.sha256(FAKE_PNG).hexdigest(),
            now=AT.timestamp(),
        )
        result = _run_generate_video(
            context,
            {
                "prompt": "Slow dolly zoom into the hero illustration.",
                "aspect_ratio": "1:1",
                "duration_seconds": 5,
                "reference_image_id": ref.id,
                "filename": "hero-zoom.mp4",
            },
        )

    assert "error" not in result
    image_field = captured_body["instances"][0]["image"]
    assert image_field["mimeType"] == "image/png"
    assert base64.b64decode(image_field["bytesBase64Encoded"]) == FAKE_PNG


def test_image_to_video_rejects_missing_or_non_image_reference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _with_keys(monkeypatch, GEMINI_API_KEY="gem-ref-key-12345")

    with closing(connect()) as database:
        context, session_id, _task = _make_context(database)
        missing = _run_generate_video(
            context,
            {"prompt": "Animate this.", "reference_image_id": "missing-id"},
        )
        assert "No picture 'missing-id'" in missing["error"]

        started = message_files.start(
            database, session_id, "notes.txt", "text/plain", 11, now=AT.timestamp()
        )
        message_files.write(database, started.id, 0, b"plain notes")
        finished = message_files.finish(
            database,
            started.id,
            hashlib.sha256(b"plain notes").hexdigest(),
            message_files.arrived(started.id),
        )
        non_image = _run_generate_video(
            context,
            {"prompt": "Animate this.", "reference_image_id": finished.id},
        )
        assert "PNG, JPEG or WebP" in non_image["error"]


def test_missing_provider_keys_returns_actionable_setup_guidance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_video_keys(monkeypatch)

    with closing(connect()) as database:
        context, _session_id, _task = _make_context(database)
        result = _run_generate_video(context, {"prompt": "Sunrise over coastal cliffs."})
        assert published_files.list_files(database) == []

    assert "GEMINI_API_KEY" in result["error"]
    assert "OPENAI_API_KEY" in result["error"]
    assert "Settings" in result["error"]


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ({"prompt": "   "}, "prompt"),
        ({"prompt": "Waves", "aspect_ratio": "21:9"}, "aspect_ratio"),
        ({"prompt": "Waves", "duration_seconds": 3}, "duration_seconds"),
        ({"prompt": "Waves", "duration_seconds": 11}, "duration_seconds"),
        ({"prompt": "Waves", "duration_seconds": True}, "duration_seconds"),
    ],
)
def test_invalid_video_params_fail_cleanly_before_calling_provider(
    monkeypatch: pytest.MonkeyPatch, args: dict[str, Any], expected: str
) -> None:
    _with_keys(monkeypatch, GEMINI_API_KEY="gem-key-12345")
    called = False

    def fail_handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal called
        called = True
        return httpx2.Response(500)

    monkeypatch.setattr(video_gen_providers, "http_client", _mock_client(fail_handler))

    with closing(connect()) as database:
        context, _session_id, _task = _make_context(database)
        result = _run_generate_video(context, args)

    assert expected in result["error"]
    assert not called


def test_provider_refusal_returns_clean_error_without_leaking_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "sk-super-secret-video-key"
    _with_keys(monkeypatch, OPENAI_API_KEY=secret)

    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(401, json={"error": {"message": f"Invalid key {secret}"}})

    monkeypatch.setattr(video_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, _session_id, _task = _make_context(database)
        result = _run_generate_video(context, {"prompt": "City skyline at dusk."})

    assert "refused" in result["error"].lower()
    assert secret not in result["error"]


def test_openai_image_to_video_sends_multipart_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    _with_keys(monkeypatch, OPENAI_API_KEY="sk-openai-i2v-9999")
    monkeypatch.setattr(video_gen_providers, "wait", _instant_wait)
    post_content_type = ""
    post_body = b""

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal post_content_type, post_body
        if request.method == "POST" and request.url.path == "/v1/videos":
            post_content_type = request.headers.get("content-type", "")
            post_body = request.content
            return httpx2.Response(200, json={"id": "vid_i2v", "status": "completed"})
        if request.method == "GET" and request.url.path == "/v1/videos/vid_i2v/content":
            return httpx2.Response(200, content=FAKE_MP4, headers={"content-type": "video/mp4"})
        return httpx2.Response(404)

    monkeypatch.setattr(video_gen_providers, "http_client", _mock_client(handler))

    with closing(connect()) as database:
        context, session_id, task = _make_context(database)
        ref = published_files.publish(
            database,
            task_id=task.id,
            session_id=session_id,
            name="frame.png",
            content=FAKE_PNG,
            digest=hashlib.sha256(FAKE_PNG).hexdigest(),
            now=AT.timestamp(),
        )
        result = _run_generate_video(
            context,
            {"prompt": "Animate the frame.", "reference_image_id": ref.id},
        )

    assert "error" not in result
    assert "multipart/form-data" in post_content_type
    assert b"input_reference" in post_body
    assert FAKE_PNG in post_body
