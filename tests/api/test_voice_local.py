"""Dictate and Compose on an engine with no Deepgram key: Atlas hears the press on this computer
with its local Parakeet, and says so in plain words while the model is still downloading."""

import sys
from pathlib import Path

import pytest

from atlas import local_models
from atlas.api.app import create_app
from atlas.speech_models import PARAKEET_V3
from tests.api.rep_client import rep_client

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="Atlas pins no local speech runtime for Windows"
)

SPEECH = b"\x00\x10" * 16_000
SILENCE = b"\x00\x00" * 16_000

# Stands in for `nemo-speech transcribe <take.wav> --model <weights> ... -o <text file>`: hears
# "Hi Sarah." in any take with sound in it, nothing in silence.
_RUNTIME = f"""#!{sys.executable}
import sys
import wave
from pathlib import Path

operation, take, *options = sys.argv[1:]
assert operation == "transcribe" and Path(options[options.index("--model") + 1]).is_file()
with wave.open(take) as audio:
    sound = any(audio.readframes(audio.getnframes()))
Path(options[options.index("-o") + 1]).write_text("Hi Sarah." if sound else "")
"""


@pytest.fixture
def parakeet_on_disk(monkeypatch: pytest.MonkeyPatch) -> Path:
    """The pinned runtime and Parakeet v3 where the installer leaves them, Parakeet's weights a
    sparse file of their pinned size."""
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    place = local_models.location()
    place.executable.parent.mkdir(parents=True)
    place.executable.write_text(_RUNTIME)
    place.executable.chmod(0o700)
    weights = place.weights(PARAKEET_V3)
    with weights.open("wb") as file:
        file.truncate(PARAKEET_V3.weights.size)
    return place.folder


def test_a_press_with_no_deepgram_key_is_heard_on_this_computer(parakeet_on_disk: Path) -> None:
    client = rep_client(create_app())

    for route in ("/voice/dictate", "/voice/compose"):
        with client.websocket_connect(route) as socket:
            socket.send_json({"type": "start", "take_id": "take-1", "app": "Mail"})
            socket.send_bytes(SPEECH)
            socket.send_json({"type": "stop"})
            final = socket.receive_json()

        assert final == {"type": "transcript.final", "take_id": "take-1", "text": "Hi Sarah."}


def test_a_tapped_press_hears_its_first_words_before_its_release(parakeet_on_disk: Path) -> None:
    # The desktop ends a tapped press with "Didn't catch that" unless words arrive within 4 s.
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_bytes(SILENCE)
        for _ in range(3):
            socket.send_bytes(SPEECH)
        partial = socket.receive_json()
        socket.send_json({"type": "stop"})
        final = socket.receive_json()

    assert partial == {"type": "transcript.partial", "text": "Hi Sarah."}
    assert final["text"] == "Hi Sarah."


def test_a_press_while_the_model_downloads_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    client = rep_client(create_app())

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        error = socket.receive_json()

    assert error == {"type": "error", "code": "stt_preparing"}
