"""ListenToAudio tool (any source: chat upload, cloud path, URL, native audio understanding) and
ReadConnectedFile audio transcription."""

import json
import sqlite3
from collections.abc import AsyncIterable
from contextlib import closing
from datetime import UTC, datetime

import httpx
import pytest

from atlas import audio_models, provider_keys
from atlas.connections.files import FileContent
from atlas.integrations import audio_providers, media_fetch
from atlas.integrations.deepgram import Transcript, Turn
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools import audio as audio_tool
from atlas.tools import files as files_tool
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import ServiceContext

pytestmark = pytest.mark.anyio


class _FakeTranscriber:
    def __init__(self, turns: tuple[Turn, ...] = ()) -> None:
        self.calls: list[tuple[bytes, str]] = []
        self._turns = turns or (
            Turn(speaker="Speaker 1", at_sec=0.0, text="Welcome back to the podcast."),
            Turn(speaker="Speaker 2", at_sec=4.0, text="Glad to be here."),
        )

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> Transcript:
        data = bytearray()
        async for chunk in audio:
            data += chunk
        self.calls.append((bytes(data), media_type))
        return Transcript(turns=self._turns, seconds=12.0)


def _context(
    db: sqlite3.Connection,
    *,
    transcriber: _FakeTranscriber | None = None,
) -> ToolContext:
    return ToolContext(
        database=db,
        memory=MemoryStore(),
        session_id="sess_audio_test",
        services=ServiceContext(transcriber=transcriber),
        clock=lambda: datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
    )


async def test_listen_to_audio_downloads_public_url_and_transcribes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mp3_bytes = b"ID3fake-podcast-audio"

    def fake_handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://cdn.example/episode.mp3"
        return httpx.Response(200, content=mp3_bytes, headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(
        audio_providers,
        "download_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake_handler)),
    )
    transcriber = _FakeTranscriber()
    with closing(connect()) as db:
        raw = await audio_tool.listen_to_audio(
            {"source": {"url": "https://cdn.example/episode.mp3"}, "mode": "transcript"},
            _context(db, transcriber=transcriber),
        )
    result = json.loads(raw)
    assert "error" not in result
    assert "Welcome back to the podcast." in result["text"]
    assert transcriber.calls == [(mp3_bytes, "audio/mpeg")]


async def test_listen_to_audio_reads_cloud_computer_path_and_calls_native_audio_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wav_bytes = b"RIFFfake-guitar-clip"
    provider_keys.save("GEMINI_API_KEY", "gem-native-audio-key")
    audio_models.choose(audio_models.GEMINI_FLASH)

    seen: list[tuple[str, bytes, str, str]] = []

    async def fake_listen(
        model: audio_models.AudioModel,
        key: str | None,
        content: bytes,
        media_type: str,
        question: str,
        *,
        server_url: str | None = None,
    ) -> str:
        seen.append((model.id, content, media_type, question))
        return "Warm acoustic guitar fingerpicking in a calm, upbeat mood."

    async def fake_file_bytes(
        shape: dict[str, object], context: ToolContext, *, most_bytes: int | None = None
    ) -> FileContent:
        assert shape["path"] == "/data/home/clip.wav"
        return FileContent("clip.wav", "audio/wav", wav_bytes)

    monkeypatch.setattr(audio_tool, "file_bytes", fake_file_bytes)
    monkeypatch.setattr(audio_providers, "listen", fake_listen)
    transcriber = _FakeTranscriber(turns=())
    with closing(connect()) as db:
        raw = await audio_tool.listen_to_audio(
            {
                "source": {"path": "/data/home/clip.wav"},
                "mode": "listen",
                "question": "What instrument is playing and what is the mood?",
            },
            _context(db, transcriber=transcriber),
        )
    result = json.loads(raw)
    assert "error" not in result
    assert "acoustic guitar" in result["analysis"]
    assert seen == [
        (
            "gemini-2.5-flash",
            wav_bytes,
            "audio/wav",
            "What instrument is playing and what is the mood?",
        )
    ]


async def test_listen_mode_without_configured_audio_model_returns_clear_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    async def fake_file_bytes(
        shape: dict[str, object], context: ToolContext, *, most_bytes: int | None = None
    ) -> FileContent:
        return FileContent("clip.mp3", "audio/mpeg", b"ID3clip")

    monkeypatch.setattr(audio_tool, "file_bytes", fake_file_bytes)
    with closing(connect()) as db:
        raw = await audio_tool.listen_to_audio(
            {"source": {"path": "/data/home/clip.mp3"}, "mode": "listen", "question": "Mood?"},
            _context(db),
        )
    result = json.loads(raw)
    assert "error" in result
    assert "Settings › Models › Audio" in result["error"]


async def test_connected_file_read_transcribes_audio_attachments() -> None:
    transcriber = _FakeTranscriber()
    with closing(connect()) as db:
        read_words = files_tool._words  # pyright: ignore[reportPrivateUsage] - tests audio path
        words = await read_words(
            "standup.mp3",
            "audio/mpeg",
            b"ID3meeting-audio",
            {},
            _context(db, transcriber=transcriber),
        )
    assert "Welcome back to the podcast." in words.text
    assert transcriber.calls == [(b"ID3meeting-audio", "audio/mpeg")]


async def test_listen_to_audio_extracts_web_media_url_via_media_fetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extracted: list[tuple[str, str]] = []

    async def fake_fetch(
        url: str, *, mode: str = "audio", max_bytes: int | None = None
    ) -> media_fetch.FetchedMedia:
        extracted.append((url, mode))
        return media_fetch.FetchedMedia(
            name="interview.mp3",
            media_type="audio/mpeg",
            content=b"ID3youtube-interview-audio",
            source_url=url,
        )

    monkeypatch.setattr(media_fetch, "fetch_media", fake_fetch)
    transcriber = _FakeTranscriber()
    with closing(connect()) as db:
        raw = await audio_tool.listen_to_audio(
            {
                "source": {"url": "https://www.youtube.com/watch?v=abc123"},
                "mode": "transcript",
            },
            _context(db, transcriber=transcriber),
        )
    result = json.loads(raw)
    assert "error" not in result
    assert extracted == [("https://www.youtube.com/watch?v=abc123", "audio")]
    assert "Welcome back to the podcast." in result["text"]
    assert transcriber.calls == [(b"ID3youtube-interview-audio", "audio/mpeg")]


async def test_listen_to_audio_falls_back_to_media_fetch_for_html_podcast_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def html_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            text="<html><body>Podcast Episode</body></html>",
            headers={"content-type": "text/html"},
        )

    async def fake_fetch(
        url: str, *, mode: str = "audio", max_bytes: int | None = None
    ) -> media_fetch.FetchedMedia:
        return media_fetch.FetchedMedia(
            name="episode42.mp3",
            media_type="audio/mpeg",
            content=b"ID3podcast-page-audio",
            source_url=url,
        )

    monkeypatch.setattr(
        audio_providers,
        "download_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(html_handler)),
    )
    monkeypatch.setattr(media_fetch, "fetch_media", fake_fetch)
    transcriber = _FakeTranscriber()
    with closing(connect()) as db:
        raw = await audio_tool.listen_to_audio(
            {
                "source": {"url": "https://podcast.example.com/episodes/42"},
                "mode": "transcript",
            },
            _context(db, transcriber=transcriber),
        )
    result = json.loads(raw)
    assert "error" not in result
    assert result["name"] == "episode42.mp3"
    assert transcriber.calls == [(b"ID3podcast-page-audio", "audio/mpeg")]
