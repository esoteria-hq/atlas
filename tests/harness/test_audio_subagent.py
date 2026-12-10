"""Unit tests for `listenAudio` routing, `AudioSubagentTransport`, `audio_parts` ffmpeg
downsampling/chunking, and smart medium routing prompts."""

import base64
import json
import shutil
import subprocess
from collections.abc import AsyncGenerator, AsyncIterable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from atlas import audio_models, paths, provider_keys
from atlas.harness import audio_transport, chat_instructions, delegating_prompt
from atlas.harness.openai_transport import ModelReply, ModelRequest, StreamPart, TextDelta
from atlas.harness.own_model import TransportContext
from atlas.integrations.deepgram import Transcript, Turn
from atlas.pictures import Picture
from atlas.store.db import connect
from atlas.store.run_kind import kind_of
from atlas.store.sessions import Message
from atlas.store.usage import Usage
from atlas.tools import audio_parts

pytestmark = pytest.mark.anyio


class _FakeTranscriber:
    def __init__(self) -> None:
        self.calls: list[tuple[bytes, str, str | None]] = []

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> Transcript:
        data = bytearray()
        async for chunk in audio:
            data += chunk
        self.calls.append((bytes(data), media_type, about))
        idx = len(self.calls)
        return Transcript(
            turns=(Turn(speaker="Speaker 1", at_sec=0.5, text=f"Segment {idx} insight."),),
            seconds=2.0,
        )


class _RecordingLanguageTransport:
    model = "gpt-5.2"

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def stream(
        self, request: ModelRequest, *, heard: Any = None
    ) -> AsyncGenerator[StreamPart]:
        self.requests.append(request)
        yield TextDelta("Key takeaway from transcript.")
        yield ModelReply(self.model, "Key takeaway from transcript.", usage=Usage())


def _make_wav(tmp_path: Path, seconds: int = 5) -> bytes:
    ffmpeg = shutil.which("ffmpeg", path=paths.PROGRAMS)
    assert ffmpeg is not None, "ffmpeg is required for audio_parts tests"
    out = tmp_path / "tone.wav"
    subprocess.run(
        [
            ffmpeg,
            "-nostdin",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={seconds}",
            "-ac",
            "2",
            "-ar",
            "44100",
            str(out),
        ],
        check=True,
        capture_output=True,
        env=paths.program_environment(),
    )
    return out.read_bytes()


async def test_audio_parts_downsamples_and_chunks_with_offset_timestamps(tmp_path: Path) -> None:
    wav = _make_wav(tmp_path, seconds=5)
    mp3 = audio_parts.downsample_mp3(wav, "audio/wav")
    assert mp3 and len(mp3) < len(wav) // 5

    chunks = audio_parts.chunk_audio(wav, "audio/wav", chunk_seconds=2.0, max_bytes=20_000_000)
    assert len(chunks) >= 3
    assert chunks[0].starts == 0.0
    assert chunks[1].starts >= 1.8
    assert all(chunk.media_type == "audio/mpeg" and chunk.content for chunk in chunks)

    transcriber = _FakeTranscriber()
    text, total_seconds, speakers = await audio_parts.transcribe_audio(
        transcriber,
        wav,
        "audio/wav",
        about="podcast.wav",
        options=audio_parts.ChunkOptions(chunk_seconds=2.0),
    )
    assert len(transcriber.calls) == len(chunks)
    assert speakers == 1
    assert total_seconds >= 4.5
    assert "Speaker 1 (0:00:00): Segment 1 insight." in text
    assert "Speaker 1 (0:00:02): Segment 2 insight." in text


