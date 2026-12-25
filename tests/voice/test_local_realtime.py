"""Native `nemo-speech serve` realtime WebSocket streaming, upgrade fallback, adaptive
WholeTakeStream cadence, rolling CloudStt partials, and /voice/dictate warming status."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from typing import Any

import pytest
from websockets.asyncio.server import ServerConnection, serve

from atlas import local_models
from atlas.api import voice_ws
from atlas.api.app import create_app
from atlas.local_models import LocalModels
from atlas.speech_models import (
    NEMOTRON_MULTILINGUAL,
    PARAKEET_V3,
)
from atlas.voice import local_realtime, local_server, local_stt
from atlas.voice.local_stt import LocalStt
from atlas.voice.stt import OnChecked, OnPartial
from atlas.voice.whole_takes import WholeTakeStream
from tests.api.rep_client import rep_client
from tests.fakes.fake_stt import ScriptedStream
from tests.waits import HANG_GUARD

SPEECH = b"\x00\x10" * 16_000


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _clock() -> datetime:
    return datetime(2026, 12, 21, 6, 0, tzinfo=UTC)


@pytest.mark.anyio
async def test_local_realtime_streams_deltas_and_commits_final_transcript() -> None:
    seen_session: dict[str, Any] = {}
    audio_chunks = 0
    partials: list[str] = []
    got_second = asyncio.Event()

    async def fake_nemo_realtime(ws: ServerConnection) -> None:
        nonlocal audio_chunks
        await ws.send(json.dumps({"type": "session.created"}))
        async for raw in ws:
            if isinstance(raw, str):
                frame = json.loads(raw)
                if frame["type"] == "session.update":
                    seen_session.update(frame["session"])
                    await ws.send(json.dumps({"type": "session.updated"}))
                elif frame["type"] == "input_audio_buffer.commit":
                    await ws.send(
                        json.dumps(
                            {
                                "type": "conversation.item.input_audio_transcription.completed",
                                "transcript": "Check Q4 pipeline.",
                            }
                        )
                    )
                    await ws.send(json.dumps({"type": "input_audio_buffer.committed"}))
                    return
            else:
                audio_chunks += 1
                if audio_chunks == 1:
                    await ws.send(
                        json.dumps(
                            {
                                "type": "conversation.item.input_audio_transcription.delta",
                                "delta": "Check ",
                            }
                        )
                    )
                elif audio_chunks == 2:
                    await ws.send(
                        json.dumps(
                            {
                                "type": "conversation.item.input_audio_transcription.delta",
                                "delta": "Q4 pipeline",
                            }
                        )
                    )

    async def on_partial(text: str) -> None:
        partials.append(text)
        if len(partials) >= 2:
            got_second.set()

    async with serve(fake_nemo_realtime, "127.0.0.1", 0) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        url = f"ws://127.0.0.1:{port}/v1/audio/transcriptions/realtime"
        stream = await local_realtime.open_realtime(
            url,
            local_realtime.RealtimeConfig(
                by=NEMOTRON_MULTILINGUAL.name,
                on_partial=on_partial,
                language="en",
                keyterms=("Esoteria",),
                take_id="rt-1",
            ),
        )
        await stream.send(b"\x01\x00" * 800)
        await stream.send(b"\x02\x00" * 800)
        await asyncio.wait_for(got_second.wait(), HANG_GUARD)
        final = await asyncio.wait_for(stream.finish(), HANG_GUARD)

    assert seen_session["sample_rate"] == 16_000
    assert seen_session["language"] == "en"
    assert seen_session["speech_contexts"] == [{"phrases": ["Esoteria"], "boost": 3.0}]
    assert partials == ["Check", "Check Q4 pipeline"]
    assert final == "Check Q4 pipeline."


@pytest.mark.skipif(sys.platform == "win32", reason="Atlas pins no local speech runtime on Windows")
@pytest.mark.anyio
async def test_local_stt_falls_back_to_whole_take_when_server_rejects_streaming(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    place = local_models.location()
    place.executable.parent.mkdir(parents=True)
    place.executable.write_text("#!/bin/sh\nexit 0\n")
    place.executable.chmod(0o700)
    with place.weights(NEMOTRON_MULTILINGUAL).open("wb") as file:
        file.truncate(NEMOTRON_MULTILINGUAL.weights.size)

    async def reject_streaming(ws: ServerConnection) -> None:
        await ws.send(json.dumps({"type": "error", "code": "streaming_unsupported"}))
        await ws.close(code=1003)

    async def fake_transcribe(
        _installed: local_models.Installed,
        _model: object,
        _pcm: bytes,
        *,
        language: str | None = None,
    ) -> str:
        seen_languages.append(language)
        return "Fallback words"

    seen_languages: list[str | None] = []
    monkeypatch.setattr(local_stt, "_transcribe", fake_transcribe)

    async with serve(reject_streaming, "127.0.0.1", 0) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        ws_url = f"ws://127.0.0.1:{port}/v1/audio/transcriptions/realtime"

        async def fake_realtime_url(_self: object, _installed: object, _model: object) -> str:
            return ws_url

        monkeypatch.setattr(
            local_server._LocalSpeechServer,  # pyright: ignore[reportPrivateUsage] - stub server URL in test
            "realtime_url",
            fake_realtime_url,
        )
        stream = await LocalStt(NEMOTRON_MULTILINGUAL, LocalModels(), _clock).open(
            take_id="fallback-1"
        )
        assert isinstance(stream, WholeTakeStream)
        await stream.send(SPEECH)
        assert await stream.finish() == "Fallback words"
    assert seen_languages == ["en"]


@pytest.mark.skipif(sys.platform == "win32", reason="Atlas pins no local speech runtime on Windows")
@pytest.mark.anyio
async def test_local_stt_serves_installed_parakeet_while_default_nemotron_downloads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    place = local_models.location()
    place.executable.parent.mkdir(parents=True)
    place.executable.write_text("#!/bin/sh\nexit 0\n")
    place.executable.chmod(0o700)
    with place.weights(PARAKEET_V3).open("wb") as file:
        file.truncate(PARAKEET_V3.weights.size)

    heard_models: list[str] = []
    wanted_models: list[str] = []

    async def fake_transcribe(
        _installed: local_models.Installed,
        model: Any,
        _pcm: bytes,
        *,
        language: str | None = None,
    ) -> str:
        heard_models.append(model.id)
        return "Immediate upgrade words"

    monkeypatch.setattr(local_stt, "_transcribe", fake_transcribe)
    models = LocalModels()
    real_want = models.want

    def spy_want(model: Any, now: float) -> bool:
        wanted_models.append(model.id)
        return real_want(model, now)

    monkeypatch.setattr(models, "want", spy_want)
    stream = await LocalStt(NEMOTRON_MULTILINGUAL, models, _clock).open(take_id="upgrade-1")
    await stream.send(SPEECH)
    assert await stream.finish() == "Immediate upgrade words"
    assert heard_models == [PARAKEET_V3.id]
    assert NEMOTRON_MULTILINGUAL.id in wanted_models


def test_voice_ws_emits_warming_and_listening_status_only_on_slow_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(voice_ws, "WARMING_AFTER_S", 0.02)

    class SlowOpenStt:
        async def open(
            self,
            on_partial: OnPartial | None = None,
            *,
            on_checked: OnChecked | None = None,
            kind: Any = "dictation",
            take_id: str | None = None,
        ) -> ScriptedStream:
            await asyncio.sleep(0.06)
            return ScriptedStream(text="Ready now", partials=[], on_partial=on_partial)

    client = rep_client(create_app(speech_to_text=SlowOpenStt()))
    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "warm-1"})
        warming = socket.receive_json()
        listening = socket.receive_json()
        socket.send_bytes(b"\x01\x00")
        socket.send_json({"type": "stop"})
        final = socket.receive_json()

    assert warming == {"type": "status", "status": "warming"}
    assert listening == {"type": "status", "status": "listening"}
    assert final == {"type": "transcript.final", "take_id": "warm-1", "text": "Ready now"}
