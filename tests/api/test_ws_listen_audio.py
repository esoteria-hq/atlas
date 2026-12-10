"""End-to-end WebSocket tests for the `listenAudio` Subagent (native Audio model, Speech
transcriber + Language model fallback with resume, web media URL extraction via `media_fetch`)
and non-Gemini `watchVideo` YouTube extraction."""

import base64
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas import audio_models, video_models
from atlas.harness import gemini_transport, own_model
from atlas.integrations import media_fetch
from atlas.integrations.deepgram import Transcript, Turn
from tests.api.message_uploads import upload
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_message_files import send
from tests.fakes.fake_model_server import FakeModelServer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import until

AUDIO = b"ID3sample-podcast-audio-bytes"


def _sample_mp4() -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "demo.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=64x64:d=1",
                "-pix_fmt",
                "yuv420p",
                str(out),
            ],
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
        )
        return out.read_bytes()


def _offered(body: Json) -> list[str]:
    [start] = [tool for tool in body["tools"] if tool.get("name") == "Task"]
    return start["parameters"]["properties"]["subagent_type"]["enum"]


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    *_, item = (
        item
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )
    return json.loads(item["output"])


def _all_tasks_completed(rpc: Rpc) -> bool:
    listed = rpc.call("task.list")["tasks"]
    return bool(listed) and all(t["status"] == "completed" for t in listed)


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    calls: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        reply: dict[str, Any] = {
            "candidates": [
                {"content": {"parts": [{"text": "Speaker 1 (0:00:05): Revenue grew 42% in Q4."}]}}
            ],
            "usageMetadata": {"promptTokenCount": 800, "candidatesTokenCount": 14},
        }
        return httpx.Response(200, json=reply)

    transport = httpx.MockTransport(answer)
    monkeypatch.setattr(gemini_transport, "client", lambda: httpx.AsyncClient(transport=transport))
    return calls


class _FakeTranscriber:
    def __init__(self) -> None:
        self.heard: list[tuple[bytes, str]] = []

    async def transcribe(
        self, audio: Any, media_type: str, *, about: str | None = None
    ) -> Transcript:
        data = bytearray()
        async for chunk in audio:
            data += chunk
        self.heard.append((bytes(data), media_type))
        return Transcript(
            turns=(
                Turn(speaker="Speaker 1", at_sec=5.0, text="Pricing starts at $49 per seat."),
                Turn(speaker="Speaker 2", at_sec=18.0, text="Annual plans include a 20% discount."),
            ),
            seconds=30.0,
        )


@pytest.fixture
def transcriber() -> "_FakeTranscriber":
    return _FakeTranscriber()


@pytest.fixture
def app_options(transcriber: "_FakeTranscriber") -> dict[str, Any]:
    return {"transcriber": transcriber}


