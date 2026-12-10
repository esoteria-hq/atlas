"""Universal composite video understanding: extract timestamped JPEG keyframes with ffmpeg and
send them alongside Atlas's speech transcript to any vision-capable cloud or local model."""

import asyncio
import base64
import contextlib
import mimetypes
import shutil
import sqlite3
import subprocess
import tempfile
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from atlas import paths, provider_keys, video_models
from atlas.harness import own_model
from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.model_call_limits import Heard
from atlas.harness.model_errors import ModelError
from atlas.harness.openai_transport import REASONING_HEADROOM_TOKENS, ModelRequest, StreamPart
from atlas.harness.request_size import IMAGE_TOKENS, input_tokens
from atlas.model_providers import ServerModel
from atlas.pictures import YOUTUBE_LINK, Picture
from atlas.store.sessions import Message
from atlas.tools.registry import VIDEO_TYPES

DEFAULT_MAX_FRAMES = 12
DEFAULT_MAX_WIDTH = 1024
_FFMPEG_TIMEOUT = 120
_YOUTUBE_NEEDS_GEMINI = (
    "Direct YouTube links require a native Google Gemini video model in Settings › Models › Video."
    " To watch with your current video model, download or attach the video file instead."
)


@dataclass(frozen=True)
class VideoFrame:
    """One sampled video frame: its timestamp in seconds, MIME type, and base64-encoded bytes."""

    timestamp: float
    media_type: str
    data: str


def _clock(seconds: float) -> str:
    whole = max(0, int(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def _probe_duration(video: Path) -> float | None:
    ffprobe = shutil.which("ffprobe", path=paths.PROGRAMS)
    if ffprobe is None:
        return None
    try:
        measured = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video),
            ],
            capture_output=True,
            text=True,
            timeout=_FFMPEG_TIMEOUT,
            check=False,
            env=paths.program_environment(),
        )
        duration = float(measured.stdout.strip())
        return duration if duration > 0 else None
    except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
        return None


def extract_frames(
    content: bytes,
    suffix: str = ".mp4",
    *,
    max_frames: int = DEFAULT_MAX_FRAMES,
    max_width: int = DEFAULT_MAX_WIDTH,
) -> tuple[float | None, list[VideoFrame]]:
    """Sample up to `max_frames` evenly spaced JPEG frames from `content` using ffmpeg."""
    ffmpeg = shutil.which("ffmpeg", path=paths.PROGRAMS)
    if ffmpeg is None:
        raise ModelError(
            "Atlas needs ffmpeg installed to watch videos with a vision model. Install ffmpeg or"
            " choose Google Gemini in Settings › Models › Video.",
            retryable=False,
        )
    with tempfile.TemporaryDirectory(prefix="atlas-vframes-") as folder:
        source = Path(folder) / ("video" + (suffix if suffix.startswith(".") else f".{suffix}"))
        source.write_bytes(content)
        duration = _probe_duration(source)
        count = max(1, max_frames)
        scale = f"scale='min({max_width},iw)':-2"
        if duration is None or duration <= 1.0:
            vf = scale
            target_count = 1
            step = 0.0
        else:
            target_count = count
            fps = target_count / duration
            vf = f"fps={fps:.6f},{scale}"
            step = duration / target_count
        pattern = Path(folder) / "frame_%03d.jpg"
        with contextlib.suppress(
            FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired
        ):
            subprocess.run(
                [
                    ffmpeg,
                    "-nostdin",
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    str(source),
                    "-vf",
                    vf,
                    "-frames:v",
                    str(target_count),
                    "-q:v",
                    "4",
                    str(pattern),
                ],
                check=True,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=_FFMPEG_TIMEOUT,
                env=paths.program_environment(),
            )
        frames: list[VideoFrame] = []
        for idx, out in enumerate(sorted(Path(folder).glob("frame_*.jpg"))):
            if out.stat().st_size > 0:
                ts = idx * step
                frames.append(
                    VideoFrame(
                        timestamp=ts,
                        media_type="image/jpeg",
                        data=base64.b64encode(out.read_bytes()).decode(),
                    )
                )
        if not frames:
            raise ModelError(
                "Atlas couldn't extract frames from this video for your vision model.",
                retryable=False,
            )
        return duration, frames


def _suffix_for(media_type: str) -> str:
    return mimetypes.guess_extension(media_type) or ".mp4"


