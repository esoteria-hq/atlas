"""Bounded encoder-output validation before a saved Screen recording is published, and the
screen grab a teaching recording makes."""

import subprocess
from pathlib import Path


def valid_video(content: bytes) -> bool:
    if not content or len(content) > 50_000_000:
        return False
    try:
        result = subprocess.run(
            [
                "/usr/bin/ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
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


def encoder_arguments(descriptor: int) -> list[str]:
    return [
        "/usr/bin/ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "-framerate",
        "2",
        "-i",
        "pipe:0",
        "-an",
        "-vf",
        "scale=1280:-2",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "28",
        "-movflags",
        "frag_keyframe+empty_moov+default_base_moof",
        "-fs",
        "49000000",
        "-f",
        "mp4",
        f"/proc/self/fd/{descriptor}",
    ]


def screen_recording_arguments(display: str, seconds: int, output: Path) -> list[str]:
    """ffmpeg grabbing an X display as Grok Bot's teach recording does: 15 frames a second, H.264,
    no sound, stopping by itself after `seconds`; SIGINT stops it sooner with the file closed."""
    return [
        "/usr/bin/ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "x11grab",
        "-framerate",
        "15",
        "-i",
        display,
        "-t",
        str(seconds),
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-g",
        "75",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(output),
    ]


def video_seconds(path: Path) -> float | None:
    """How long a finished video plays, or None when it isn't one a model can watch (missing,
    unreadable, or shorter than half a second)."""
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
    return seconds if result.returncode == 0 and seconds >= 0.5 else None