def test_listenaudio_uses_configured_native_gemini_audio_model(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-audio-key")
    audio_models.choose(audio_models.GEMINI_FLASH)
    session = rpc.call("session.create")["session_id"]
    audio_id = upload(rpc, session, "earnings.mp3", AUDIO, "audio/mpeg", chunk=len(AUDIO))

    start = ToolCall(
        "Task",
        {
            "subagent_type": "listenAudio",
            "description": "Listen to earnings call",
            "prompt": "What revenue growth figure was mentioned?",
            "file_attachments": [{"message_file_id": audio_id}],
        },
        call_id="listen-native",
    )
    fake_openai.reply(start, when=lambda body: not is_side_call(body))
    fake_openai.fallback_reply("Revenue grew 42% in Q4.", when=lambda b: not is_side_call(b))

    send(rpc, session, "Listen to this earnings call clip.", [audio_id])
    until(lambda: bool(gemini) and _all_tasks_completed(rpc))

    assert "listenAudio" in _offered(fake_openai.requests[0])
    [call] = gemini
    assert call.url.path.endswith("/models/gemini-2.5-flash:generateContent")
    body = json.loads(call.content)
    told = body["systemInstruction"]["parts"][0]["text"]
    assert told.startswith("You are Atlas running as the listenAudio Subagent")
    parts = body["contents"][0]["parts"]
    assert {
        "inline_data": {"mime_type": "audio/mpeg", "data": base64.b64encode(AUDIO).decode()}
    } in parts
    [child] = [t for t in rpc.call("task.list")["tasks"] if t["parent_id"]]
    assert child["subagent_type"] == "listenAudio"
    assert "42%" in child["result"]


def test_listenaudio_transcribes_for_language_model_and_resumes_without_retranscribing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    transcriber: _FakeTranscriber,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    audio_models.forget()

    session = rpc.call("session.create")["session_id"]
    audio_id = upload(rpc, session, "call.mp3", AUDIO, "audio/mpeg", chunk=len(AUDIO))

    start = ToolCall(
        "Task",
        {
            "subagent_type": "listenAudio",
            "description": "Listen to pricing call",
            "prompt": "What pricing was discussed?",
            "file_attachments": [{"message_file_id": audio_id}],
            "run_in_background": False,
        },
        call_id="listen-first",
    )

    def is_listen_child(body: Json) -> bool:
        return prompt_sent(body).startswith("You are Atlas running as the listenAudio Subagent")

    fake_openai.reply(
        start,
        when=lambda body: not is_side_call(body) and not is_listen_child(body),
    )
    fake_openai.reply(
        "Pricing starts at $49 per seat with a 20% annual discount.",
        when=is_listen_child,
    )
    fake_openai.fallback_reply("Pricing is $49/seat.", when=lambda b: not is_side_call(b))

    send(rpc, session, "Summarize the pricing call.", [audio_id])
    until(lambda: _all_tasks_completed(rpc))

    first_out = _output(fake_openai, "listen-first")
    assert "error" not in first_out
    subagent_id = first_out["subagent_id"]
    assert transcriber.heard == [(AUDIO, "audio/mpeg")]

    listen_reqs = [b for b in fake_openai.requests if is_listen_child(b)]
    assert len(listen_reqs) == 1
    assert "tools" not in listen_reqs[0]
    assert "Pricing starts at $49 per seat." in json.dumps(listen_reqs[0]["input"])

    resume = ToolCall(
        "Task",
        {
            "subagent_type": "listenAudio",
            "description": "Follow up on annual discount",
            "prompt": "What was the exact annual discount?",
            "resume": subagent_id,
            "run_in_background": False,
        },
        call_id="listen-resume",
    )
    fake_openai.reply(
        resume,
        when=lambda body: not is_side_call(body) and not is_listen_child(body),
    )
    fake_openai.reply(
        "Speaker 2 (0:00:18) confirmed a 20% annual discount.",
        when=is_listen_child,
    )

    rpc.submit(session, "Wait, what was the annual discount?")
    until(lambda: _all_tasks_completed(rpc))

    resumed_out = _output(fake_openai, "listen-resume")
    assert "error" not in resumed_out
    assert "20%" in resumed_out["result"]
    assert len(transcriber.heard) == 1


def test_listenaudio_accepts_audio_url_for_youtube_and_rejects_audio_on_executor(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    gemini: list[httpx.Request],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-audio-key")
    audio_models.choose(audio_models.GEMINI_FLASH)

    fetched_calls: list[tuple[str, str]] = []

    async def fake_fetch(
        url: str, *, mode: str = "audio", max_bytes: int | None = None
    ) -> media_fetch.FetchedMedia:
        fetched_calls.append((url, mode))
        return media_fetch.FetchedMedia(
            name="podcast.mp3",
            media_type="audio/mpeg",
            content=AUDIO,
            source_url=url,
        )

    monkeypatch.setattr(media_fetch, "fetch_media", fake_fetch)

    session = rpc.call("session.create")["session_id"]
    audio_id = upload(rpc, session, "note.mp3", AUDIO, "audio/mpeg", chunk=len(AUDIO))
    to_audio = ToolCall(
        "Task",
        {
            "subagent_type": "listenAudio",
            "description": "Listen to YouTube interview",
            "prompt": "Summarize the key points.",
            "audio_url": "https://www.youtube.com/watch?v=podcast123",
            "run_in_background": False,
        },
        call_id="yt-audio",
    )
    to_executor = ToolCall(
        "Task",
        {
            "subagent_type": "executor",
            "description": "Wrong type for audio",
            "prompt": "Listen to this.",
            "file_attachments": [{"message_file_id": audio_id}],
            "run_in_background": False,
        },
        call_id="bad-executor",
    )
    fake_openai.reply(to_audio, to_executor, when=lambda body: not is_side_call(body))
    fake_openai.fallback_reply("Done.", when=lambda b: not is_side_call(b))

    send(rpc, session, "Listen to https://www.youtube.com/watch?v=podcast123", [audio_id])
    until(lambda: bool(gemini) and _all_tasks_completed(rpc))

    assert fetched_calls == [("https://www.youtube.com/watch?v=podcast123", "audio")]
    assert (
        "Only listenAudio takes an audio attachment"
        in _output(fake_openai, "bad-executor")["error"]
    )


def test_watchvideo_uses_media_fetch_for_youtube_when_non_gemini_video_model_active(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    video_models.save_server("http://127.0.0.1:11434/v1", "qwen2.5vl:7b")

    fetched: list[tuple[str, str]] = []

    clip = _sample_mp4()

    async def fake_fetch(
        url: str, *, mode: str = "audio", max_bytes: int | None = None
    ) -> media_fetch.FetchedMedia:
        fetched.append((url, mode))
        return media_fetch.FetchedMedia(
            name="demo.mp4",
            media_type="video/mp4",
            content=clip,
            source_url=url,
        )

    monkeypatch.setattr(media_fetch, "fetch_media", fake_fetch)

    byo_openai = FakeOpenAI()
    byo_openai.reply("Shows a live product walkthrough.")
    own_model.use_http(FakeModelServer(openai=byo_openai))
    try:
        session = rpc.call("session.create")["session_id"]
        watch = ToolCall(
            "Task",
            {
                "subagent_type": "watchVideo",
                "description": "Watch YouTube demo on OpenAI",
                "prompt": "Describe what happens in the video.",
                "video_url": "https://www.youtube.com/watch?v=visual123",
                "run_in_background": False,
            },
            call_id="yt-non-gemini",
        )
        fake_openai.reply(watch, when=lambda body: not is_side_call(body))
        fake_openai.fallback_reply("Walkthrough noted.", when=lambda b: not is_side_call(b))

        rpc.submit(session, "Watch https://www.youtube.com/watch?v=visual123")
        until(lambda: _all_tasks_completed(rpc))
    finally:
        own_model.use_http(None)

    assert fetched == [("https://www.youtube.com/watch?v=visual123", "video")]
    out = _output(fake_openai, "yt-non-gemini")
    assert "error" not in out
    assert "product walkthrough" in out["result"]
