"""WS /voice/compose: a Compose press's words, transcribed and handed back, never saved."""

from contextlib import closing

from atlas.api.app import create_app
from atlas.store import db, takes
from tests.api.rep_client import rep_client
from tests.fakes.fake_stt import ScriptedSpeechToText


def test_a_press_streams_its_audio_and_gets_back_the_words_and_nothing_is_saved() -> None:
    stt = ScriptedSpeechToText(text="  reply saying Thursday works  ", partials=["reply"])
    client = rep_client(create_app(speech_to_text=stt))

    with client.websocket_connect("/voice/compose") as socket:
        socket.send_json({"type": "start", "take_id": "press-1", "app": "Google Chrome"})
        socket.send_bytes(b"\x01\x00")
        partial = socket.receive_json()
        socket.send_json({"type": "stop"})
        final = socket.receive_json()

    assert stt.streams[0].audio == [b"\x01\x00"]
    assert stt.opened == [("compose", "press-1")]
    assert partial == {"type": "transcript.partial", "text": "reply"}
    assert final == {
        "type": "transcript.final",
        "take_id": "press-1",
        "text": "reply saying Thursday works",
    }
    with closing(db.connect()) as connection:
        assert takes.recent(connection) == []


def test_a_cancelled_press_answers_nothing() -> None:
    stt = ScriptedSpeechToText(text="never mind")
    client = rep_client(create_app(speech_to_text=stt))

    with client.websocket_connect("/voice/compose") as socket:
        socket.send_json({"type": "start", "take_id": "press-1"})
        socket.send_bytes(b"\x01\x00")
        socket.send_json({"type": "cancel"})

    assert stt.streams[0].closed
