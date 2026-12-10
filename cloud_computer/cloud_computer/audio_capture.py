"""Virtual PulseAudio sink detection and bounded ffmpeg audio capture."""

import asyncio
import os
import re
import shutil
import signal
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

type AudioFormat = Literal["mp3", "opus"]

DEFAULT_AUDIO_SECONDS = 30
MAX_AUDIO_SECONDS = 300
DEFAULT_MAX_AUDIO_BYTES = 25_000_000
MAX_AUDIO_BYTES = 50_000_000
MIN_AUDIO_BYTES = 10_000
DEFAULT_SILENCE_DB = -50.0
_PREFERRED_SINK = "atlas_sink"
_SINK_NAME = re.compile(r"^[A-Za-z0-9_.:@-]+$")


@dataclass(frozen=True, slots=True)
class AudioSink:
    """An active PulseAudio sink and its monitor capture source."""

    name: str
    monitor: str


def _normalize_sink(raw: str | None) -> AudioSink | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned or cleaned.startswith("-") or not _SINK_NAME.fullmatch(cleaned):
        return None
    if cleaned.endswith(".monitor"):
        name = cleaned.removesuffix(".monitor")
        if not name:
            return None
        return AudioSink(name=name, monitor=cleaned)
    return AudioSink(name=cleaned, monitor=f"{cleaned}.monitor")


def _probe_pactl_sink() -> AudioSink | None:
    pactl = shutil.which("pactl")
    if not pactl:
        return None
    try:
        result = subprocess.run(
            [pactl, "list", "short", "sinks"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=2,
            check=False,
            text=True,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    null_sink: AudioSink | None = None
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        candidate = _normalize_sink(parts[1])
        if candidate is None:
            continue
        if candidate.name == _PREFERRED_SINK:
            return candidate
        if "null-sink" in parts[2] and null_sink is None:
            null_sink = candidate
    return null_sink


def active_audio_sink(
    env: Mapping[str, str] | None = None, *, probe_pactl: bool = True
) -> AudioSink | None:
    """Resolve an active virtual audio sink from environment or PulseAudio (`pactl`)."""
    source = os.environ if env is None else env
    for variable in ("ATLAS_AUDIO_SINK", "PULSE_SINK"):
        if (sink := _normalize_sink(source.get(variable))) is not None:
            return sink
    return _probe_pactl_sink() if probe_pactl else None


@dataclass(frozen=True)
class AudioCaptureOptions:
    """Format, size, and optional silence-stop limits for an `ffmpeg` audio capture."""

    audio_format: AudioFormat = "mp3"
    max_bytes: int = DEFAULT_MAX_AUDIO_BYTES
    silence_seconds: float | None = None
    silence_db: float = DEFAULT_SILENCE_DB


def audio_capture_arguments(
    monitor: str,
    seconds: int,
    output: Path,
    options: AudioCaptureOptions | None = None,
) -> list[str]:
    """Bounded `ffmpeg` command capturing a PulseAudio monitor source into mp3 or opus."""
    opts = options or AudioCaptureOptions()
    if not monitor or monitor.startswith("-") or not _SINK_NAME.fullmatch(monitor):
        raise ValueError("Audio capture monitor source name is invalid.")
    if not 1 <= seconds <= MAX_AUDIO_SECONDS:
        raise ValueError(f"Audio capture duration must be between 1 and {MAX_AUDIO_SECONDS}s.")
    if not MIN_AUDIO_BYTES <= opts.max_bytes <= MAX_AUDIO_BYTES:
        raise ValueError(
            f"Audio capture size limit must be between {MIN_AUDIO_BYTES} and {MAX_AUDIO_BYTES}."
        )
    arguments = [
        "/usr/bin/ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "pulse",
        "-i",
        monitor,
        "-t",
        str(seconds),
        "-ac",
        "1",
    ]
    if opts.silence_seconds is not None and opts.silence_seconds > 0:
        arguments.extend(
            [
                "-af",
                (
                    f"silenceremove=stop_periods=1:stop_duration={opts.silence_seconds:g}"
                    f":stop_threshold={opts.silence_db:g}dB"
                ),
            ]
        )
    if opts.audio_format == "opus":
        arguments.extend(["-ar", "48000", "-c:a", "libopus", "-b:a", "48k"])
        container = "ogg"
    else:
        arguments.extend(["-ar", "44100", "-c:a", "libmp3lame", "-b:a", "64k"])
        container = "mp3"
    arguments.extend(["-fs", str(opts.max_bytes), "-f", container, str(output)])
    return arguments


def audio_capture_fd_arguments(
    monitor: str,
    seconds: int,
    descriptor: int,
    options: AudioCaptureOptions | None = None,
) -> list[str]:
    """Bounded `ffmpeg` capture writing directly to an already opened file descriptor."""
    return audio_capture_arguments(
        monitor,
        seconds,
        Path(f"/proc/self/fd/{descriptor}"),
        options=options,
    )


def valid_audio(content: bytes) -> bool:
    """Whether `content` is a bounded, readable audio file with at least one audio packet."""
    if not content or len(content) > MAX_AUDIO_BYTES:
        return False
    try:
        result = subprocess.run(
            [
                "/usr/bin/ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-read_intervals",
                "%+#1",
                "-show_entries",
                "packet=size",
                "-of",
                "csv=p=0",
                "-i",
                "pipe:0",
            ],
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        return result.returncode == 0 and bool(result.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return False


def audio_seconds(path: Path) -> float | None:
    """Duration in seconds of a finished audio file, or None when missing or unreadable."""
    if not path.exists():
        return None
    try:
        result = subprocess.run(
            [
                "/usr/bin/ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                str(path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
            text=True,
        )
        seconds = float(result.stdout.strip())
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return seconds if result.returncode == 0 and seconds > 0 else None


async def stop_audio_process(
    process: asyncio.subprocess.Process, *, grace_seconds: float = 10.0
) -> bool:
    """Stop `ffmpeg` cleanly with SIGINT so container trailers flush; kill on timeout."""
    if process.returncode is not None:
        return True
    try:
        process.send_signal(signal.SIGINT)
    except ProcessLookupError:
        return True
    try:
        async with asyncio.timeout(grace_seconds):
            await process.wait()
    except TimeoutError:
        process.kill()
        await process.wait()
        return False
    else:
        return True
