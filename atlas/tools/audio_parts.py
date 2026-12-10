"""Audio downsampling (64 kbps mono MP3) and time-chunking via ffmpeg so 1-4 hour recordings
stay within speech transcriber and native audio model size and duration limits."""

import asyncio
import mimetypes
import shutil
import subprocess
import tempfile
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

from atlas import paths
from atlas.tools.services import Transcriber

# 20-minute chunks at 64 kbps mono MP3 are ~9.6 MB, safely under 20-25 MB provider caps.
CHUNK_SECONDS = 20 * 60
COMPACT_BYTES = 20_000_000
DEFAULT_BITRATE = "64k"
_FFMPEG_TIMEOUT = 300
_STREAM_CHUNK_BYTES = 1024 * 1024
_NO_WORDS = "No words were heard on this recording."


@dataclass(frozen=True)
class AudioChunk:
    """One bounded segment of audio: its span in the full recording (seconds), MIME type, bytes."""

    starts: float
    ends: float
    media_type: str
    content: bytes


def available() -> bool:
    """Whether ffmpeg and ffprobe are available on the engine's program PATH."""
    return all(shutil.which(name, path=paths.PROGRAMS) for name in ("ffmpeg", "ffprobe"))


def clock(seconds: float) -> str:
    """Format `seconds` as `h:mm:ss`."""
    whole = max(0, int(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}"


def _suffix_for(media_type: str) -> str:
    known = {
        "audio/mpeg": ".mp3",
        "audio/mp3": ".mp3",
        "audio/mp4": ".m4a",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/ogg": ".ogg",
        "audio/opus": ".opus",
        "audio/flac": ".flac",
        "audio/aac": ".aac",
        "audio/webm": ".webm",
        "video/mp4": ".mp4",
        "video/webm": ".webm",
        "video/quicktime": ".mov",
    }
    return known.get(media_type.lower()) or mimetypes.guess_extension(media_type) or ".mp3"


def _probe_file(file: Path) -> float | None:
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
                str(file),
            ],
            capture_output=True,
            text=True,
            timeout=_FFMPEG_TIMEOUT,
            check=False,
            env=paths.program_environment(),
        )
        duration = float(measured.stdout.strip())
    except (FileNotFoundError, subprocess.TimeoutExpired, ValueError):
        return None
    else:
        return duration if duration > 0 else None


def probe_duration(content: bytes, media_type: str = "audio/mpeg") -> float | None:
    """Measure the duration in seconds of `content` using ffprobe, or None if unavailable."""
    if not available():
        return None
    with tempfile.TemporaryDirectory(prefix="atlas-audio-probe-") as folder:
        source = Path(folder) / ("input" + _suffix_for(media_type))
        source.write_bytes(content)
        return _probe_file(source)


def downsample_mp3(
    content: bytes, media_type: str = "audio/mpeg", *, bitrate: str = DEFAULT_BITRATE
) -> bytes:
    """Transcode `content` (audio or video track) to compact mono MP3 at `bitrate` using ffmpeg."""
    ffmpeg = shutil.which("ffmpeg", path=paths.PROGRAMS)
    if ffmpeg is None:
        raise ValueError("Atlas needs ffmpeg installed to downsample or extract audio.")
    with tempfile.TemporaryDirectory(prefix="atlas-audio-ds-") as folder:
        source = Path(folder) / ("input" + _suffix_for(media_type))
        output = Path(folder) / "output.mp3"
        source.write_bytes(content)
        try:
            subprocess.run(
                [
                    ffmpeg,
                    "-nostdin",
                    "-y",
                    "-loglevel",
                    "error",
                    "-i",
                    str(source),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "22050",
                    "-b:a",
                    bitrate,
                    "-f",
                    "mp3",
                    str(output),
                ],
                check=True,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=_FFMPEG_TIMEOUT,
                env=paths.program_environment(),
            )
        except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as err:
            raise ValueError(f"Atlas couldn't downsample this audio with ffmpeg: {err}") from err
        result = output.read_bytes() if output.is_file() else b""
        if not result:
            raise ValueError("Atlas couldn't extract an audio track from this file.")
        return result


def compact_if_large(
    content: bytes, media_type: str, *, max_bytes: int = COMPACT_BYTES
) -> tuple[str, bytes]:
    """Return `(media_type, content)` downsampled to 64 kbps mono MP3 when it exceeds `max_bytes`
    or is a video container, keeping small native audio unchanged."""
    is_audio = media_type.lower().startswith("audio/")
    if is_audio and len(content) <= max_bytes:
        return media_type, content
    if not available():
        if not is_audio:
            raise ValueError("Atlas needs ffmpeg installed to extract audio from this video.")
        return media_type, content
    smaller = downsample_mp3(content, media_type)
    if is_audio and len(smaller) >= len(content):
        return media_type, content
    return "audio/mpeg", smaller


