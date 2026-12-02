"""The rep's thumbs on a reply over /ws: reply.rate keeps it with the reply, session.history shows
it, and a message with no reply of the rep's to rate is refused."""

from contextlib import closing

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store.db import connect
from atlas.store.sessions import DisplayMetadata, Message, add_message, create_session
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI


def _history(rpc: Rpc, session_id: str) -> list[Json]:
    return rpc.call("session.history", {"session_id": session_id})["messages"]


def _asked(fake_openai: FakeOpenAI, rpc: Rpc, *questions: str) -> tuple[str, list[int]]:
    """A chat session where the rep asked `questions`, each answered; with their messages' ids."""
    session_id: str = rpc.call("session.create")["session_id"]
    for question in questions:
        fake_openai.reply(f"About {question}.")
        rpc.submit(session_id, question)
    asked = [m["id"] for m in _history(rpc, session_id) if m["role"] == "rep"]
    return session_id, asked


def _ratings(rpc: Rpc, session_id: str) -> list[str | None]:
    return [m["rating"] for m in _history(rpc, session_id) if m["role"] == "atlas"]


def _rate(rpc: Rpc, session_id: str, message_id: int, rating: str | None) -> Json:
    return rpc.call(
        "reply.rate", {"session_id": session_id, "message_id": message_id, "rating": rating}
    )


def test_a_rating_lands_on_the_reply_to_that_message_and_changes_and_comes_off(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, (first, _) = _asked(fake_openai, rpc, "Acme", "Globex")

    rated = _rate(rpc, session_id, first, "up")
    up = _ratings(rpc, session_id)
    _rate(rpc, session_id, first, "down")
    down = _ratings(rpc, session_id)
    cleared = _rate(rpc, session_id, first, None)

    assert rated == {"rating": "up"}
    assert up == ["up", None]
    assert down == ["down", None]
    assert cleared == {"rating": None}
    assert _ratings(rpc, session_id) == [None, None]
    # The rep's messages never carry one.
    assert {m["rating"] for m in _history(rpc, session_id) if m["role"] == "rep"} == {None}


def test_a_rating_lands_past_a_correction_the_run_took_in(rpc: Rpc) -> None:
    session_id = "s-corrected"
    with closing(connect()) as connection:
        create_session(connection, session_id, source="chat", model="gpt-6", now=1.0)
        asked = add_message(connection, session_id, Message("user", "Brief me on Acme"), now=1.0)
        corrected = DisplayMetadata(out_of_band=True)
        add_message(
            connection,
            session_id,
            Message("user", "Their CFO only", display_metadata=corrected),
            now=2.0,
        )
        add_message(connection, session_id, Message("assistant", "Their CFO is Jo."), now=3.0)

    _rate(rpc, session_id, asked, "up")

    (_, reply) = _history(rpc, session_id)
    assert reply["rating"] == "up"
    assert [part["kind"] for part in reply["parts"]] == ["correction", "text"]


@pytest.mark.parametrize("which", ["the reply", "no message", "a correction"])
def test_anything_but_a_rep_message_with_a_reply_is_refused(rpc: Rpc, which: str) -> None:
    session_id = "s-refused"
    with closing(connect()) as connection:
        create_session(connection, session_id, source="chat", model="gpt-6", now=1.0)
        add_message(connection, session_id, Message("user", "Brief me on Acme"), now=1.0)
        correction = add_message(
            connection,
            session_id,
            Message("user", "Their CFO only", display_metadata=DisplayMetadata(out_of_band=True)),
            now=2.0,
        )
        reply = add_message(connection, session_id, Message("assistant", "Jo."), now=3.0)
    message_id = {"the reply": reply, "no message": reply + 100, "a correction": correction}[which]

    with pytest.raises(RpcError) as refused:
        _rate(rpc, session_id, message_id, "up")

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert _ratings(rpc, session_id) == [None]


def test_a_question_with_no_reply_yet_is_refused(rpc: Rpc) -> None:
    session_id = "s-unanswered"
    with closing(connect()) as connection:
        create_session(connection, session_id, source="chat", model="gpt-6", now=1.0)
        asked = add_message(connection, session_id, Message("user", "Brief me on Acme"), now=1.0)

    with pytest.raises(RpcError) as refused:
        _rate(rpc, session_id, asked, "down")

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS


def test_a_session_chat_doesnt_know_is_not_found(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        _rate(rpc, "no-such-session", 1, "up")

    assert refused.value.code == RpcErrorCode.SESSION_NOT_FOUND
