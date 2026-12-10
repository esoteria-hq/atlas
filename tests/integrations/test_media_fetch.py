"""Tests for `atlas.integrations.media_fetch` (yt-dlp wrapper, PublicOnly SSRF guard, bounds)
and `atlas.integrations.audio_providers` Gemini Files API resumable upload + poll + cleanup."""

import json
import os
import stat
from pathlib import Path
from typing import Any

import httpx2
import pytest

from atlas import audio_models
from atlas.integrations import audio_providers, media_fetch

pytestmark = pytest.mark.anyio


async def _public_dns(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


async def _private_dns(host: str, port: int) -> list[str]:
    return ["10.0.0.15"]


def _make_fake_ytdlp(folder: Path, script: str) -> str:
    target = folder / "fake-yt-dlp"
    target.write_text("#!/usr/bin/env python3\n" + script, encoding="utf-8")
    target.chmod(target.stat().st_mode | stat.S_IXUSR)
    return str(target)


async def test_missing_ytdlp_returns_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(media_fetch, "yt_dlp_binary", lambda: None)
    with pytest.raises(media_fetch.MediaFetchError, match="yt-dlp"):
        await media_fetch.fetch_media(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            mode="audio",
            look_up=_public_dns,
        )


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com/talk",
        "https://user:pass@example.com/talk",
        "https://localhost/talk",
        "https://127.0.0.1/talk",
        "https://169.254.169.254/latest/meta-data",
        "https://intranet/talk",
    ],
)
async def test_ssrf_blocks_non_public_urls_before_running_ytdlp(
    monkeypatch: pytest.MonkeyPatch, bad_url: str
) -> None:
    invoked = False

    def fail_if_called() -> str:
        nonlocal invoked
        invoked = True
        return "/usr/bin/false"

    monkeypatch.setattr(media_fetch, "yt_dlp_binary", fail_if_called)
    with pytest.raises(media_fetch.MediaFetchError):
        await media_fetch.fetch_media(bad_url, mode="audio", look_up=_public_dns)
    assert not invoked


async def test_ssrf_blocks_private_dns_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(media_fetch, "yt_dlp_binary", lambda: "/usr/bin/false")
    with pytest.raises(media_fetch.MediaFetchError, match="private or local"):
        await media_fetch.fetch_media(
            "https://internal.example.com/podcast",
            mode="audio",
            look_up=_private_dns,
        )


