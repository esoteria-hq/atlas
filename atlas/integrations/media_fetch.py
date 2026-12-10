"""Universal web media and podcast fetcher backed by `yt-dlp` with `PublicOnly` SSRF guards,
bounded file sizes, and strict timeouts."""

import asyncio
import contextlib
import mimetypes
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx

from atlas import paths
from atlas.integrations import public_address
from atlas.integrations.public_address import LookUp, NotPublic, PublicOnly

type MediaMode = Literal["audio", "video"]

DEFAULT_MAX_AUDIO_BYTES = 200 * 1024 * 1024
DEFAULT_MAX_VIDEO_BYTES = 500 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 180.0

_WEB_MEDIA_HOSTS = frozenset(
    {
        "youtube.com",
        "youtu.be",
        "music.youtube.com",
        "vimeo.com",
        "player.vimeo.com",
        "loom.com",
        "x.com",
        "twitter.com",
        "soundcloud.com",
        "on.soundcloud.com",
        "tiktok.com",
        "twitch.tv",
        "clips.twitch.tv",
        "dailymotion.com",
        "bandcamp.com",
        "mixcloud.com",
        "rumble.com",
        "podcasts.apple.com",
        "overcast.fm",
        "pocketcasts.com",
        "pca.st",
        "share.transistor.fm",
        "buzzsprout.com",
        "podbean.com",
        "spotify.com",
        "open.spotify.com",
    }
)
_DIRECT_AUDIO_ENDINGS = (
    ".mp3",
    ".m4a",
    ".wav",
    ".aac",
    ".ogg",
    ".oga",
    ".opus",
    ".flac",
    ".webm",
)
_DIRECT_VIDEO_ENDINGS = (".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi")
_MEDIA_TYPES = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/opus",
    ".flac": "audio/flac",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
}
_IGNORED_ENDINGS = (".part", ".ytdl", ".temp", ".tmp", ".json", ".description", ".jpg", ".webp")
_MISSING_BINARY = (
    "Atlas needs yt-dlp installed to fetch media from web pages (YouTube, Vimeo, Loom, X, "
    "SoundCloud, or podcast pages). Install yt-dlp or pass a direct audio or video file instead."
)


class MediaFetchError(ValueError):
    """Fetching or extracting web media failed; message is user-facing."""


@dataclass(frozen=True)
class FetchedMedia:
    """One media file downloaded from a public web page or podcast link."""

    name: str
    media_type: str
    content: bytes
    source_url: str = ""


class _ValidateOnly(httpx.AsyncBaseTransport):
    """Accepts a request after `PublicOnly` finishes scheme, host, and DNS checks."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, request=request)


def yt_dlp_binary() -> str | None:
    """Path to `yt-dlp` on the engine's program PATH; tests monkeypatch this."""
    return shutil.which("yt-dlp", path=paths.PROGRAMS)


def ffmpeg_binary() -> str | None:
    """Path to `ffmpeg` on the engine's program PATH; tests monkeypatch this."""
    return shutil.which("ffmpeg", path=paths.PROGRAMS)


def is_web_media_host(url: str) -> bool:
    """Whether `url` targets a known web media or podcast hosting domain."""
    host = (urlsplit(url).hostname or "").strip(".").lower()
    if not host:
        return False
    if host in _WEB_MEDIA_HOSTS:
        return True
    return any(host.endswith(f".{known}") for known in _WEB_MEDIA_HOSTS)


def is_direct_audio_url(url: str) -> bool:
    """Whether `url` looks like a direct audio file link by path extension."""
    path = urlsplit(url).path.lower()
    return path.endswith(_DIRECT_AUDIO_ENDINGS)


def is_web_media_url(url: str) -> bool:
    """Whether `url` is a web media page rather than a direct audio or video file link."""
    if is_web_media_host(url):
        return True
    path = urlsplit(url).path.lower()
    return not path.endswith(_DIRECT_AUDIO_ENDINGS) and not path.endswith(_DIRECT_VIDEO_ENDINGS)


async def _check_public_url(url: str, *, look_up: LookUp = public_address.look_up) -> str:
    """Verify `url` is an HTTPS URL on a public host with no embedded credentials using
    `PublicOnly`. Raises `MediaFetchError` if refused or unreachable."""
    clean = url.strip()
    if not clean:
        raise MediaFetchError("Provide a public HTTPS media URL.")
    parsed = urlsplit(clean)
    if parsed.scheme != "https":
        raise MediaFetchError("Media links must start with https://.")
    if parsed.username is not None or parsed.password is not None:
        raise MediaFetchError("Leave any username or password out of media links.")
    if not parsed.hostname:
        raise MediaFetchError("That media link has no host Atlas can read.")
    guard = PublicOnly(_ValidateOnly(), look_up=look_up)
    try:
        await guard.handle_async_request(httpx.Request("HEAD", clean))
    except NotPublic as refused:
        raise MediaFetchError(str(refused)) from refused
    except httpx.HTTPError as error:
        raise MediaFetchError(f"Atlas couldn't resolve that media link: {error}") from error
    return clean


