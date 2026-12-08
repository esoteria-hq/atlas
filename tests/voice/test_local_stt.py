"""Dictate and Compose on an engine with no Deepgram key: Atlas hears the press on this computer
with its local Parakeet, hands it only the voice its detector finds, says how far it has heard
while no words come, and never answers a take it couldn't hear whole as if it had."""

import asyncio
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from atlas import local_models
from atlas.api.app import create_app
from atlas.speech_models import PARAKEET_V3, VOICE_DETECTOR, LocalModel
from atlas.store import db, takes
from atlas.voice import local_stt, voice_detector
from atlas.voice.local_stt import LocalStt
from atlas.voice.stt import (
    SpeechToTextBroken,
    SpeechToTextDownloadFailed,
    SpeechToTextPreparing,
)
from tests.api.rep_client import rep_client
from tests.fakes.clock import MovableClock
from tests.waits import HANG_GUARD, until

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="Atlas pins no local speech runtime for Windows"
)

SPEECH = b"\x00\x10" * 16_000
SILENCE = b"\x00\x00" * 16_000
CLICK = b"\x00\x01" * 1_600 + b"\x00\x00" * 14_400
# A loud click 3 ms long, then a second's quiet: no voice, though the model makes a word of it.
LOUD_CLICK = b"\x70\x17" * 48 + b"\x00\x00" * 15_952
# "Um" or a cough: 80 ms of voice.
UH = SPEECH[: 32_000 * 8 // 100]

# Hears "Hi Sarah." in 0.1 s or more of loud sound, "Um." in a shorter loud sound or a soft one
# (a click), and makes up "Yeah." from a loud click under 10 ms, as the real model did; writes
# each run's seconds of audio to `runs` beside it and its loud samples to `loud`, waits 20 s on a
# take longer than 3 s while a `slow` file is beside it (a computer too busy to keep up), and takes
# the seconds a `pace` file beside it says for each second it hears (a slow computer).
_RUNTIME = f"""#!{sys.executable}
import asyncio
import sys
import time
import wave
from pathlib import Path

operation, take, *options = sys.argv[1:]
assert operation == "transcribe" and Path(options[options.index("--model") + 1]).is_file()
here = Path(__file__).parent
with wave.open(take) as audio:
    frames = audio.readframes(audio.getnframes())
with (here / "runs").open("a") as runs:
    runs.write(f"{{len(frames) / 32000:g}}\\n")
if (here / "slow").exists() and len(frames) > 3 * 32000:
    time.sleep(20)
if (here / "pace").exists():
    time.sleep(float((here / "pace").read_text()) * len(frames) / 32000)
samples = memoryview(frames).cast("h")
loud = sum(abs(sample) >= 4096 for sample in samples)
with (here / "loud").open("a") as heard:
    heard.write(f"{{loud}}\\n")
words = (
    "Hi Sarah." if loud >= 1600 else "Um." if loud >= 160 else "Yeah." if loud
    else "Um." if any(samples) else ""
)
Path(options[options.index("-o") + 1]).write_text(words)
"""


class _Voices:
    """The voice detector's model as a stand-in: a 32 ms window is a voice when it is loud through
    (RMS over 2048), as `SPEECH` is and a 3 ms click isn't."""

    def run(self, _: None, feed: dict[str, np.ndarray]) -> list[np.ndarray]:
        window = feed["input"][0, -512:]
        loud = float(np.sqrt(np.mean(window**2))) * 32_768 >= 2048
        return [np.array([[1.0 if loud else 0.0]], dtype=np.float32), feed["state"]]


def _voices(_: Path) -> _Voices:
    return _Voices()


@pytest.fixture
def runtime(monkeypatch: pytest.MonkeyPatch) -> Path:
    """The runtime's folder, with the model and the voice detector beside it."""
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    place = local_models.location()
    place.executable.parent.mkdir(parents=True)
    place.executable.write_text(_RUNTIME)
    place.executable.chmod(0o700)
    with place.weights(PARAKEET_V3).open("wb") as file:
        file.truncate(PARAKEET_V3.weights.size)
    with place.weights(VOICE_DETECTOR).open("wb") as file:
        file.truncate(VOICE_DETECTOR.weights.size)
    monkeypatch.setattr(voice_detector, "session_at", _voices)
    return place.executable.parent


def _runs(runtime: Path) -> list[float]:
    return [float(line) for line in (runtime / "runs").read_text().split()]


def _next(socket: WebSocketTestSession, kind: str) -> dict[str, Any]:
    """The next event of `kind` past how far the engine has heard with no words."""
    while "heard_ms" in (event := socket.receive_json()):
        pass
    assert event["type"] == kind, event
    return event


def test_a_press_with_no_deepgram_key_is_heard_on_this_computer(runtime: Path) -> None:
    client = rep_client(create_app())

    for route in ("/voice/dictate", "/voice/compose"):
        with client.websocket_connect(route) as socket:
            socket.send_json({"type": "start", "take_id": "take-1", "app": "Mail"})
            socket.send_bytes(SPEECH)
            socket.send_json({"type": "stop"})
            final = _next(socket, "transcript.final")

        assert final == {"type": "transcript.final", "take_id": "take-1", "text": "Hi Sarah."}


def test_a_tapped_press_hears_its_first_words_before_its_release(runtime: Path) -> None:
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_bytes(SILENCE)
        for _ in range(3):
            socket.send_bytes(SPEECH)
        partial = _next(socket, "transcript.partial")
        socket.send_json({"type": "stop"})
        final = _next(socket, "transcript.final")

    assert partial == {"type": "transcript.partial", "text": "Hi Sarah."}
    assert final["text"] == "Hi Sarah."


def _loud(runtime: Path) -> list[int]:
    return [int(line) for line in (runtime / "loud").read_text().split()]


def _heard_until_words(socket: WebSocketTestSession) -> tuple[list[int], str]:
    """How far the engine said it had heard, in order, until its first words, and those words."""
    heard: list[int] = []
    while not (event := socket.receive_json())["text"]:
        assert event == {
            "type": "transcript.partial",
            "text": "",
            "heard_ms": event["heard_ms"],
            "voice_checked": True,
        }
        heard.append(event["heard_ms"])
    return heard, event["text"]


def test_while_no_words_come_each_look_hears_only_the_newest_audio_and_says_how_far(
    runtime: Path,
) -> None:
    """ "Um" at 0.5, 2.5 and 4.5 s: each look hears at most the second before the last and what
    came since, and the engine says how far it has heard, 0.7 s behind its detector, never past a
    voice before a second's quiet followed it and the model heard it with no words."""
    take = bytearray(SILENCE * 6)
    for second in (0.5, 2.5, 4.5):
        take[round(second * 32_000) : round(second * 32_000) + len(UH)] = UH
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        for second in range(6):
            socket.send_bytes(bytes(take[second * 32_000 : (second + 1) * 32_000]))
            until(lambda: (runtime / "runs").exists() and len(_runs(runtime)) > second)  # noqa: B023 - until() calls it now
        heard = [socket.receive_json()["heard_ms"]]
        while heard[-1] < 5_200:
            heard.append(socket.receive_json()["heard_ms"])
        socket.send_json({"type": "stop"})
        _next(socket, "transcript.final")

    assert heard == sorted(set(heard))
    assert max(_runs(runtime)[:-1]) <= 2


@pytest.mark.parametrize("speech_from", [2.5, 3.9])
def test_a_sentence_after_filler_is_looked_for_and_heard(runtime: Path, speech_from: float) -> None:
    """A look that hears only filler ("Um." at 1 s) has no words in it: the engine goes on
    looking, and the sentence after it, with 400 ms pauses, is its first words."""
    sentence = bytearray(SILENCE * 6)
    sentence[32_000 : 32_000 + len(UH)] = UH
    for start in range(round(speech_from * 32_000), len(sentence) - 19_200, 32_000):
        sentence[start : start + 19_200] = SPEECH[:19_200]
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        for second in range(5):
            socket.send_bytes(bytes(sentence[second * 32_000 : (second + 1) * 32_000]))
        heard, words = _heard_until_words(socket)
        socket.send_json({"type": "stop"})
        final = _next(socket, "transcript.final")

    assert (words, final["text"]) == ("Hi Sarah.", "Hi Sarah.")
    assert max(heard) < speech_from * 1000


def test_a_press_where_nobody_speaks_hands_the_model_nothing_to_make_a_word_of(
    runtime: Path,
) -> None:
    """In the container the model made a word ("Yeah.", "The") of a silent press's tone or of
    loud clicks, which kept a tapped press open until the next tap pasted it. The voice detector
    finds no voice in them, so the model never hears them, and the engine says it has heard on."""
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        for _ in range(7):
            socket.send_bytes(LOUD_CLICK)
        heard = 0
        while heard < 5_000:
            event = socket.receive_json()
            assert event == {
                "type": "transcript.partial",
                "text": "",
                "heard_ms": event["heard_ms"],
                "voice_checked": True,
            }
            heard = event["heard_ms"]
        socket.send_json({"type": "stop"})
        final = _next(socket, "transcript.final")

    assert final["text"] == ""
    assert not (runtime / "runs").exists()


def test_the_model_hears_only_the_voice_not_a_click_before_it(runtime: Path) -> None:
    take = bytearray(SILENCE + LOUD_CLICK + SILENCE)
    take[round(2.2 * 32_000) : round(2.8 * 32_000)] = SPEECH[: round(0.6 * 32_000)]
    take[round(1.5 * 32_000) : round(1.5 * 32_000) + 96] = LOUD_CLICK[:96]
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        for second in range(3):
            socket.send_bytes(bytes(take[second * 32_000 : (second + 1) * 32_000]))
        _, words = _heard_until_words(socket)
        socket.send_json({"type": "stop"})
        final = _next(socket, "transcript.final")

    assert (words, final["text"]) == ("Hi Sarah.", "Hi Sarah.")
    assert set(_loud(runtime)) == {round(0.6 * 16_000)}


@pytest.mark.parametrize("pause_ms", [300, 400, 500])
def test_filler_just_before_4_s_then_a_pause_holds_how_far_was_heard_until_the_sentence(
    runtime: Path, pause_ms: int
) -> None:
    """ "Um" or a cough just before 4 s, a short pause, then a sentence: the engine heard only
    filler there, but the voice isn't over until a second of quiet follows it, so it never says it
    has heard 4 s before the sentence's words (before, it did at its next look, and the desktop
    ended the press as the sentence began)."""
    take = bytearray(SILENCE * 7)
    take[round(3.8 * 32_000) : round(3.8 * 32_000) + len(UH)] = UH
    begun = round(3.88 * 32_000) + pause_ms * 32
    take[begun : begun + 2 * 32_000] = SPEECH * 2
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        for second in range(4):
            socket.send_bytes(bytes(take[second * 32_000 : (second + 1) * 32_000]))
        heard = [0]
        while heard[-1] < 3_000:
            heard.append(socket.receive_json()["heard_ms"])
        for second in range(4, 7):
            socket.send_bytes(bytes(take[second * 32_000 : (second + 1) * 32_000]))
        more, words = _heard_until_words(socket)
        socket.send_json({"type": "stop"})
        _next(socket, "transcript.final")

    assert words == "Hi Sarah."
    assert max(heard + more) < 4_000


def test_a_voice_first_heard_past_8_s_is_still_looked_for(runtime: Path) -> None:
    """A tapped press waits up to 12 s for words: the engine looks for them that long too."""
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        for _ in range(9):
            socket.send_bytes(SILENCE)
        socket.send_bytes(SPEECH)
        socket.send_bytes(SILENCE)
        _, words = _heard_until_words(socket)
        socket.send_json({"type": "stop"})
        _next(socket, "transcript.final")

    assert words == "Hi Sarah."


def test_a_long_quiet_after_the_words_reaches_the_model_as_a_short_pause(runtime: Path) -> None:
    """The verifier's tapped "Please." followed by 11 s of quiet came back "Please, you can see
    that we'll see." from the model; with the quiet cut to a pause it came back "Please"."""
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_bytes(SPEECH)
        for _ in range(11):
            socket.send_bytes(SILENCE)
        socket.send_json({"type": "stop"})
        final = _next(socket, "transcript.final")

    assert final["text"] == "Hi Sarah."
    assert _runs(runtime)[-1] <= 1.5


def test_a_part_that_hangs_ends_the_take_in_an_error_not_the_words_so_far(
    runtime: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(local_stt, "FINISH_WITHIN", 1.0)
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_bytes(SPEECH)
        _next(socket, "transcript.partial")
        (runtime / "slow").touch()
        socket.send_bytes(SPEECH * 29)
        stopped = time.monotonic()
        socket.send_json({"type": "stop"})
        answer = _next(socket, "error")

    assert answer == {"type": "error", "code": "stt_unavailable"}
    assert time.monotonic() - stopped < 10
    assert takes.recent(db.connect()) == []


def test_a_long_retry_on_a_slow_computer_is_heard_part_by_part_within_the_deadline(
    runtime: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(local_stt, "FINISH_WITHIN", 2.0)
    (runtime / "pace").write_text("0.02")
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        for _ in range(120):
            socket.send_bytes(SPEECH)
        socket.send_json({"type": "stop"})
        while (event := socket.receive_json())["type"] == "transcript.partial":
            pass

    assert event["type"] == "transcript.final", event
    assert max(_runs(runtime)) <= 20


def test_esc_while_the_last_words_are_heard_drops_the_take(runtime: Path) -> None:
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_bytes(SPEECH)
        _next(socket, "transcript.partial")
        (runtime / "slow").touch()
        socket.send_bytes(SPEECH * 4)
        socket.send_json({"type": "stop"})
        cancelled = time.monotonic()
        socket.send_json({"type": "cancel"})
        with pytest.raises(WebSocketDisconnect):
            while True:
                assert "heard_ms" in socket.receive_json()

    assert time.monotonic() - cancelled < HANG_GUARD / 12
    assert takes.recent(db.connect()) == []


def test_a_press_while_the_model_downloads_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        error = socket.receive_json()

    assert error == {"type": "error", "code": "stt_preparing"}


def _heard_without_the_detector(
    socket: WebSocketTestSession, take_id: str = "take-1"
) -> tuple[list[int], str]:
    """A press of a second's quiet and then speech: how far the engine said it had heard, none
    of it said as checked by a voice detector, and the take's text."""
    socket.send_json({"type": "start", "take_id": take_id})
    socket.send_bytes(SILENCE)
    socket.send_bytes(SPEECH)
    socket.send_json({"type": "stop"})
    heard: list[int] = []
    while (event := socket.receive_json()).get("heard_ms") is not None:
        assert event == {"type": "transcript.partial", "text": "", "heard_ms": event["heard_ms"]}
        heard.append(event["heard_ms"])
    while event["type"] != "transcript.final":
        event = socket.receive_json()
    return heard, event["text"]


def test_a_press_without_the_voice_detector_is_heard_and_left_to_the_desktops_own_rules(
    runtime: Path,
) -> None:
    """The detector couldn't be fetched (its host blocked), Parakeet is on disk: the press is
    heard as before the detector, and the desktop, told nothing was checked, keeps its loudness
    rules."""
    local_models.location().weights(VOICE_DETECTOR).unlink()
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        heard, text = _heard_without_the_detector(socket)

    assert heard[0] == 0
    assert text == "Hi Sarah."


def test_a_press_while_the_voice_detector_downloads_is_heard_and_asks_for_it(
    runtime: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    detector = VOICE_DETECTOR
    local_models.location().weights(detector).unlink()
    models = local_models.LocalModels()
    clock = MovableClock(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))
    fetched: list[str] = []

    async def fetch(*asked: LocalModel) -> None:
        fetched.extend(model.id for model in asked)

    monkeypatch.setattr(models, "fetch", fetch)

    async def press() -> str:
        stream = await LocalStt(PARAKEET_V3, models, clock).open()
        await stream.send(SPEECH)
        return await stream.finish()

    assert asyncio.run(press()) == "Hi Sarah."
    asyncio.run(models.keep_ready(detector, desktop_on_line=False, now=clock().timestamp()))
    assert fetched == [detector.id]

    def downloading(_: LocalModel) -> local_models.ModelState:
        return "downloading"

    monkeypatch.setattr(models, "state", downloading)
    assert asyncio.run(press()) == "Hi Sarah."


def test_a_voice_detector_that_wont_load_leaves_the_press_heard_and_says_why_once(
    runtime: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A file of the right size that isn't the model, or ONNX Runtime failing: the press is heard
    without the detector, and the engine's log says why once, not at every press."""

    def broken(_: Path) -> voice_detector.Model:
        raise RuntimeError("INVALID_PROTOBUF: Load model failed")

    monkeypatch.setattr(voice_detector, "session_at", broken)
    client = rep_client(create_app())

    for press in ("take-1", "take-2"):
        with client.websocket_connect("/voice/dictate") as socket:
            _, text = _heard_without_the_detector(socket, press)
        assert text == "Hi Sarah."

    told = [r.getMessage() for r in caplog.records if "voice detector" in r.getMessage()]
    assert len(told) == 1, told
    assert "INVALID_PROTOBUF" in told[0]


def test_a_press_after_a_failed_download_asks_again_and_says_it_is_still_downloading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    models = local_models.LocalModels()
    clock = MovableClock(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))
    monkeypatch.setattr(
        local_models,
        "_network",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503))),
    )
    with pytest.raises(local_models.LocalModelsUnavailable):
        asyncio.run(models.fetch(PARAKEET_V3))
    tried: list[float] = []

    async def fetch(*asked: LocalModel) -> None:
        tried.append(1)

    monkeypatch.setattr(models, "fetch", fetch)

    with pytest.raises(SpeechToTextPreparing):
        asyncio.run(LocalStt(PARAKEET_V3, models, clock).open())
    asyncio.run(models.keep_ready(PARAKEET_V3, desktop_on_line=False, now=0.0))

    assert tried == [1]


