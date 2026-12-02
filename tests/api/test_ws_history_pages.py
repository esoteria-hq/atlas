"""session.history a page at a time (.scratch/context-and-cache/spec.md, Reopening a chat): with
`turns`, the newest that many of the rep's messages and the replies after them, and `older`, the
`before` that asks for the page ahead; without `turns`, the whole conversation, as desktops built
before pages ask for it."""

from contextlib import closing

from atlas.store import sessions
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc


def _long_session(rpc: Rpc, turns: int) -> str:
    session_id = rpc.call("session.create")["session_id"]
    with closing(connect()) as database:
        sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=1.0)
        for n in range(turns):
            sessions.add_message(database, session_id, sessions.Message("user", f"Q{n}"), now=2.0)
            sessions.add_message(
                database, session_id, sessions.Message("assistant", f"A{n}"), now=2.0
            )
    return session_id


def _texts(page: Json) -> list[str]:
    return [
        message["text"] if message["role"] == "rep" else message["parts"][0]["text"]
        for message in page["messages"]
    ]


def test_a_long_chat_comes_back_newest_page_first_and_each_page_names_the_one_before(
    rpc: Rpc,
) -> None:
    session_id = _long_session(rpc, 250)

    newest = rpc.call("session.history", {"session_id": session_id, "turns": 100})
    middle = rpc.call(
        "session.history", {"session_id": session_id, "turns": 100, "before": newest["older"]}
    )
    first = rpc.call(
        "session.history", {"session_id": session_id, "turns": 100, "before": middle["older"]}
    )

    assert _texts(newest)[:2] == ["Q150", "A150"] and _texts(newest)[-1] == "A249"
    assert len(newest["messages"]) == 200
    assert _texts(middle)[0] == "Q50" and _texts(middle)[-1] == "A149"
    assert _texts(first)[0] == "Q0" and _texts(first)[-1] == "A49"
    assert first["older"] is None


def test_without_turns_the_whole_conversation_comes_back(rpc: Rpc) -> None:
    session_id = _long_session(rpc, 120)

    whole = rpc.call("session.history", {"session_id": session_id})

    assert len(whole["messages"]) == 240
    assert whole["older"] is None


def test_a_page_never_starts_at_a_correction_inside_a_reply(rpc: Rpc) -> None:
    session_id = rpc.call("session.create")["session_id"]
    with closing(connect()) as database:
        sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=1.0)
        for message in [
            sessions.Message("user", "Q0"),
            sessions.Message("assistant", "A0"),
            sessions.Message("user", "Q1"),
            sessions.Message("assistant", "Working on it"),
            sessions.Message(
                "user",
                "Actually, Globex",
                display_metadata=sessions.DisplayMetadata(out_of_band=True),
            ),
            sessions.Message("assistant", "Globex then."),
        ]:
            sessions.add_message(database, session_id, message, now=2.0)

    page = rpc.call("session.history", {"session_id": session_id, "turns": 1})

    assert [message["role"] for message in page["messages"]] == ["rep", "atlas"]
    assert page["messages"][0]["text"] == "Q1"
    assert page["older"] is not None
