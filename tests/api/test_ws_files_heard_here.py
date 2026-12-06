"""A voice note or a video sent in chat on an engine with no Deepgram key: Atlas hears it on this
computer with the speech model the user chose, as it hears Dictate and Compose."""

import json
import sys
from typing import Any

import pytest

from atlas import local_models, paths
from atlas.speech_models import PARAKEET_V3, SPEAKER_LABELS
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.fakes import fake_speech_runtime
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_speech_runtime import recording, tone

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="Atlas pins no local speech runtime for Windows"
)

MB = 1024 * 1024


@pytest.fixture
def chosen_model() -> str | None:
    """The speech model config.yaml's `voice:` names; none by default."""
    return None


@pytest.fixture
def app_options(monkeypatch: pytest.MonkeyPatch, chosen_model: str | None) -> dict[str, Any]:
    """No Deepgram key, the user's choice written before the engine starts, and the runtime and
    both models where the installer leaves them, each model's weights a sparse file of its pinned
    size."""
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    if chosen_model:
        paths.config_file().write_text(f"voice:\n  speech_model: {chosen_model}\n")
    place = local_models.location()
    fake_speech_runtime.install(place.executable)
    for model in (PARAKEET_V3, SPEAKER_LABELS):
        with place.weights(model).open("wb") as weights:
            weights.truncate(model.weights.size)
    return {}


def reads(fake_openai: FakeOpenAI) -> dict[str, dict[str, Any]]:
    return {
        item["call_id"]: json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output"
    }


def test_a_voice_note_and_a_video_are_heard_on_this_computer(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    note = recording("ipod", tone(7, 48_000, [(0, 7)]))
    demo = recording("mp4", tone(7, 48_000, [(0, 7)]), video="mpeg4")
    voice_note = upload(rpc, session, "Voice note.m4a", note, "audio/x-m4a", chunk=MB)
    video = upload(rpc, session, "demo.mp4", demo, "video/mp4", chunk=MB)
    fake_openai.reply(
        ToolCall("ReadMessageFile", {"file_id": voice_note}, call_id="read-note"),
        ToolCall("ReadMessageFile", {"file_id": video}, call_id="read-video"),
    )
    fake_openai.reply("Sarah's pilot starts on Monday.")

    send(rpc, session, "What do these say?", [voice_note, video])

    read = reads(fake_openai)
    for each in ("read-note", "read-video"):
        assert read[each]["text"] == "Speaker 1 (0:00:00): Hi Sarah, the pilot starts on Monday."
        assert (read[each]["length"], read[each]["speakers"]) == ("0:00:07", 1)
    assert read["read-note"]["message"] == "Heard Voice note.m4a: 0:00:07, 1 speaker."


@pytest.mark.parametrize("chosen_model", ["deepgram-nova-3"])
def test_a_user_who_chose_deepgram_with_no_key_is_told_atlas_cant_listen(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    note = recording("ipod", tone(2, 48_000, [(0, 2)]))
    call = upload(rpc, session, "call.m4a", note, "audio/mp4", chunk=MB)
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": call}, call_id="read-1"))
    fake_openai.reply("I can't listen to it here.")

    send(rpc, session, "What did they object to?", [call])

    assert reads(fake_openai)["read-1"] == {
        "error": "Atlas can't listen to audio here, so it can't read call.m4a."
    }