class CompositeVideoTransport:
    """Wraps any vision-capable transport (OpenAI, Anthropic, OpenRouter, DeepSeek, Kimi, or a
    local model server) so `watchVideo` and `videoReview` work without Gemini."""

    reports_events = False

    def __init__(self, inner: Any, *, max_frames: int = DEFAULT_MAX_FRAMES) -> None:
        self._inner = inner
        self.model: str = str(getattr(inner, "model", ""))
        self._max_frames = max_frames

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def _frame_cap(self, request: ModelRequest) -> int:
        usable_fn = getattr(self._inner, "usable_tokens", None)
        if not callable(usable_fn):
            return self._max_frames
        usable = usable_fn(request.answer_tokens, REASONING_HEADROOM_TOKENS)
        if not isinstance(usable, int):
            return self._max_frames
        base = input_tokens(request)
        room = max(1, (usable - base) // IMAGE_TOKENS)
        return max(1, min(self._max_frames, room))

    async def stream(
        self, request: ModelRequest, *, heard: Heard = None
    ) -> AsyncGenerator[StreamPart]:
        frame_cap = self._frame_cap(request)
        rewritten: list[Message] = []
        for message in request.history:
            if not any(
                pic.media_type.startswith("video/") or pic.media_type == YOUTUBE_LINK
                for pic in message.pictures
            ):
                rewritten.append(message)
                continue
            new_pictures: list[Picture] = []
            notes: list[str] = []
            for pic in message.pictures:
                if pic.media_type == YOUTUBE_LINK:
                    raise ModelError(_YOUTUBE_NEEDS_GEMINI, retryable=False)
                if not pic.media_type.startswith("video/"):
                    new_pictures.append(pic)
                    continue
                raw = base64.b64decode(pic.data)
                duration, frames = await asyncio.to_thread(
                    extract_frames, raw, _suffix_for(pic.media_type), max_frames=frame_cap
                )
                timeline = ", ".join(
                    f"frame {i + 1} at {_clock(frame.timestamp)}" for i, frame in enumerate(frames)
                )
                length_note = f" (total length {_clock(duration)})" if duration else ""
                notes.append(
                    f"Video frames sampled in chronological order{length_note}. "
                    f"Frame timeline: {timeline}."
                )
                new_pictures.extend(Picture(frame.media_type, frame.data) for frame in frames)
            base_text = message.content if message.api_content is None else message.api_content
            joined = "\n\n".join([*([] if not base_text else [base_text]), *notes])
            rewritten.append(
                replace(
                    message,
                    api_content=joined,
                    pictures=tuple(new_pictures),
                )
            )
        adapted = replace(request, history=tuple(rewritten))
        async for part in self._inner.stream(adapted, heard=heard):
            yield part


def video_model_for(subagent_type: str | None) -> str | None:
    """The configured video model id when `subagent_type` is a video subagent, else None."""
    if subagent_type in VIDEO_TYPES and (chosen := video_models.in_use()) is not None:
        return chosen.model
    return None


def video_transport_for(
    subagent_type: str | None,
    *,
    profile: str,
    database: sqlite3.Connection,
    clock: Callable[[], datetime],
) -> Any | None:
    """Return the active video transport for a video subagent, or None to use the default route."""
    if subagent_type not in VIDEO_TYPES:
        return None
    chosen = video_models.in_use()
    if chosen is None:
        return None
    if chosen.provider.id == "gemini":
        key = provider_keys.value("GEMINI_API_KEY")
        return GeminiTransport(
            key, model=chosen.model, profile=profile, database=database, clock=clock
        )
    if chosen.provider.id == "model-server":
        local = video_models.server()
        if local is None:
            return None
        key = provider_keys.value(video_models.SERVER_KEY_NAME) or ""
        inner = own_model.transport_for(
            "model-server",
            chosen.model,
            key,
            profile=profile,
            database=database,
            clock=clock,
            server=ServerModel(address=local.address, window=None, acts=False, sees=True),
        )
        return CompositeVideoTransport(inner)
    key = (provider_keys.value(chosen.key) if chosen.key else None) or ""
    inner = own_model.transport_for(
        chosen.provider.id, chosen.model, key, profile=profile, database=database, clock=clock
    )
    return CompositeVideoTransport(inner)
