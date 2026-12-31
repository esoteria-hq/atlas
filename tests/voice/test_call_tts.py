"""Stage 1 tests: streaming PCM TTS across local Kokoro-82M ONNX, local TTS server, Deepgram
Aura-2, clause chunking, and barge-in heard/unheard splitting."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from atlas import local_tts, tts_models
from atlas.integrations import deepgram_speak, tts_server
from atlas.local_tts import InstalledTts, LocalTtsDownloads
from atlas.tts_models import DeepgramTtsChoice, LocalTtsChoice, ServerTtsChoice
from atlas.voice.call_tts import (
    CALL_TTS_SAMPLE_RATE,
    CallTtsConfig,
    ClauseBuffer,
    clean_for_speech,
    split_heard_remainder,
    stream_speech_pcm,
)


def test_clause_buffer_streams_sentences_and_cleans_markdown() -> None:
    buf = ClauseBuffer()
    assert buf.push("Hello **there**! ") == ["Hello there!"]
    assert buf.push("Check [the doc](https://example.com) ") == []
    out = buf.push("and `run_tests` soon, right after the meeting starts.")
    assert any("Check the doc" in piece for piece in out)
    tail = buf.flush()
    combined = " ".join([*out, *([tail] if tail else [])])
    assert "run_tests" in combined
    assert "**" not in combined
    assert "https://example.com" not in combined


def test_clean_for_speech_strips_code_fences() -> None:
    assert clean_for_speech("Here is `x`:\n```python\nprint(1)\n```\nDone.") == "Here is x: Done."


def test_split_heard_remainder_by_ratio_and_fallback() -> None:
    heard, unheard = split_heard_remainder("one two three four five six", 1000, 2000)
    assert heard == "one two three"
    assert unheard == "four five six"

    heard_fb, unheard_fb = split_heard_remainder("alpha beta gamma delta", 700, 0)
    assert heard_fb == "alpha beta"
    assert unheard_fb == "gamma delta"

    assert split_heard_remainder("hello world", 0, 1000) == ("", "hello world")


def test_local_kokoro_speak_pcm_stream_yields_chunk_by_chunk_with_speed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    installed = InstalledTts(
        model_id=tts_models.KOKORO_82M.id,
        folder=tmp_path,
        weights=tmp_path / "kokoro.onnx",
        voices_file=tmp_path / "voices.bin",
    )
    speeds_seen: list[float] = []

    class FakeSession:
        def run(self, _out: Any, feeds: dict[str, Any]) -> list[np.ndarray[Any, Any]]:
            speeds_seen.append(float(feeds["speed"][0]))
            return [np.full((240,), 0.25, dtype=np.float32)]

    def _on_disk(_model: Any) -> InstalledTts:
        return installed

    def _prepare(_text: str, _voice: str, _installed: InstalledTts) -> list[list[int]]:
        return [[1, 2], [3, 4]]

    def _session(_installed: InstalledTts) -> FakeSession:
        return FakeSession()

    def _voice_pack(_installed: InstalledTts, _voice: str) -> np.ndarray[Any, Any]:
        return np.zeros((8, 1, 256), dtype=np.float32)

    monkeypatch.setattr(local_tts, "on_disk", _on_disk)
    monkeypatch.setattr(local_tts, "_prepare_chunks", _prepare)
    monkeypatch.setattr(local_tts, "_get_session", _session)
    monkeypatch.setattr(local_tts, "_get_voice_pack", _voice_pack)

    async def _collect() -> list[bytes]:
        return [
            chunk
            async for chunk in local_tts.speak_pcm_stream(
                "Hello world. Second part.",
                "af_heart",
                tts_models.KOKORO_82M,
                LocalTtsDownloads(),
                speed=1.5,
            )
        ]

    chunks = asyncio.run(_collect())
    # chunk 0 PCM + inter-chunk pause PCM + chunk 1 PCM
    assert len(chunks) == 3
    assert all(len(c) > 0 and len(c) % 2 == 0 for c in chunks)
    assert speeds_seen == [1.5, 1.5]


def test_tts_server_speak_pcm_stream_aligns_odd_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class OddStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b"\x01\x02\x03"
            yield b"\x04\x05\x06"

    class FakeTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["body"] = request.read().decode("utf-8")
            return httpx.Response(
                200,
                headers={"content-type": "audio/pcm"},
                stream=OddStream(),
            )

    monkeypatch.setattr(
        tts_server,
        "http_client",
        lambda timeout=60.0: httpx.AsyncClient(transport=FakeTransport(), timeout=timeout),
    )

    async def _collect() -> list[bytes]:
        req = tts_server.TtsServerStreamRequest(
            address="http://127.0.0.1:8000",
            model="qwen3-tts",
            voice="alloy",
            speed=1.25,
        )
        return [chunk async for chunk in tts_server.speak_pcm_stream("Hello locally.", req)]

    frames = asyncio.run(_collect())
    assert b"".join(frames) == b"\x01\x02\x03\x04\x05\x06"
    assert all(len(frame) % 2 == 0 for frame in frames)
    body = json.loads(captured["body"])
    assert body["response_format"] == "pcm"
    assert body["speed"] == 1.25


def test_deepgram_speak_pcm_stream_requests_linear16_24k(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            captured["params"] = dict(request.url.params)
            return httpx.Response(200, content=b"\x10\x00\x20\x00\x30\x00")

    def _fake_key(_key_name: str) -> str:
        return "dg-test-key"

    monkeypatch.setattr(deepgram_speak.provider_keys, "value", _fake_key)
    monkeypatch.setattr(
        deepgram_speak,
        "http_client",
        lambda: httpx.AsyncClient(transport=FakeTransport()),
    )

    async def _collect() -> list[bytes]:
        return [
            chunk
            async for chunk in deepgram_speak.speak_pcm_stream(
                "Testing stream.",
                "aura-2-thalia-en",
                sample_rate=CALL_TTS_SAMPLE_RATE,
            )
        ]

    out = asyncio.run(_collect())
    assert b"".join(out) == b"\x10\x00\x20\x00\x30\x00"
    assert captured["params"]["encoding"] == "linear16"
    assert captured["params"]["sample_rate"] == "24000"
    assert captured["params"]["container"] == "none"
    assert captured["params"]["mip_opt_out"] == "true"


def test_stream_speech_pcm_dispatches_clauses_incrementally(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spoken_clauses: list[tuple[str, float]] = []

    async def fake_local_stream(
        text: str,
        _voice: str,
        _model: Any,
        _downloads: Any,
        *,
        speed: float = 1.0,
    ) -> AsyncIterator[bytes]:
        spoken_clauses.append((text, speed))
        yield b"\x00\x01" * len(text)

    monkeypatch.setattr(local_tts, "speak_pcm_stream", fake_local_stream)

    async def _deltas() -> AsyncIterator[str]:
        for piece in ["First sentence ready! ", "Second sentence ", "follows here."]:
            yield piece

    config = CallTtsConfig(choice=LocalTtsChoice(tts_models.KOKORO_82M, "af_heart"), speed=1.2)

    async def _collect(tts_config: CallTtsConfig) -> list[bytes]:
        return [
            chunk
            async for chunk in stream_speech_pcm(
                _deltas(), tts_config, downloads=LocalTtsDownloads()
            )
        ]

    pcm = asyncio.run(_collect(config))
    assert len(pcm) == 2
    assert spoken_clauses == [
        ("First sentence ready!", 1.2),
        ("Second sentence follows here.", 1.2),
    ]

    server_calls: list[tuple[str, tts_server.TtsServerStreamRequest]] = []

    async def fake_server_stream(
        text: str, req: tts_server.TtsServerStreamRequest
    ) -> AsyncIterator[bytes]:
        server_calls.append((text, req))
        yield b"\x02\x03"

    deepgram_calls: list[tuple[str, str, int]] = []

    async def fake_deepgram_stream(
        text: str, voice: str, *, sample_rate: int = CALL_TTS_SAMPLE_RATE
    ) -> AsyncIterator[bytes]:
        deepgram_calls.append((text, voice, sample_rate))
        yield b"\x04\x05"

    monkeypatch.setattr(tts_server, "speak_pcm_stream", fake_server_stream)
    monkeypatch.setattr(deepgram_speak, "speak_pcm_stream", fake_deepgram_stream)

    server_config = CallTtsConfig(
        choice=ServerTtsChoice("http://127.0.0.1:8000", "qwen3-tts", "alloy"),
        speed=1.25,
    )
    assert asyncio.run(_collect(server_config)) == [b"\x02\x03", b"\x02\x03"]
    assert [(t, r.address, r.model, r.voice, r.speed) for t, r in server_calls] == [
        ("First sentence ready!", "http://127.0.0.1:8000", "qwen3-tts", "alloy", 1.25),
        ("Second sentence follows here.", "http://127.0.0.1:8000", "qwen3-tts", "alloy", 1.25),
    ]

    deepgram_config = CallTtsConfig(choice=DeepgramTtsChoice("aura-2-thalia-en"))
    assert asyncio.run(_collect(deepgram_config)) == [b"\x04\x05", b"\x04\x05"]
    assert deepgram_calls == [
        ("First sentence ready!", "aura-2-thalia-en", CALL_TTS_SAMPLE_RATE),
        ("Second sentence follows here.", "aura-2-thalia-en", CALL_TTS_SAMPLE_RATE),
    ]
