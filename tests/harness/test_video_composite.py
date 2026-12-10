"""CompositeVideoTransport (keyframes + automatic audio transcription -> any vision LLM) and
video/webm classification."""

import base64
import shutil
import sqlite3
import subprocess
import tempfile
from collections.abc import AsyncGenerator, AsyncIterable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas import video_models
from atlas.harness import video_composite
from atlas.harness.model_errors import ModelError
from atlas.harness.openai_transport import ModelReply, ModelRequest, StreamPart, TextDelta
from atlas.harness.video_composite import (
    CompositeVideoTransport,
    extract_audio,
    extract_frames,
    video_transport_for,
)
from atlas.pictures import YOUTUBE_LINK, Picture
from atlas.store import message_files
from atlas.store.db import connect
from atlas.store.sessions import Message


def _make_sample_mp4(*, with_audio: bool = False) -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None, "ffmpeg is required for composite video tests"
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "sample.mp4"
        cmd = [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x240:d=2",
        ]
        if with_audio:
            cmd.extend(["-f", "lavfi", "-i", "sine=frequency=440:duration=2"])
        cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p"])
        if with_audio:
            cmd.extend(["-c:a", "aac", "-shortest"])
        cmd.append(str(out))
        subprocess.run(cmd, check=True)
        return out.read_bytes()


@dataclass(frozen=True)
class _FakeTurn:
    at_sec: float
    speaker: str
    text: str


@dataclass(frozen=True)
class _FakeTranscript:
    turns: tuple[_FakeTurn, ...]
    seconds: float = 2.0

    @property
    def speakers(self) -> int:
        return len({turn.speaker for turn in self.turns})


class _FakeTranscriber:
    def __init__(
        self,
        turns: tuple[_FakeTurn, ...] = (),
        *,
        error: Exception | None = None,
    ) -> None:
        self._turns = turns
        self._error = error
        self.calls: list[tuple[str, bytes, str | None]] = []

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> _FakeTranscript:
        buf = bytearray()
        async for chunk in audio:
            buf.extend(chunk)
        self.calls.append((media_type, bytes(buf), about))
        if self._error is not None:
            raise self._error
        return _FakeTranscript(turns=self._turns)


class _FakeVisionTransport:
    model = "claude-sonnet-5-5"
    reports_events = False

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def stream(
        self, request: ModelRequest, *, heard: object = None
    ) -> AsyncGenerator[StreamPart]:
        self.requests.append(request)
        yield TextDelta("Blue screen for 2 seconds.")
        yield ModelReply(self.model, "Blue screen for 2 seconds.")


def _video_request(video: bytes, content: str = "What happens in this video?") -> ModelRequest:
    return ModelRequest(
        instructions="Describe the video.",
        history=(
            Message(
                role="user",
                content=content,
                pictures=(Picture("video/mp4", base64.b64encode(video).decode()),),
            ),
        ),
        tools=(),
        effort="low",
        answer_tokens=512,
        reasoning_summary="none",
        cache_scope="test",
        runs_own=False,
    )


def test_extract_frames_returns_jpeg_keyframes_with_timestamps() -> None:
    video = _make_sample_mp4()
    duration, frames = extract_frames(video, ".mp4", max_frames=4)

    assert duration is not None and duration >= 1.5
    assert 1 <= len(frames) <= 4
    assert all(frame.media_type == "image/jpeg" for frame in frames)
    assert all(base64.b64decode(frame.data).startswith(b"\xff\xd8") for frame in frames)


def test_extract_audio_returns_wav_for_audio_video_and_none_for_silent() -> None:
    with_audio = _make_sample_mp4(with_audio=True)
    silent = _make_sample_mp4(with_audio=False)

    wav = extract_audio(with_audio, ".mp4")
    no_audio = extract_audio(silent, ".mp4")

    assert wav is not None
    assert wav.startswith(b"RIFF") and b"WAVE" in wav[:16]
    assert len(wav) > 1000
    assert no_audio is None


@pytest.mark.anyio
async def test_composite_transport_converts_video_to_frames_for_any_vision_model() -> None:
    video = _make_sample_mp4()
    inner = _FakeVisionTransport()
    composite = CompositeVideoTransport(inner, max_frames=4)

    reply: ModelReply | None = None
    async for part in composite.stream(_video_request(video, "What color is the video?")):
        if isinstance(part, ModelReply):
            reply = part

    assert reply is not None
    assert reply.text == "Blue screen for 2 seconds."
    assert len(inner.requests) == 1
    sent_message = inner.requests[0].history[0]
    assert sent_message.pictures
    assert all(pic.media_type == "image/jpeg" for pic in sent_message.pictures)
    assert "Frame timeline:" in (sent_message.api_content or sent_message.content)


@pytest.mark.anyio
async def test_composite_transport_extracts_audio_and_pairs_transcript_with_frames() -> None:
    video = _make_sample_mp4(with_audio=True)
    inner = _FakeVisionTransport()
    transcriber = _FakeTranscriber(
        turns=(
            _FakeTurn(0.0, "Speaker 1", "Welcome to the product demo."),
            _FakeTurn(1.2, "Speaker 2", "Here is the Q4 dashboard."),
        )
    )
    composite = CompositeVideoTransport(inner, max_frames=4, transcriber=transcriber)

    async for _ in composite.stream(_video_request(video)):
        pass

    assert len(transcriber.calls) == 1
    media_type, wav_bytes, _ = transcriber.calls[0]
    assert media_type == "audio/wav"
    assert wav_bytes.startswith(b"RIFF")
    sent_text = inner.requests[0].history[0].api_content or ""
    assert "Frame timeline:" in sent_text
    assert "Audio transcript (paired with frame timeline):" in sent_text
    assert "Speaker 1 (0:00): Welcome to the product demo." in sent_text
    assert "Speaker 2 (0:01): Here is the Q4 dashboard." in sent_text