def _segment_mp3(source: Path, folder: Path, seconds: float, bitrate: str) -> list[AudioChunk]:
    ffmpeg = shutil.which("ffmpeg", path=paths.PROGRAMS)
    if ffmpeg is None:
        return []
    for old in folder.glob("part-*.mp3"):
        old.unlink()
    pattern = folder / "part-%03d.mp3"
    try:
        subprocess.run(
            [
                ffmpeg,
                "-nostdin",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(source),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "22050",
                "-b:a",
                bitrate,
                "-f",
                "segment",
                "-segment_time",
                str(seconds),
                "-reset_timestamps",
                "1",
                str(pattern),
            ],
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=_FFMPEG_TIMEOUT,
            env=paths.program_environment(),
        )
    except (FileNotFoundError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return []
    found: list[AudioChunk] = []
    starts = 0.0
    for each in sorted(folder.glob("part-*.mp3")):
        data = each.read_bytes()
        if not data:
            continue
        duration = _probe_file(each) or seconds
        found.append(AudioChunk(starts, starts + duration, "audio/mpeg", data))
        starts += duration
    return found


def chunk_audio(
    content: bytes,
    media_type: str = "audio/mpeg",
    *,
    chunk_seconds: float = CHUNK_SECONDS,
    max_bytes: int = COMPACT_BYTES,
    bitrate: str = DEFAULT_BITRATE,
) -> list[AudioChunk]:
    """Split long or oversized audio into 64 kbps mono MP3 chunks bounded by `chunk_seconds` and
    `max_bytes`. Short audio already within both limits is returned unchanged as one chunk."""
    is_audio = media_type.lower().startswith("audio/")
    if not available():
        if is_audio and len(content) <= max_bytes:
            return [AudioChunk(0.0, 0.0, media_type, content)]
        raise ValueError(
            "This audio exceeds the single-request limit and ffmpeg is not available to split it."
        )
    with tempfile.TemporaryDirectory(prefix="atlas-audio-chunk-") as folder:
        root = Path(folder)
        source = root / ("input" + _suffix_for(media_type))
        source.write_bytes(content)
        duration = _probe_file(source)
        if (
            is_audio
            and len(content) <= max_bytes
            and (duration is None or duration <= chunk_seconds)
        ):
            return [AudioChunk(0.0, duration or 0.0, media_type, content)]
        seconds = float(chunk_seconds)
        for _ in range(6):
            found = _segment_mp3(source, root, seconds, bitrate)
            if not found:
                raise ValueError("Atlas couldn't split this audio into chunks with ffmpeg.")
            if all(len(part.content) <= max_bytes for part in found):
                return found
            seconds = max(30.0, seconds / 2.0)
        raise ValueError("Atlas couldn't split this audio into chunks under the size limit.")


async def _iter_bytes(data: bytes) -> AsyncIterator[bytes]:
    for offset in range(0, len(data), _STREAM_CHUNK_BYTES):
        yield data[offset : offset + _STREAM_CHUNK_BYTES]


@dataclass(frozen=True)
class ChunkOptions:
    """Duration and byte ceilings used when splitting long audio before transcription."""

    chunk_seconds: float = CHUNK_SECONDS
    max_bytes: int = COMPACT_BYTES


async def transcribe_audio(
    transcriber: Transcriber,
    content: bytes,
    media_type: str,
    *,
    about: str | None = None,
    options: ChunkOptions | None = None,
) -> tuple[str, float, int]:
    """Transcribe short or multi-hour audio, chunking with ffmpeg when needed and offsetting
    timestamps across chunks. Returns `(formatted_transcript, total_seconds, speaker_count)`."""
    opts = options or ChunkOptions()
    chunks = await asyncio.to_thread(
        chunk_audio,
        content,
        media_type,
        chunk_seconds=opts.chunk_seconds,
        max_bytes=opts.max_bytes,
    )
    lines: list[str] = []
    total_seconds = 0.0
    max_speakers = 0
    for idx, part in enumerate(chunks, start=1):
        label = f"{about}#part{idx}" if about and len(chunks) > 1 else about
        heard = await transcriber.transcribe(
            _iter_bytes(part.content), part.media_type, about=label
        )
        lines.extend(
            f"{turn.speaker} ({clock(turn.at_sec + part.starts)}): {turn.text}"
            for turn in heard.turns
        )
        chunk_end = part.starts + (heard.seconds or (part.ends - part.starts))
        total_seconds = max(total_seconds, part.ends, chunk_end)
        max_speakers = max(max_speakers, heard.speakers)
    return ("\n".join(lines) or _NO_WORDS), total_seconds, max_speakers