def _build_command(
    binary: str,
    url: str,
    out_template: Path,
    *,
    mode: MediaMode,
    max_bytes: int,
    has_ffmpeg: bool,
) -> list[str]:
    cmd = [
        binary,
        "--no-playlist",
        "--no-warnings",
        "--no-progress",
        "--restrict-filenames",
        "--max-filesize",
        str(max_bytes),
        "--socket-timeout",
        "30",
        "-o",
        str(out_template),
    ]
    if mode == "audio":
        if has_ffmpeg:
            cmd += ["-f", "bestaudio/best", "-x", "--audio-format", "mp3", "--audio-quality", "64K"]
        else:
            cmd += [
                "-f",
                "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio[ext=opus]/bestaudio/best",
            ]
    else:
        cmd += [
            "-f",
            "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/"
            "best[height<=720][ext=mp4]/best[ext=mp4]/best",
            "--merge-output-format",
            "mp4",
        ]
    cmd += ["--", url]
    return cmd


def _media_type_for(file: Path, mode: MediaMode) -> str:
    suffix = file.suffix.lower()
    if suffix == ".webm":
        return "audio/webm" if mode == "audio" else "video/webm"
    if suffix in _MEDIA_TYPES:
        return _MEDIA_TYPES[suffix]
    guessed = mimetypes.guess_type(file.name)[0] or ""
    if guessed.startswith(("audio/", "video/")):
        return guessed
    return "audio/mpeg" if mode == "audio" else "video/mp4"


def _pick_output(folder: Path) -> Path | None:
    candidates = [
        each
        for each in sorted(folder.iterdir())
        if each.is_file() and not each.name.lower().endswith(_IGNORED_ENDINGS)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda each: each.stat().st_size)


async def fetch_media(
    url: str,
    *,
    mode: MediaMode = "audio",
    max_bytes: int | None = None,
    within_s: float = DEFAULT_TIMEOUT_SECONDS,
    look_up: LookUp = public_address.look_up,
) -> FetchedMedia:
    """Download bounded audio or video from a public web media URL using `yt-dlp`.

    Validates SSRF safety via `PublicOnly` before spawning `yt-dlp`, enforces `max_bytes` and
    `within_s`, and raises `MediaFetchError` with a clear message on any failure.
    """
    clean = await _check_public_url(url, look_up=look_up)
    binary = yt_dlp_binary()
    if binary is None:
        raise MediaFetchError(_MISSING_BINARY)
    cap = max_bytes or (DEFAULT_MAX_AUDIO_BYTES if mode == "audio" else DEFAULT_MAX_VIDEO_BYTES)
    with tempfile.TemporaryDirectory(prefix="atlas-media-") as folder:
        root = Path(folder)
        cmd = _build_command(
            binary,
            clean,
            root / "media.%(ext)s",
            mode=mode,
            max_bytes=cap,
            has_ffmpeg=ffmpeg_binary() is not None,
        )
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=paths.program_environment(),
            )
        except OSError as error:
            raise MediaFetchError(f"Atlas couldn't start yt-dlp: {error}") from error
        try:
            _, raw_err = await asyncio.wait_for(proc.communicate(), timeout=within_s)
        except TimeoutError as error:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            with contextlib.suppress(Exception):
                await proc.communicate()
            raise MediaFetchError(
                f"Fetching media from {clean} timed out after {int(within_s)} seconds."
            ) from error
        if proc.returncode != 0:
            detail = raw_err.decode(errors="replace").strip().splitlines()
            reason = detail[-1][:300] if detail else f"exit code {proc.returncode}"
            raise MediaFetchError(f"Atlas couldn't extract media from {clean}: {reason}")
        output = _pick_output(root)
        if output is None:
            raise MediaFetchError(
                f"Atlas couldn't extract a {mode} file from {clean} (it may exceed the "
                f"{cap // 1_000_000} MB limit or require a sign-in)."
            )
        size = output.stat().st_size
        if size == 0:
            raise MediaFetchError(f"The extracted {mode} file from {clean} is empty.")
        if size > cap:
            raise MediaFetchError(
                f"The extracted {mode} file is bigger than {cap // 1_000_000} MB."
            )
        return FetchedMedia(
            name=output.name,
            media_type=_media_type_for(output, mode),
            content=output.read_bytes(),
            source_url=clean,
        )