@pytest.mark.anyio
async def test_composite_transport_skips_transcription_for_silent_video() -> None:
    silent = _make_sample_mp4(with_audio=False)
    inner = _FakeVisionTransport()
    transcriber = _FakeTranscriber(turns=(_FakeTurn(0.0, "Speaker 1", "Should not run."),))
    composite = CompositeVideoTransport(inner, max_frames=4, transcriber=transcriber)

    async for _ in composite.stream(_video_request(silent)):
        pass

    assert transcriber.calls == []
    sent_message = inner.requests[0].history[0]
    assert sent_message.pictures
    sent_text = sent_message.api_content or ""
    assert "Frame timeline:" in sent_text
    assert "Audio transcript" not in sent_text


@pytest.mark.anyio
async def test_composite_transport_skips_audio_when_transcript_already_attached() -> None:
    video = _make_sample_mp4(with_audio=True)
    inner = _FakeVisionTransport()
    transcriber = _FakeTranscriber(turns=(_FakeTurn(0.0, "Speaker 1", "Duplicate."),))
    composite = CompositeVideoTransport(inner, max_frames=4, transcriber=transcriber)
    content = (
        "Summarize this clip.\n\n"
        "clip.mp4's sound, heard separately (who said what, with times):\n"
        "Speaker 1 (0:00:00): Already transcribed."
    )

    async for _ in composite.stream(_video_request(video, content=content)):
        pass

    assert transcriber.calls == []
    sent_text = inner.requests[0].history[0].api_content or ""
    assert "Already transcribed." in sent_text
    assert "Frame timeline:" in sent_text


@pytest.mark.anyio
async def test_composite_transport_continues_with_frames_when_transcriber_fails() -> None:
    video = _make_sample_mp4(with_audio=True)
    inner = _FakeVisionTransport()
    transcriber = _FakeTranscriber(error=RuntimeError("speech backend offline"))
    composite = CompositeVideoTransport(inner, max_frames=4, transcriber=transcriber)

    reply: ModelReply | None = None
    async for part in composite.stream(_video_request(video)):
        if isinstance(part, ModelReply):
            reply = part

    assert reply is not None
    assert len(transcriber.calls) == 1
    sent_message = inner.requests[0].history[0]
    assert sent_message.pictures
    assert "Frame timeline:" in (sent_message.api_content or "")
    assert "Audio transcript" not in (sent_message.api_content or "")


@pytest.mark.anyio
async def test_composite_transport_bounds_long_transcripts() -> None:
    video = _make_sample_mp4(with_audio=True)
    inner = _FakeVisionTransport()
    transcriber = _FakeTranscriber(turns=(_FakeTurn(0.0, "Speaker 1", "word " * 200),))
    composite = CompositeVideoTransport(
        inner, max_frames=2, transcriber=transcriber, max_transcript_chars=120
    )

    async for _ in composite.stream(_video_request(video)):
        pass

    sent_text = inner.requests[0].history[0].api_content or ""
    assert "[transcript truncated]" in sent_text


def test_video_transport_for_uses_injected_or_resolved_transcriber() -> None:
    video_models.save_server("http://127.0.0.1:11434/v1", "qwen2.5vl:7b")
    resolved = _FakeTranscriber()
    explicit = _FakeTranscriber()
    seen_dbs: list[sqlite3.Connection] = []

    def resolver(db: sqlite3.Connection) -> _FakeTranscriber:
        seen_dbs.append(db)
        return resolved

    video_composite.use_transcriber_resolver(resolver)
    try:
        with closing(connect()) as db:
            from_resolver = video_transport_for(
                "watchVideo", profile="test", database=db, clock=lambda: datetime.now(UTC)
            )
            from_explicit = video_transport_for(
                "watchVideo",
                profile="test",
                database=db,
                clock=lambda: datetime.now(UTC),
                transcriber=explicit,
            )
            assert isinstance(from_resolver, CompositeVideoTransport)
            assert from_resolver.transcriber is resolved
            assert seen_dbs == [db]
            assert isinstance(from_explicit, CompositeVideoTransport)
            assert from_explicit.transcriber is explicit
    finally:
        video_composite.use_transcriber_resolver(None)


@pytest.mark.anyio
async def test_composite_transport_explains_youtube_links_need_native_gemini() -> None:
    inner = _FakeVisionTransport()
    composite = CompositeVideoTransport(inner)
    request = ModelRequest(
        instructions="Describe the video.",
        history=(
            Message(
                role="user",
                content="Watch this.",
                pictures=(Picture(YOUTUBE_LINK, "https://youtu.be/dQw4w9WgXcQ"),),
            ),
        ),
        tools=(),
        effort="low",
        answer_tokens=512,
        reasoning_summary="none",
        cache_scope="test",
        runs_own=False,
    )

    with pytest.raises(ModelError, match="native video model"):
        async for _ in composite.stream(request):
            pass


def test_webm_keeps_audio_classification_while_mp4_is_video() -> None:
    webm_kind = message_files.kind_of("recording.webm", "video/webm")
    mp4_kind = message_files.kind_of("recording.mp4", "video/mp4")

    assert webm_kind is not None and webm_kind.word == "Audio"
    assert message_files.media_type_of("recording.webm", "video/webm") == "audio/webm"
    assert mp4_kind is not None and mp4_kind.word == "Video"
    assert message_files.media_type_of("recording.mp4", "video/mp4") == "video/mp4"
