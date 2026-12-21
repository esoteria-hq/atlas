"""Zero-accuracy-loss latency and teardown guarantees for the voice pipeline."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from websockets.asyncio.client import ClientConnection
from websockets.asyncio.server import ServerConnection, serve

from atlas import config, local_models, provider_keys
from atlas.api import own_work
from atlas.api.app import create_app
from atlas.local_models import LocalModels
from atlas.speech_models import (
    DEEPGRAM_NOVA_3,
    GROQ_WHISPER,
    NEMOTRON_MULTILINGUAL,
    OPENAI_TRANSCRIBE,
    PARAKEET_V3,
    SPEAKER_LABELS,
    VOICE_DETECTOR,
    CloudModel,
    LocalModel,
)
from atlas.store import rolodex_pages
from atlas.voice import cloud_speech, deepgram_stt, local_stt, voice_detector
from atlas.voice.chosen_speech import ChosenSpeech
from atlas.voice.cloud_stt import CloudStt
from atlas.voice.deepgram_stt import DeepgramStt
from atlas.voice.whole_takes import WholeTakeStream
from tests.fakes.fake_deepgram import FakeDeepgram, results_frame, running
from tests.left_out_pages import person
from tests.voice.audio import voice
from tests.waits import HANG_GUARD, until

SECOND = b"\x00\x00" * 16_000
SPEECH = b"\x00\x10" * 16_000
SILENCE = b"\x00\x00" * 16_000
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(28)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class _SimpleVad:
    """Marks a 32 ms window as voice when its RMS exceeds 2048."""

    def run(self, _: None, feed: dict[str, np.ndarray]) -> list[np.ndarray]:
        window = feed["input"][0, -512:]
        loud = float(np.sqrt(np.mean(window**2))) * 32_768 >= 2048
        return [np.array([[1.0 if loud else 0.0]], dtype=np.float32), feed["state"]]


def _clock() -> datetime:
    return datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


@pytest.mark.anyio
async def test_chosen_speech_reuses_vocabulary_rolodex_cache_across_deepgram_takes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    person("Priya Shah", "priya@acme.com")
    monkeypatch.setenv("DEEPGRAM_API_KEY", "dg-test-key")
    config.save_speech_model(DEEPGRAM_NOVA_3.id)

    listed_calls = 0
    real_listed = rolodex_pages.listed

    def counting_listed(*args: Any, **kwargs: Any) -> Any:
        nonlocal listed_calls
        listed_calls += 1
        return real_listed(*args, **kwargs)

    monkeypatch.setattr(rolodex_pages, "listed", counting_listed)

    async with running(FakeDeepgram()) as fake:
        real_connect = deepgram_stt.connect

        async def local_connect(uri: str, *args: Any, **kwargs: Any) -> ClientConnection:
            return await real_connect(
                uri.replace(deepgram_stt.LISTEN_URL, fake.url, 1), *args, **kwargs
            )

        monkeypatch.setattr(deepgram_stt, "connect", local_connect)
        speech = ChosenSpeech(LocalModels(), _clock)

        first = await speech.open(take_id="take-1")
        await first.finish()
        second = await speech.open(take_id="take-2")
        await second.finish()

    assert len(fake.paths) == 2
    assert all("Priya+Shah" in path for path in fake.paths)
    assert listed_calls == 1, f"expected Rolodex index read once, got {listed_calls}"


@pytest.mark.anyio
async def test_deepgram_connect_disables_deflate_and_caps_close_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}
    real_connect = deepgram_stt.connect

    async def spying_connect(*args: Any, **kwargs: Any) -> ClientConnection:
        captured.update(kwargs)
        return await real_connect(*args, **kwargs)

    monkeypatch.setattr(deepgram_stt, "connect", spying_connect)

    async with running(FakeDeepgram()) as fake:
        stream = await DeepgramStt(api_key="k", url=fake.url).open()
        await stream.finish()

    assert "compression" in captured and captured["compression"] is None
    assert captured.get("close_timeout") == 0.5


@pytest.mark.anyio
async def test_deepgram_stops_calling_on_partial_once_finishing() -> None:
    fake = FakeDeepgram(script=[("Flushed words", True)])
    partials: list[str] = []

    async def on_partial(text: str) -> None:
        partials.append(text)

    async with running(fake):
        stream = await DeepgramStt(api_key="k", url=fake.url).open(on_partial)
        await stream.send(SECOND)
        text = await stream.finish()

    assert text == "Flushed words"
    assert partials == [], f"expected no partials during finish(), got {partials}"


@pytest.mark.anyio
async def test_deepgram_empty_interim_clears_previous_partial() -> None:
    partials: list[str] = []
    changed = asyncio.Event()

    async def on_partial(text: str) -> None:
        partials.append(text)
        changed.set()

    async with running(FakeDeepgram()) as fake:
        stream = await DeepgramStt(api_key="k", url=fake.url).open(on_partial)
        await fake.connections[0].send(results_frame("hello", is_final=False))
        await asyncio.wait_for(changed.wait(), HANG_GUARD)
        changed.clear()

        await fake.connections[0].send(results_frame("", is_final=False))
        await asyncio.wait_for(changed.wait(), HANG_GUARD)
        await stream.finish()

    assert partials == ["hello", ""]


@pytest.mark.anyio
async def test_deepgram_metadata_after_close_stream_completes_without_waiting_for_fin(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    release = asyncio.Event()

    async def slow_fin_handler(ws: ServerConnection) -> None:
        async for message in ws:
            if isinstance(message, str) and json.loads(message).get("type") == "CloseStream":
                await ws.send(results_frame("Done speaking", is_final=True))
                await ws.send(json.dumps({"type": "Metadata", "duration": 1.0}))
                await release.wait()
                return

    async with serve(slow_fin_handler, "127.0.0.1", 0) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        url = f"ws://127.0.0.1:{port}/v1/listen"
        try:
            stream = await DeepgramStt(api_key="k", url=url, finish_timeout=2.0).open(
                take_id="meta-1"
            )
            await stream.send(SECOND)
            started = time.monotonic()
            text = await stream.finish()
            elapsed = time.monotonic() - started
        finally:
            release.set()

    assert text == "Done speaking"
    assert elapsed < 0.8, f"finish() waited {elapsed:.2f}s instead of completing on Metadata"
    lines = [r for r in caplog.records if "meta-1" in r.getMessage()]
    assert len(lines) == 1
    assert lines[0].levelno == logging.INFO


@pytest.mark.anyio
async def test_deepgram_metadata_with_empty_transcript_and_abnormal_close_is_not_failed() -> None:
    async def abort_after_metadata(ws: ServerConnection) -> None:
        async for message in ws:
            if isinstance(message, str) and json.loads(message).get("type") == "CloseStream":
                await ws.send(json.dumps({"type": "Metadata", "duration": 1.0}))
                await ws.close(code=1011, reason="late close")
                return

    async with serve(abort_after_metadata, "127.0.0.1", 0) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        url = f"ws://127.0.0.1:{port}/v1/listen"
        stream = await DeepgramStt(api_key="k", url=url, finish_timeout=2.0).open(take_id="meta-2")
        await stream.send(SECOND)
        text = await stream.finish()

    assert text == ""


@pytest.mark.skipif(sys.platform == "win32", reason="Atlas pins no local speech runtime on Windows")
def test_local_stt_warms_before_speaker_labels_and_rewarms_when_vad_arrives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    monkeypatch.setattr(own_work, "LOCAL_MODELS_EVERY", 0.01)

    vad_ready = False
    speaker_entered = threading.Event()
    release_speaker = threading.Event()
    warmed: list[tuple[str, bool]] = []

    def fake_on_disk(*models: LocalModel) -> local_models.Installed | None:
        if any(m.id == VOICE_DETECTOR.id for m in models) and not vad_ready:
            return None
        if any(m.id == SPEAKER_LABELS.id for m in models):
            return None
        return local_models.location()

    async def fake_keep_ready(
        self: LocalModels, model: LocalModel, *, desktop_on_line: bool, now: float
    ) -> None:
        if model.id == SPEAKER_LABELS.id:
            speaker_entered.set()
            await asyncio.to_thread(release_speaker.wait, HANG_GUARD)

    async def fake_warm_up(model: LocalModel) -> None:
        warmed.append((model.id, vad_ready))

    monkeypatch.setattr(local_models, "on_disk", fake_on_disk)
    monkeypatch.setattr(local_models.LocalModels, "keep_ready", fake_keep_ready)
    monkeypatch.setattr(local_stt, "warm_up", fake_warm_up)

    app = create_app(run_briefs=False, own_work=frozenset({"local_models"}))
    with TestClient(app):
        try:
            until(lambda: speaker_entered.is_set())
            assert warmed == [(NEMOTRON_MULTILINGUAL.id, False)], (
                f"expected warm_up before SPEAKER_LABELS finished, got {warmed}"
            )
            vad_ready = True
            release_speaker.set()
            until(lambda: len(warmed) >= 2)
            assert warmed[:2] == [
                (NEMOTRON_MULTILINGUAL.id, False),
                (NEMOTRON_MULTILINGUAL.id, True),
            ]
        finally:
            release_speaker.set()


@pytest.mark.anyio
async def test_whole_take_reuses_identical_in_flight_look_without_running_twice() -> None:
    started = asyncio.Event()
    release = asyncio.Event()
    calls: list[int] = []
    partials: list[str] = []

    async def hear(pcm: bytes) -> str:
        calls.append(len(pcm))
        started.set()
        await release.wait()
        return "Hello world"

    async def on_partial(text: str) -> None:
        partials.append(text)

    voices = voice_detector.Voices(voice_detector.VoiceDetector(_SimpleVad()))
    stream = WholeTakeStream(
        hear,
        on_partial,
        by="Parakeet",
        sent=False,
        kind="dictation",
        take_id="reuse-1",
        voices=voices,
    )
    # 0.5 s speech + 0.5 s silence: voice ends at 0.5 s, PAD ends at 0.8 s (< 1.0 s).
    await stream.send(SPEECH[:16_000] + SILENCE[:16_000])
    await asyncio.wait_for(started.wait(), HANG_GUARD)
    await stream.send(SILENCE[:16_000])

    finishing = asyncio.create_task(stream.finish())
    await asyncio.sleep(0)
    release.set()
    text = await asyncio.wait_for(finishing, HANG_GUARD)

    assert text == "Hello world"
    assert len(calls) == 1, f"expected 1 hear call by reusing in-flight look, got {len(calls)}"
    assert partials == []


@pytest.mark.anyio
async def test_whole_take_cancels_in_flight_look_when_more_voice_arrives() -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()
    calls: list[int] = []

    async def hear(pcm: bytes) -> str:
        calls.append(len(pcm))
        if len(calls) == 1:
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise
        return "Hello world again"

    voices = voice_detector.Voices(voice_detector.VoiceDetector(_SimpleVad()))
    stream = WholeTakeStream(
        hear, None, by="Parakeet", sent=False, kind="dictation", take_id="more-1", voices=voices
    )
    await stream.send(SPEECH[:16_000] + SILENCE[:16_000])
    await asyncio.wait_for(started.wait(), HANG_GUARD)
    await stream.send(SPEECH)

    text = await asyncio.wait_for(stream.finish(), HANG_GUARD)

    assert cancelled.is_set()
    assert len(calls) == 2
    assert text == "Hello world again"


@pytest.mark.anyio
async def test_whole_take_skips_only_voice_allocation_when_no_voice_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    voices = voice_detector.Voices(voice_detector.VoiceDetector(_SimpleVad()))
    only_voice_calls = 0
    real_only_voice = voices.only_voice

    def spying_only_voice(start: int, pcm: bytes) -> bytes:
        nonlocal only_voice_calls
        only_voice_calls += 1
        return real_only_voice(start, pcm)

    monkeypatch.setattr(voices, "only_voice", spying_only_voice)
    hear_calls = 0

    async def hear(pcm: bytes) -> str:
        nonlocal hear_calls
        hear_calls += 1
        return "unexpected"

    stream = WholeTakeStream(
        hear, None, by="Parakeet", sent=False, kind="dictation", take_id="silent-1", voices=voices
    )
    await stream.send(SILENCE)
    text = await stream.finish()

    assert text == ""
    assert hear_calls == 0
    assert only_voice_calls == 0, f"expected 0 only_voice calls on silence, got {only_voice_calls}"


@pytest.mark.anyio
async def test_whole_take_reuses_completed_round_on_quiet_tail_without_post_release_asr() -> None:
    calls: list[int] = []
    partials: list[str] = []
    first_partial = asyncio.Event()

    async def hear(pcm: bytes) -> str:
        calls.append(len(pcm))
        return "Hello from local model"

    async def on_partial(text: str) -> None:
        partials.append(text)
        first_partial.set()

    voices = voice_detector.Voices(voice_detector.VoiceDetector(_SimpleVad()))
    stream = WholeTakeStream(
        hear,
        on_partial,
        by="Parakeet",
        sent=False,
        kind="dictation",
        take_id="completed-reuse-1",
        voices=voices,
        speculate=True,
    )
    # 0.5 s speech + 0.5 s silence: voice + 0.3 s PAD ends at 0.8 s (< 1.0 s).
    await stream.send(SPEECH[:16_000] + SILENCE[:16_000])
    await asyncio.wait_for(first_partial.wait(), HANG_GUARD)
    # Trailing silence after the completed look must not trigger another ASR call.
    await stream.send(SILENCE)
    await asyncio.sleep(0.02)
    calls_before_finish = len(calls)

    text = await asyncio.wait_for(stream.finish(), HANG_GUARD)

    assert text == "Hello from local model"
    assert calls_before_finish == 1
    assert len(calls) == 1, (
        f"expected 0 post-release ASR calls, got {len(calls) - calls_before_finish}"
    )
    assert partials == ["Hello from local model"]


@pytest.mark.anyio
async def test_whole_take_speculates_while_speaking_and_reuses_on_release() -> None:
    calls: list[int] = []
    partials: list[str] = []
    second_partial = asyncio.Event()

    async def hear(pcm: bytes) -> str:
        calls.append(len(pcm))
        seconds = round(len(pcm) / 32_000, 1)
        return f"words for {seconds}s"

    async def on_partial(text: str) -> None:
        partials.append(text)
        if len(partials) >= 2:
            second_partial.set()

    voices = voice_detector.Voices(voice_detector.VoiceDetector(_SimpleVad()))
    stream = WholeTakeStream(
        hear,
        on_partial,
        by="Parakeet",
        sent=False,
        kind="dictation",
        take_id="speculate-1",
        voices=voices,
        speculate=True,
    )
    # First 1 s speech triggers initial look.
    await stream.send(SPEECH)
    await until_async(lambda: len(partials) >= 1)
    # Another 2 s of speech + 0.4 s trailing silence triggers a speculative whole-stretch round
    # covering all voice + PAD (voice ends at 3.0 s, PAD at 3.3 s < 3.4 s).
    await stream.send(SPEECH * 2 + SILENCE[:12_800])
    await asyncio.wait_for(second_partial.wait(), HANG_GUARD)
    calls_before_finish = len(calls)

    text = await asyncio.wait_for(stream.finish(), HANG_GUARD)

    assert text == partials[-1]
    assert len(calls) == calls_before_finish, (
        f"expected release to reuse speculative round, got {len(calls) - calls_before_finish} extra"
    )
    assert len(partials) >= 2


@pytest.mark.anyio
async def test_whole_take_speculates_immediately_when_quiet_tail_lands_within_cadence() -> None:
    calls: list[int] = []
    partials: list[str] = []

    async def hear(pcm: bytes) -> str:
        calls.append(len(pcm))
        return f"round-{len(calls)}"

    async def on_partial(text: str) -> None:
        partials.append(text)

    voices = voice_detector.Voices(voice_detector.VoiceDetector(_SimpleVad()))
    stream = WholeTakeStream(
        hear,
        on_partial,
        by="Parakeet",
        sent=False,
        kind="dictation",
        take_id="quiet-tail-immediate",
        voices=voices,
        speculate=True,
    )
    # 1.0 s speech -> first look covers 0..1.0 s (voice + PAD extends to 1.3 s).
    await stream.send(SPEECH)
    await until_async(lambda: len(calls) == 1)
    # 0.35 s silence (< 0.4 s SPECULATE_EVERY, > 0.3 s PAD) confirms quiet tail immediately.
    await stream.send(SILENCE[:11_200])
    await until_async(lambda: len(calls) == 2)

    text = await asyncio.wait_for(stream.finish(), HANG_GUARD)
    assert text == "round-2"
    assert len(calls) == 2, f"expected 0 post-release calls, got {len(calls) - 2}"


@pytest.mark.anyio
async def test_whole_take_trims_trailing_silence_past_voice_pad() -> None:
    seen_lengths: list[int] = []

    async def hear(pcm: bytes) -> str:
        seen_lengths.append(len(pcm))
        return "Short sentence"

    voices = voice_detector.Voices(voice_detector.VoiceDetector(_SimpleVad()))
    stream = WholeTakeStream(
        hear, None, by="Parakeet", sent=False, kind="dictation", take_id="trim-1", voices=voices
    )
    await stream.send(SPEECH[:16_000] + SILENCE * 5)
    text = await asyncio.wait_for(stream.finish(), HANG_GUARD)

    assert text == "Short sentence"
    # 0.5 s speech + 0.3 s PAD = 0.8 s (25,600 bytes), not 5.5 s (176,000 bytes).
    assert max(seen_lengths) <= 32_000


async def until_async(predicate: Any) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not predicate():
        assert time.monotonic() < deadline, f"waited {HANG_GUARD:.0f} s for predicate"
        await asyncio.sleep(0.01)


@pytest.mark.anyio
async def test_cloud_speech_hear_does_not_allocate_client_when_http_is_supplied(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbid_new_client(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("httpx.AsyncClient() should not be constructed when http is given")

    client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"text": "Reused"}))
    )
    monkeypatch.setattr(cloud_speech.httpx, "AsyncClient", forbid_new_client)
    try:
        heard = await cloud_speech.hear(OPENAI_TRANSCRIBE, "sk-test", WAV, http=client)
    finally:
        await client.aclose()

    assert heard == "Reused"


@pytest.mark.anyio
async def test_cloud_stt_pools_one_http_client_across_takes_and_closes_on_shutdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.voice import cloud_stt

    provider_keys.save("GROQ_API_KEY", "gsk_test_key")
    seen_clients: list[httpx.AsyncClient | None] = []
    first_words = asyncio.Event()

    async def fake_hear(
        model: CloudModel,
        key: str,
        wav: bytes,
        *,
        language: str | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> str:
        seen_clients.append(http)
        return "hello"

    async def on_partial(text: str) -> None:
        first_words.set()

    monkeypatch.setattr(cloud_speech, "hear", fake_hear)

    try:
        stream1 = await CloudStt(GROQ_WHISPER).open(on_partial, take_id="cloud-1")
        spoken = voice(1, 3.0).tobytes()
        await stream1.send(spoken[:32_000])
        await asyncio.wait_for(first_words.wait(), HANG_GUARD)
        await stream1.send(spoken[32_000:])
        assert await stream1.finish() == "hello"

        stream2 = await CloudStt(GROQ_WHISPER).open(take_id="cloud-2")
        await stream2.send(spoken[:32_000])
        assert await stream2.finish() == "hello"

        assert len(seen_clients) >= 3
        assert seen_clients[0] is not None
        assert all(client is seen_clients[0] for client in seen_clients)
        assert not seen_clients[0].is_closed
    finally:
        await cloud_stt.close()

    assert seen_clients[0] is not None and seen_clients[0].is_closed


@pytest.mark.anyio
async def test_cloud_stt_skips_room_noise_take_when_voice_detector_is_installed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_keys.save("GROQ_API_KEY", "gsk_test_key")
    calls = 0

    async def fake_hear(
        model: CloudModel,
        key: str,
        wav: bytes,
        *,
        language: str | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> str:
        nonlocal calls
        calls += 1
        return "hallucinated"

    monkeypatch.setattr(cloud_speech, "hear", fake_hear)
    monkeypatch.setattr(
        local_stt, "installed_voice_detector", lambda: voice_detector.VoiceDetector(_SimpleVad())
    )

    # Low-level room noise (~-52 dBFS, non-zero PCM bytes so raw zero-check would not filter it).
    room_noise = (b"\x50\x00" * 16_000) * 2
    stream = await CloudStt(GROQ_WHISPER).open(take_id="cloud-noise")
    await stream.send(room_noise)
    text = await stream.finish()

    assert text == ""
    assert calls == 0, f"expected 0 cloud HTTP calls on room noise with VAD, got {calls}"


_SERVE_RUNTIME = f"""#!{sys.executable}
import http.server
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
assert args[0] == "serve", args
port = int(args[args.index("--port") + 1])
model_path = Path(args[args.index("--asr-model") + 1])
device = args[args.index("--device") + 1]
here = Path(__file__).parent
with (here / "starts").open("a") as log:
    log.write(f"{{os.getpid()}} {{model_path.name}} {{device}}\\n")

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *fmt_args):
        return

    def do_GET(self):
        if self.path == "/health":
            body = json.dumps({{"status": "ok"}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        _ = self.rfile.read(length)
        with (here / "requests").open("a") as log:
            log.write(f"{{model_path.name}}\\n")
        body = json.dumps({{"text": f"Heard by {{model_path.stem}}"}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
"""


@pytest.mark.skipif(sys.platform == "win32", reason="Atlas pins no local speech runtime on Windows")
def test_local_speech_server_stays_warm_across_takes_switches_models_and_recovers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os
    import signal

    from atlas.speech_models import PARAKEET_V2
    from atlas.voice.local_stt import LocalStt

    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    place = local_models.location()
    place.executable.parent.mkdir(parents=True)
    place.executable.write_text(_SERVE_RUNTIME)
    place.executable.chmod(0o700)
    for model in (PARAKEET_V3, PARAKEET_V2, VOICE_DETECTOR):
        with place.weights(model).open("wb") as file:
            file.truncate(model.weights.size)

    def _fake_vad(_: Path) -> _SimpleVad:
        return _SimpleVad()

    monkeypatch.setattr(voice_detector, "session_at", _fake_vad)

    runtime_dir = place.executable.parent
    models = LocalModels()

    async def exercise() -> None:
        try:
            await local_stt.warm_up(PARAKEET_V3)
            for idx in range(2):
                stream = await LocalStt(PARAKEET_V3, models, _clock).open(take_id=f"warm-{idx}")
                await stream.send(SPEECH)
                assert await stream.finish() == f"Heard by {PARAKEET_V3.weights.name[:-5]}"

            starts = (runtime_dir / "starts").read_text().splitlines()
            assert len(starts) == 1, (
                f"expected 1 server start across warm_up + 2 takes, got {starts}"
            )

            # Kill the resident server to verify crash recovery on the next take.
            first_pid = int(starts[0].split()[0])
            os.kill(first_pid, signal.SIGKILL)
            await _wait_pid_gone(first_pid)

            stream = await LocalStt(PARAKEET_V3, models, _clock).open(take_id="recovered")
            await stream.send(SPEECH)
            assert await stream.finish() == f"Heard by {PARAKEET_V3.weights.name[:-5]}"
            starts = (runtime_dir / "starts").read_text().splitlines()
            assert len(starts) == 2

            # Switching local models restarts the resident server with the new weights.
            stream = await LocalStt(PARAKEET_V2, models, _clock).open(take_id="switch")
            await stream.send(SPEECH)
            assert await stream.finish() == f"Heard by {PARAKEET_V2.weights.name[:-5]}"
            starts = (runtime_dir / "starts").read_text().splitlines()
            assert len(starts) == 3
            assert PARAKEET_V2.weights.name in starts[2]
        finally:
            await local_stt.close()

    asyncio.run(exercise())


async def _wait_pid_gone(pid: int) -> None:
    import os

    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        # Yield to the event loop so asyncio's child watcher can reap the zombie on Linux.
        await asyncio.sleep(0.02)
    raise AssertionError(f"process {pid} did not exit within {HANG_GUARD:.0f} s")


def test_macos_arm64_pins_metal_runtime_with_auto_device(monkeypatch: pytest.MonkeyPatch) -> None:
    import platform as std_platform

    monkeypatch.setattr(std_platform, "system", lambda: "Darwin")
    monkeypatch.setattr(std_platform, "machine", lambda: "arm64")
    installed = local_models.location()
    assert installed.executable.parent.parent.name.endswith("-macos-aarch64-metal")
    assert installed.device == "auto"

    monkeypatch.setattr(std_platform, "system", lambda: "Linux")
    monkeypatch.setattr(std_platform, "machine", lambda: "x86_64")
    linux_installed = local_models.location()
    assert linux_installed.executable.parent.parent.name.endswith("-linux-x86_64-cpu")
    assert linux_installed.device == "cpu"
