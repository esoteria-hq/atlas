"""A message the user sends runs once: sent again under its id it answers as it first did, and
prompt.status says whether it landed, even after the socket dropped before its answer."""

from collections.abc import Generator
from contextlib import contextmanager

from fastapi.testclient import TestClient

from atlas.api.app import create_app
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_compression import SUMMARY, long_session
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.side_calls import is_compression_call


def _send(rpc: Rpc, session_id: str, text: str, client_message_id: str) -> Json:
    return rpc.call(
        "prompt.submit",
        {"session_id": session_id, "text": text, "client_message_id": client_message_id},
    )


def _status(rpc: Rpc, session_id: str, client_message_id: str) -> Json:
    return rpc.call(
        "prompt.status", {"session_id": session_id, "client_message_id": client_message_id}
    )


def _asked(rpc: Rpc, session_id: str) -> list[str]:
    """What the user said in the session, in order: their messages and their corrections."""
    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    return [
        said["text"]
        for message in history
        for said in ([message] if message["role"] == "rep" else message["parts"])
        if said is message or said["kind"] == "correction"
    ]


def test_a_message_sent_again_under_its_id_answers_as_it_first_did_and_runs_once(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]
    first = _send(rpc, session_id, "How is Acme doing?", "m-1")
    rpc.events_until_complete()

    again = _send(rpc, session_id, "How is Acme doing?", "m-1")

    assert again == first == {"status": "streaming", "message_id": first["message_id"]}
    assert _asked(rpc, session_id) == ["How is Acme doing?"]
    assert rpc.received() == []


def test_prompt_status_says_whether_a_message_landed(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]
    before = _status(rpc, session_id, "m-1")
    sent = _send(rpc, session_id, "How is Acme doing?", "m-1")
    rpc.events_until_complete()

    assert before == {"received": False, "message_id": None}
    assert _status(rpc, session_id, "m-1") == {
        "received": True,
        "message_id": sent["message_id"],
    }
    assert _status(rpc, session_id, "m-2") == {"received": False, "message_id": None}


def test_a_correction_whose_socket_dropped_while_it_waited_lands_once_and_status_waits_for_it(
    fake_openai: FakeOpenAI, client: TestClient
) -> None:
    with client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        session_id = long_session(fake_openai, rpc)
        summarizing = Hold()
        fake_openai.reply(summarizing, SUMMARY, when=is_compression_call)
        _send(rpc, session_id, "And Globex?", "m-1")
        summarizing.wait_reached()
        fake_openai.reply("Globex is stalled; Initech closes Friday.")
        rpc.send(
            "prompt.submit",
            {"session_id": session_id, "text": "And Initech too", "client_message_id": "m-2"},
        )
        assert rpc.call("ping") == {}

    with client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        rpc.call("session.resume", {"session_id": session_id})
        asked = rpc.send("prompt.status", {"session_id": session_id, "client_message_id": "m-2"})
        # The correction still waits for the compression, and so does the answer.
        assert rpc.call("ping") == {}
        summarizing.release()
        landed = rpc.answer(asked)
        rpc.events_until_complete()
        again = _send(rpc, session_id, "And Initech too", "m-2")
        said = _asked(rpc, session_id)

    assert landed == {"received": True, "message_id": landed["message_id"]}
    assert again == {"status": "steered", "message_id": landed["message_id"]}
    assert said[-2:] == ["And Globex?", "And Initech too"]


def test_after_a_restart_a_message_sent_again_under_its_id_does_not_run_again(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply("Acme renews in March.")
    with _engine(fake_openai, clock) as rpc:
        session_id = rpc.call("session.create")["session_id"]
        first = _send(rpc, session_id, "How is Acme doing?", "m-1")
        rpc.events_until_complete()

    with _engine(fake_openai, clock) as rpc:
        landed = _status(rpc, session_id, "m-1")
        again = _send(rpc, session_id, "How is Acme doing?", "m-1")
        asked = _asked(rpc, session_id)

    assert landed == {"received": True, "message_id": first["message_id"]}
    assert again == first
    assert asked == ["How is Acme doing?"]


def test_a_background_ask_sent_again_after_a_restart_goes_on_in_its_chat_and_says_it_once(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # A background ask makes its chat and sends its message under the ask's key; the engine
    # restarted before the desktop had the answers, so the ask goes again under the same key.
    fake_openai.reply("Drafted.")
    with _engine(fake_openai, clock) as rpc:
        made = rpc.call("session.create", {"request_key": "k-1"})["session_id"]
        first = _send(rpc, made, "Draft a check-in to Dana", "k-1")
        rpc.events_until_complete()

    with _engine(fake_openai, clock) as rpc:
        again = rpc.call("session.create", {"request_key": "k-1"})["session_id"]
        sent_again = _send(rpc, again, "Draft a check-in to Dana", "k-1")
        asked = _asked(rpc, made)

    assert again == made
    assert sent_again == first
    assert asked == ["Draft a check-in to Dana"]


def test_a_chat_made_under_a_key_before_a_restart_is_made_again_for_its_message(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # The chat was made, but the restart came before its answer, so no message went.
    fake_openai.reply("Drafted.")
    with _engine(fake_openai, clock) as rpc:
        rpc.call("session.create", {"request_key": "k-1"})

    with _engine(fake_openai, clock) as rpc:
        again = rpc.call("session.create", {"request_key": "k-1"})["session_id"]
        _send(rpc, again, "Draft a check-in to Dana", "k-1")
        rpc.events_until_complete()
        asked = _asked(rpc, again)

    assert asked == ["Draft a check-in to Dana"]


def test_nothing_landed_in_a_session_the_engine_never_stored(rpc: Rpc) -> None:
    assert _status(rpc, "never-created", "m-1") == {"received": False, "message_id": None}


@contextmanager
def _engine(fake_openai: FakeOpenAI, clock: MovableClock) -> Generator[Rpc]:
    """One run of the engine on the test's ATLAS_HOME, with one client socket."""
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)