async def test_fetch_media_audio_mode_extracts_bounded_mp3(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded = tmp_path / "args.json"
    fake = _make_fake_ytdlp(
        tmp_path,
        f"""
import json, sys
from pathlib import Path
args = sys.argv[1:]
Path({str(recorded)!r}).write_text(json.dumps(args))
out_idx = args.index("-o") + 1
target = Path(args[out_idx].replace("%(ext)s", "mp3"))
target.write_bytes(b"ID3bounded-podcast-mp3")
""",
    )
    monkeypatch.setattr(media_fetch, "yt_dlp_binary", lambda: fake)
    monkeypatch.setattr(media_fetch, "ffmpeg_binary", lambda: "/usr/bin/ffmpeg")

    fetched = await media_fetch.fetch_media(
        "https://www.youtube.com/watch?v=9hE5-98ZeCg",
        mode="audio",
        max_bytes=5_000_000,
        look_up=_public_dns,
    )
    assert fetched.media_type == "audio/mpeg"
    assert fetched.content == b"ID3bounded-podcast-mp3"
    assert fetched.name.endswith(".mp3")

    args = json.loads(recorded.read_text())
    assert "--no-playlist" in args
    assert "--max-filesize" in args and "5000000" in args
    assert "-x" in args and "mp3" in args and "64K" in args
    assert args[-2:] == ["--", "https://www.youtube.com/watch?v=9hE5-98ZeCg"]


async def test_fetch_media_video_mode_extracts_mp4(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _make_fake_ytdlp(
        tmp_path,
        """
import sys
from pathlib import Path
args = sys.argv[1:]
assert "--merge-output-format" in args and "mp4" in args
target = Path(args[args.index("-o") + 1].replace("%(ext)s", "mp4"))
target.write_bytes(b"\\x00\\x00\\x00\\x18ftypmp42demo")
""",
    )
    monkeypatch.setattr(media_fetch, "yt_dlp_binary", lambda: fake)

    fetched = await media_fetch.fetch_media(
        "https://vimeo.com/12345678",
        mode="video",
        max_bytes=10_000_000,
        look_up=_public_dns,
    )
    assert fetched.media_type == "video/mp4"
    assert fetched.content.startswith(b"\x00\x00\x00\x18ftypmp42")


async def test_fetch_media_enforces_size_cap_and_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oversized = _make_fake_ytdlp(
        tmp_path,
        """
import sys
from pathlib import Path
args = sys.argv[1:]
target = Path(args[args.index("-o") + 1].replace("%(ext)s", "mp3"))
target.write_bytes(b"x" * 2048)
""",
    )
    monkeypatch.setattr(media_fetch, "yt_dlp_binary", lambda: oversized)
    with pytest.raises(media_fetch.MediaFetchError, match="bigger than"):
        await media_fetch.fetch_media(
            "https://soundcloud.com/artist/track",
            mode="audio",
            max_bytes=1024,
            look_up=_public_dns,
        )

    sleeper = _make_fake_ytdlp(tmp_path, "import time; time.sleep(10)\n")
    monkeypatch.setattr(media_fetch, "yt_dlp_binary", lambda: sleeper)
    with pytest.raises(media_fetch.MediaFetchError, match="timed out"):
        await media_fetch.fetch_media(
            "https://soundcloud.com/artist/slow",
            mode="audio",
            within_s=0.2,
            look_up=_public_dns,
        )


def test_url_classification_helpers() -> None:
    assert media_fetch.is_web_media_host("https://www.youtube.com/watch?v=abc")
    assert media_fetch.is_web_media_host("https://youtu.be/abc")
    assert media_fetch.is_web_media_host("https://www.loom.com/share/abc")
    assert media_fetch.is_web_media_host("https://x.com/user/status/123")
    assert media_fetch.is_web_media_host("https://soundcloud.com/artist/ep1")
    assert not media_fetch.is_web_media_host("https://cdn.example.com/episode.mp3")
    assert media_fetch.is_direct_audio_url("https://cdn.example.com/episode.mp3")
    assert not media_fetch.is_web_media_url("https://cdn.example.com/episode.mp3")
    assert media_fetch.is_web_media_url("https://podcast.example.com/episodes/42")


async def test_gemini_resumable_upload_polls_and_cleans_up_for_large_audio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(audio_providers, "INLINE_MAX_BYTES", 32)
    monkeypatch.setattr(audio_providers, "POLL_SECONDS", 0.0)
    calls: list[tuple[str, str]] = []
    poll_count = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal poll_count
        calls.append((request.method, str(request.url)))
        url = str(request.url)
        if request.method == "POST" and url.endswith("/upload/v1beta/files"):
            assert request.headers["x-goog-upload-command"] == "start"
            return httpx2.Response(
                200,
                headers={"x-goog-upload-url": "https://upload.example/session-1"},
            )
        if request.method == "POST" and url == "https://upload.example/session-1":
            assert request.headers["x-goog-upload-command"] == "upload, finalize"
            return httpx2.Response(
                200,
                json={
                    "file": {
                        "name": "files/audio-123",
                        "uri": "https://generativelanguage.googleapis.com/v1beta/files/audio-123",
                        "state": "PROCESSING",
                    }
                },
            )
        if request.method == "GET" and url.endswith("/files/audio-123"):
            poll_count += 1
            state = "PROCESSING" if poll_count == 1 else "ACTIVE"
            return httpx2.Response(200, json={"name": "files/audio-123", "state": state})
        if request.method == "POST" and ":generateContent" in url:
            body: dict[str, Any] = json.loads(request.content)
            parts = body["contents"][0]["parts"]
            assert parts[1] == {
                "file_data": {
                    "mime_type": "audio/mpeg",
                    "file_uri": "https://generativelanguage.googleapis.com/v1beta/files/audio-123",
                }
            }
            return httpx2.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": "Two hosts discuss quarterly metrics."}]}}
                    ]
                },
            )
        if request.method == "DELETE" and url.endswith("/files/audio-123"):
            return httpx2.Response(200, json={})
        raise AssertionError(f"unexpected request: {request.method} {url}")

    monkeypatch.setattr(
        audio_providers,
        "http_client",
        lambda timeout=20.0: httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )

    answer = await audio_providers.listen(
        audio_models.GEMINI_FLASH,
        "gem-key",
        audio_providers.ListenInput(os.urandom(64), "audio/mpeg", "Summarize the discussion."),
    )
    assert answer == "Two hosts discuss quarterly metrics."
    assert poll_count == 2
    assert ("DELETE", "https://generativelanguage.googleapis.com/v1beta/files/audio-123") in calls


async def test_gemini_resumable_upload_deletes_file_when_processing_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(audio_providers, "INLINE_MAX_BYTES", 16)
    monkeypatch.setattr(audio_providers, "POLL_SECONDS", 0.0)
    deleted: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        if request.method == "POST" and url.endswith("/upload/v1beta/files"):
            return httpx2.Response(200, headers={"x-goog-upload-url": "https://upload.example/s2"})
        if request.method == "POST" and url == "https://upload.example/s2":
            return httpx2.Response(
                200,
                json={"file": {"name": "files/bad-99", "uri": "https://g/f/99", "state": "FAILED"}},
            )
        if request.method == "DELETE":
            deleted.append(url)
            return httpx2.Response(200, json={})
        raise AssertionError(f"unexpected {request.method} {url}")

    monkeypatch.setattr(
        audio_providers,
        "http_client",
        lambda timeout=20.0: httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )

    with pytest.raises(audio_providers.AudioListenFailed, match="couldn't process"):
        await audio_providers.listen(
            audio_models.GEMINI_FLASH,
            "gem-key",
            audio_providers.ListenInput(b"0" * 32, "audio/mpeg", "Listen"),
        )
    assert deleted == ["https://generativelanguage.googleapis.com/v1beta/files/bad-99"]


def test_feed_types_parses_enclosures_and_keeps_backward_compatibility() -> None:
    from atlas.integrations.feed_types import Page

    page = Page.model_validate(
        {
            "url": "https://podcast.example/rss.xml",
            "title": "Podcast",
            "observed_at": "2026-12-10T00:00:00Z",
            "entries": [
                {
                    "id": "ep-1",
                    "url": "https://podcast.example/ep-1",
                    "title": "Episode 1",
                    "text": "Notes",
                    "enclosures": [
                        {
                            "url": "https://cdn.example/ep-1.mp3",
                            "media_type": "audio/mpeg",
                            "length": 12345,
                        }
                    ],
                },
                {
                    "id": "ep-2",
                    "url": "https://podcast.example/ep-2",
                    "title": "Episode 2",
                    "text": "Legacy payload without enclosures",
                },
            ],
        }
    )
    assert len(page.entries[0].enclosures) == 1
    assert page.entries[0].enclosures[0].url == "https://cdn.example/ep-1.mp3"
    assert page.entries[1].enclosures == []