async def test_audio_transport_routes_to_native_openai_audio_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_keys.save("OPENAI_API_KEY", "sk-audio-test")
    audio_models.choose(audio_models.OPENAI_AUDIO)
    assert audio_transport.audio_model_for("listenAudio") == "gpt-audio"
    assert audio_transport.audio_model_for("executor") is None

    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer sk-audio-test"
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": "Warm acoustic guitar with upbeat narration."}}
                ],
                "usage": {"prompt_tokens": 500, "completion_tokens": 12},
            },
        )

    monkeypatch.setattr(
        audio_transport,
        "http_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    fallback = _RecordingLanguageTransport()
    with closing(connect()) as db:
        transport = audio_transport.audio_transport_for(
            "listenAudio",
            fallback,
            transcriber=None,
            context=TransportContext(
                profile="test",
                database=db,
                clock=lambda: datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
            ),
        )
        assert transport is not None
        req = ModelRequest(
            instructions="You are Atlas running as the listenAudio Subagent.",
            history=(
                Message(
                    "user",
                    "Describe the tone and music.",
                    pictures=(Picture("audio/mpeg", base64.b64encode(b"ID3song").decode()),),
                ),
            ),
            effort="low",
            answer_tokens=512,
            cache_scope="listen-test",
            runs_own=True,
        )
        parts = [part async for part in transport.stream(req)]

    assert any(isinstance(p, TextDelta) and "acoustic guitar" in p.text for p in parts)
    assert fallback.requests == []
    assert len(seen) == 1
    user_parts = seen[0]["messages"][1]["content"]
    assert any(part.get("type") == "input_audio" for part in user_parts)


async def test_audio_transport_transcribes_and_caches_for_language_model_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    audio_models.forget()
    assert audio_transport.audio_model_for("listenAudio") is None

    transcriber = _FakeTranscriber()
    fallback = _RecordingLanguageTransport()
    audio_b64 = base64.b64encode(b"ID3long-interview-audio").decode()
    with closing(connect()) as db:
        transport = audio_transport.audio_transport_for(
            "listenAudio",
            fallback,
            transcriber=transcriber,
            context=TransportContext(
                profile="test",
                database=db,
                clock=lambda: datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
            ),
        )
        assert transport is not None
        first_msg = Message(
            "user",
            "What were the takeaways?",
            pictures=(Picture("audio/mpeg", audio_b64),),
        )
        req1 = ModelRequest(
            instructions="Listen.",
            history=(first_msg,),
            effort="low",
            answer_tokens=512,
            cache_scope="listen-fallback",
            runs_own=True,
        )
        _ = [part async for part in transport.stream(req1)]

        req2 = ModelRequest(
            instructions="Listen.",
            history=(
                first_msg,
                Message("assistant", "Key takeaway from transcript."),
                Message("user", "Quote the exact wording."),
            ),
            effort="low",
            answer_tokens=512,
            cache_scope="listen-fallback",
            runs_own=True,
        )
        _ = [part async for part in transport.stream(req2)]

    assert len(transcriber.calls) == 1
    assert len(fallback.requests) == 2
    sent_first = fallback.requests[0].history[0]
    assert sent_first.pictures == ()
    assert sent_first.api_content is not None
    assert "Audio transcript" in sent_first.api_content
    assert "Segment 1 insight." in sent_first.api_content


def test_smart_medium_routing_in_chat_and_delegating_prompts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chat_instructions, "watches_videos", lambda: False)
    monkeypatch.setattr(chat_instructions, "listens_to_audio", lambda: True)
    monkeypatch.setattr(delegating_prompt, "watches_videos", lambda: False)
    monkeypatch.setattr(delegating_prompt, "listens_to_audio", lambda: True)

    chat_prompt = chat_instructions.build(
        frozenset({"Task", "SendToUser"}),
        model="gpt-5.2",
        started_at=datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
        zone=ZoneInfo("UTC"),
        memory=(),
        rolodex_index="",
        task_folder=None,
        cloud_computer=False,
        connected=(),
        facts=chat_instructions.ChatFacts(),
        kind=kind_of("chat"),
    )
    assert "listenAudio" in chat_prompt
    assert "podcasts, interviews, lectures, calls, and voice notes" in chat_prompt
    assert "watchVideo" not in chat_prompt

    delegated = delegating_prompt.delegating(
        frozenset({"Task"}), kind_of("routine", "routineRun"), chat=False
    )
    assert "listenAudio" in delegated
    assert "podcasts, interviews, lectures, calls, and voice notes" in delegated
    assert "watchVideo" not in delegated
