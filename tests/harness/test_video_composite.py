"""CompositeVideoTransport (keyframes -> any vision LLM) and video/webm classification."""

import base64
import shutil
import subprocess
import tempfile
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest

from atlas.harness.model_errors import ModelError
from atlas.harness.openai_transport import ModelReply, ModelRequest, StreamPart, TextDelta
from atlas.harness.video_composite import CompositeVideoTransport, extract_frames
from atlas.pictures import YOUTUBE_LINK, Picture
from atlas.store import message_files
from atlas.store.sessions import Message


def _make_sample_mp4() -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None, "ffmpeg is required for composite video tests"
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "sample.mp4"
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=320x240:d=2",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(out),
            ],
            check=True,
        )
        return out.read_bytes()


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


def test_extract_frames_returns_jpeg_keyframes_with_timestamps() -> None:
    video = _make_sample_mp4()
    duration, frames = extract_frames(video, ".mp4", max_frames=4)

    assert duration is not None and duration >= 1.5
    assert 1 <= len(frames) <= 4
    assert all(frame.media_type == "image/jpeg" for frame in frames)
    assert all(base64.b64decode(frame.data).startswith(b"\xff\xd8") for frame in frames)


@pytest.mark.anyio
async def test_composite_transport_converts_video_to_frames_for_any_vision_model() -> None:
    video = _make_sample_mp4()
    inner = _FakeVisionTransport()
    composite = CompositeVideoTransport(inner, max_frames=4)
    request = ModelRequest(
        instructions="Describe the video.",
        history=(
            Message(
                role="user",
                content="What color is the video?",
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

    reply: ModelReply | None = None
    async for part in composite.stream(request):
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

    with pytest.raises(ModelError, match="Google Gemini"):
        async for _ in composite.stream(request):
            pass


def test_webm_classification_respects_video_media_type() -> None:
    video_kind = message_files.kind_of("recording.webm", "video/webm")
    audio_kind = message_files.kind_of("voice.webm", "audio/webm")

    assert video_kind is not None and video_kind.word == "Video"
    assert message_files.media_type_of("recording.webm", "video/webm") == "video/webm"
    assert audio_kind is not None and audio_kind.word == "Audio"
    assert message_files.media_type_of("voice.webm", "audio/webm") == "audio/webm"