def test_a_press_within_30_s_of_a_failed_try_says_the_download_failed_and_after_starts_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    models = local_models.LocalModels()
    clock = MovableClock(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))
    monkeypatch.setattr(
        local_models,
        "_network",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(503))),
    )
    tried_at = clock().timestamp()
    asyncio.run(models.keep_ready(PARAKEET_V3, desktop_on_line=True, now=tried_at))
    clock.now += timedelta(seconds=31)
    with pytest.raises(SpeechToTextPreparing):
        asyncio.run(LocalStt(PARAKEET_V3, models, clock).open())
    asyncio.run(models.keep_ready(PARAKEET_V3, desktop_on_line=True, now=clock().timestamp()))

    with pytest.raises(SpeechToTextDownloadFailed):
        asyncio.run(LocalStt(PARAKEET_V3, models, clock).open())


def test_a_press_once_a_wrong_copys_extra_try_failed_says_the_download_is_broken(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    models = local_models.LocalModels()
    clock = MovableClock(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))

    async def fetch(*asked: LocalModel) -> None:
        raise local_models.BadCopy("parakeet.gguf did not match")

    monkeypatch.setattr(models, "fetch", fetch)
    asyncio.run(models.keep_ready(PARAKEET_V3, desktop_on_line=True, now=clock().timestamp()))
    clock.now += timedelta(seconds=31)
    with pytest.raises(SpeechToTextPreparing):
        asyncio.run(LocalStt(PARAKEET_V3, models, clock).open())
    asyncio.run(models.keep_ready(PARAKEET_V3, desktop_on_line=True, now=clock().timestamp()))
    clock.now += timedelta(seconds=31)

    with pytest.raises(SpeechToTextBroken):
        asyncio.run(LocalStt(PARAKEET_V3, models, clock).open())


def test_a_warm_up_hears_half_a_second_of_silence_once(runtime: Path) -> None:
    asyncio.run(local_stt.warm_up(PARAKEET_V3))

    assert _runs(runtime) == [0.5]


def test_choosing_a_cloud_model_takes_effect_on_the_next_press_and_reports_a_missing_key(
    runtime: Path,
) -> None:
    from atlas import config
    from atlas.speech_models import GROQ_WHISPER

    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_bytes(SPEECH)
        socket.send_json({"type": "stop"})
        assert _next(socket, "transcript.final")["text"] == "Hi Sarah."

    config.save_speech_model(GROQ_WHISPER.id)
    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-2"})
        assert socket.receive_json() == {"type": "error", "code": "stt_key_refused"}
