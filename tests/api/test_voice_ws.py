import asyncio
from datetime import UTC, datetime
from typing import cast

from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect, WebSocketState

from atlas.api import voice_ws
from atlas.api.app import create_app
from atlas.store import db, takes
from tests.api.rep_client import rep_client
from tests.fakes.fake_stt import ScriptedSpeechToText

ONE_SECOND_OF_AUDIO = b"\x00\x00" * 16_000


def test_a_take_streams_audio_to_speech_to_text_and_answers_the_trimmed_text() -> None:
    stt = ScriptedSpeechToText(text="  Hi Sarah, see you Tuesday.  ")
    client = rep_client(create_app(speech_to_text=stt))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1", "app": "Mail"})
        socket.send_bytes(b"\x01\x00")
        socket.send_bytes(b"\x02\x00")
        socket.send_json({"type": "stop"})
        final = socket.receive_json()

    assert stt.streams[0].audio == [b"\x01\x00", b"\x02\x00"]
    assert final == {
        "type": "transcript.final",
        "take_id": "take-1",
        "text": "Hi Sarah, see you Tuesday.",
    }
    assert stt.opened == [("dictation", "take-1")]


def test_the_running_text_is_relayed_while_the_rep_speaks() -> None:
    stt = ScriptedSpeechToText(text="Hi Sarah", partials=["Hi", "Hi Sarah"])
    client = rep_client(create_app(speech_to_text=stt))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_bytes(b"\x01\x00")
        first = socket.receive_json()
        socket.send_bytes(b"\x02\x00")
        second = socket.receive_json()
        socket.send_json({"type": "stop"})
        socket.receive_json()

    assert [first, second] == [
        {"type": "transcript.partial", "text": "Hi"},
        {"type": "transcript.partial", "text": "Hi Sarah"},
    ]


def test_a_cancelled_take_drops_the_stream_and_answers_nothing() -> None:
    stt = ScriptedSpeechToText(text="never typed")
    client = rep_client(create_app(speech_to_text=stt))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_bytes(b"\x01\x00")
        socket.send_json({"type": "cancel"})
        reply = socket.receive()

    assert reply["type"] == "websocket.close"
    assert stt.streams[0].closed
    assert not stt.streams[0].finished
    assert takes.recent(db.connect()) == []


def test_the_take_is_saved_with_where_the_text_went() -> None:
    stt = ScriptedSpeechToText(text="Hi Sarah")
    client = rep_client(create_app(speech_to_text=stt))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1", "app": "Mail"})
        socket.send_bytes(ONE_SECOND_OF_AUDIO)
        socket.send_json({"type": "stop"})
        socket.receive_json()
        socket.send_json({"type": "outcome", "outcome": "typed"})
        assert socket.receive()["type"] == "websocket.close"

    [take] = takes.recent(db.connect())
    assert (take.id, take.app, take.text, take.outcome, take.audio_ms) == (
        "take-1",
        "Mail",
        "Hi Sarah",
        "typed",
        1000,
    )


def test_speech_to_text_being_down_is_reported_before_the_rep_wastes_a_take() -> None:
    client = rep_client(create_app(speech_to_text=ScriptedSpeechToText(unavailable=True)))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        error = socket.receive_json()
        assert socket.receive()["type"] == "websocket.close"

    assert error == {"type": "error", "code": "stt_unavailable"}


def test_a_start_frame_that_breaks_the_contract_is_refused() -> None:
    client = rep_client(create_app(speech_to_text=ScriptedSpeechToText()))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start"})
        error = socket.receive_json()

    assert error == {"type": "error", "code": "bad_request"}


def test_a_desktop_that_vanishes_mid_take_leaves_nothing_behind() -> None:
    stt = ScriptedSpeechToText(text="half a thought")
    client = rep_client(create_app(speech_to_text=stt))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_bytes(b"\x01\x00")
        socket.close()

    client.close()
    assert stt.streams[0].closed
    assert takes.recent(db.connect()) == []


def test_audio_that_straggles_in_after_stop_doesnt_lose_the_take() -> None:
    stt = ScriptedSpeechToText(text="Hi Sarah")
    client = rep_client(create_app(speech_to_text=stt))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        socket.send_json({"type": "stop"})
        socket.receive_json()
        socket.send_bytes(b"\x05\x00")
        socket.send_json({"type": "outcome", "outcome": "pasted"})
        assert socket.receive()["type"] == "websocket.close"

    [take] = takes.recent(db.connect())
    assert take.outcome == "pasted"


def test_a_desktop_already_gone_when_its_socket_closes_leaves_no_error() -> None:
    class GoneDesktop:
        client_state = WebSocketState.CONNECTED
        application_state = WebSocketState.CONNECTED

        async def close(self) -> None:
            raise WebSocketDisconnect(code=1006)

    asyncio.run(voice_ws._close(cast(WebSocket, GoneDesktop())))  # pyright: ignore[reportPrivateUsage] - the close every take ends with


def test_a_broken_download_is_reported_as_such() -> None:
    client = rep_client(create_app(speech_to_text=ScriptedSpeechToText(broken=True)))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        error = socket.receive_json()

    assert error == {"type": "error", "code": "stt_download_broken"}


def test_a_download_cut_off_is_reported_as_such() -> None:
    client = rep_client(create_app(speech_to_text=ScriptedSpeechToText(download_failed=True)))

    with client.websocket_connect("/voice/dictate") as socket:
        socket.send_json({"type": "start", "take_id": "take-1"})
        error = socket.receive_json()

    assert error == {"type": "error", "code": "stt_download_failed"}


def test_a_desktop_gone_before_its_words_are_sent_leaves_no_error() -> None:
    class LeftBeforeTheWords:
        scope: dict[str, object] = {}
        client_state = WebSocketState.CONNECTED
        application_state = WebSocketState.CONNECTED

        def __init__(self) -> None:
            self.frames: list[dict[str, object]] = [
                {"type": "websocket.receive", "text": '{"type": "start", "take_id": "take-1"}'},
                {"type": "websocket.receive", "bytes": b"\x01\x00"},
                {"type": "websocket.receive", "text": '{"type": "stop"}'},
            ]

        async def accept(self, subprotocol: str | None = None) -> None:
            pass

        async def receive(self) -> dict[str, object]:
            if self.frames:
                return self.frames.pop(0)
            await asyncio.Event().wait()
            raise AssertionError

        async def send_text(self, text: str) -> None:
            raise WebSocketDisconnect(code=1006)

        async def close(self) -> None:
            raise WebSocketDisconnect(code=1006)

    stt = ScriptedSpeechToText(text="Hi Sarah", partials=["Hi"])
    socket = cast(WebSocket, LeftBeforeTheWords())
    serve = voice_ws._serve  # pyright: ignore[reportPrivateUsage] - each take runs through it
    take = voice_ws._take  # pyright: ignore[reportPrivateUsage] - the take on Dictate's socket

    asyncio.run(serve(socket, stt, lambda: datetime(2026, 12, 8, tzinfo=UTC), take))
