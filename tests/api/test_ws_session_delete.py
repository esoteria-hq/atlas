"""Deleting a stored session over /ws: it goes with its messages, never while a run is going."""

from contextlib import closing

import pytest

from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session
from atlas.store.usage import model_calls
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI, Hold

NOW = 1_791_558_000.0


def _new_session(fake_openai: FakeOpenAI, rpc: Rpc, text: str) -> str:
    fake_openai.reply("Acme renews in March.")
    session_id: str = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, text)
    return session_id


def _refusal(rpc: Rpc, method: str, session_id: str) -> int:
    with pytest.raises(RpcError) as refused:
        rpc.call(method, {"session_id": session_id})
    return refused.value.code


def test_delete_removes_the_session_and_all_its_messages(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    deleted = _new_session(fake_openai, rpc, "How is Acme doing?")
    kept = _new_session(fake_openai, rpc, "And Acme's renewal?")

    answer = rpc.call("session.delete", {"session_id": deleted})

    assert answer == {}
    assert [entry["id"] for entry in rpc.call("session.list")["sessions"]] == [kept]
    assert [hit["id"] for hit in rpc.call("session.search", {"query": "acme"})["sessions"]] == [
        kept
    ]
    assert _refusal(rpc, "session.history", deleted) == 4004
    assert _refusal(rpc, "session.resume", deleted) == 4004


def test_a_deleted_session_cannot_be_caught_up_on(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Acme renews in March.")
    created = rpc.call("session.create")
    rpc.submit(created["session_id"], "How is Acme doing?")
    rpc.call("session.delete", {"session_id": created["session_id"]})

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "session.events.since",
            {"session_id": created["session_id"], "epoch": created["epoch"], "last_seen": 0},
        )

    assert refused.value.code == 4004


def test_a_deleted_sessions_spend_stays_on_the_books(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = _new_session(fake_openai, rpc, "How is Acme doing?")

    rpc.call("session.delete", {"session_id": session_id})

    with closing(connect()) as db:
        assert [call.task for call in model_calls(db, session_id)] == ["run"]


def test_a_deleted_session_takes_no_more_messages(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session_id = _new_session(fake_openai, rpc, "How is Acme doing?")
    rpc.call("session.delete", {"session_id": session_id})

    with pytest.raises(RpcError) as refused:
        rpc.call("prompt.submit", {"session_id": session_id, "text": "Still there?"})

    assert refused.value.code == 4004
    assert rpc.call("session.list")["sessions"] == []


def test_delete_stops_a_running_task_and_removes_its_session(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(hold, "Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})

    assert rpc.call("session.delete", {"session_id": session_id}) == {}
    hold.release()
    assert rpc.call("session.list")["sessions"] == []
    assert rpc.call("task.list", {"session_id": session_id})["tasks"] == []
    assert _refusal(rpc, "session.history", session_id) == 4004


def test_a_session_never_stored_cannot_be_deleted(rpc: Rpc) -> None:
    unsent = rpc.call("session.create")["session_id"]

    assert _refusal(rpc, "session.delete", unsent) == 4004


def test_a_session_compose_or_a_job_started_cannot_be_deleted_from_chat(rpc: Rpc) -> None:
    with closing(connect()) as db:
        create_session(db, "job-session", source="job", model="gpt-6-luna", now=NOW)
        add_message(db, "job-session", Message("user", "Check for Acme replies"), now=NOW)

    assert _refusal(rpc, "session.delete", "job-session") == 4004
