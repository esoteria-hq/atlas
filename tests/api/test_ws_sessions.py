"""Stored sessions over /ws: listing them, reading one's history, resuming one to continue it."""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.store.db import connect
from atlas.store.sessions import Message, Source, ToolCall, add_message, create_session
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, Reasoning, conversation, prompt_sent

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


OCT_9_3PM = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()


def _listed(rpc: Rpc) -> list[str]:
    return [entry["id"] for entry in rpc.call("session.list")["sessions"]]


def _new_session(rpc: Rpc, text: str) -> str:
    session_id: str = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, text)
    return session_id


def test_the_list_holds_chat_sessions_most_recently_active_first(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    for answer in ["Acme renews in March.", "Globex is stalled.", "It moved to April."]:
        fake_openai.reply(answer)
    acme = _new_session(rpc, "How is Acme doing?")
    clock.now = datetime(2026, 10, 9, 16, 0, tzinfo=UTC)
    globex = _new_session(rpc, "And Globex?")
    clock.now = datetime(2026, 10, 10, 9, 30, tzinfo=UTC)

    rpc.submit(acme, "Did the Acme renewal move?")
    listed = rpc.call("session.list")

    assert listed == {
        "sessions": [
            {
                "id": acme,
                "title": "",
                "preview": "How is Acme doing?",
                "last_activity_at": datetime(2026, 10, 10, 9, 30, tzinfo=UTC).timestamp(),
                "last_reply_at": datetime(2026, 10, 10, 9, 30, tzinfo=UTC).timestamp(),
                "area": None,
                "starter": None,
                "code": None,
                "chat_mode": "teammate",
                "teammate_id": None,
                "model_override": None,
                "effort_override": None,
            },
            {
                "id": globex,
                "title": "",
                "preview": "And Globex?",
                "last_activity_at": datetime(2026, 10, 9, 16, 0, tzinfo=UTC).timestamp(),
                "last_reply_at": datetime(2026, 10, 9, 16, 0, tzinfo=UTC).timestamp(),
                "area": None,
                "starter": None,
                "code": None,
                "chat_mode": "teammate",
                "teammate_id": None,
                "model_override": None,
                "effort_override": None,
            },
        ]
    }


def test_a_session_never_sent_a_message_is_not_listed(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Hello.")
    sent = _new_session(rpc, "Hi")

    rpc.call("session.create")

    assert _listed(rpc) == [sent]


def test_a_session_is_listed_as_soon_as_its_first_message_is_accepted(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(hold, "Acme renews in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})

    listed = rpc.call("session.list")["sessions"]
    hold.release()
    rpc.events_until_complete()

    assert [(entry["id"], entry["preview"]) for entry in listed] == [
        (session_id, "How is Acme doing?")
    ]


def test_compose_job_and_event_sessions_are_never_listed(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply("Hello.")
    chat = _new_session(rpc, "Hi")
    with closing(connect()) as db:
        for source in ("compose", "job", "event"):
            _store_session(db, f"{source}-session", source=source, now=OCT_9_3PM + 3600)

    assert _listed(rpc) == [chat]


def test_a_step_still_calling_a_tool_is_not_a_reply(rpc: Rpc) -> None:
    with closing(connect()) as db:
        _store_session(db, "acme", source="chat", now=OCT_9_3PM)
        add_message(db, "acme", Message("assistant", "Acme renews in March."), now=OCT_9_3PM + 60)
        add_message(db, "acme", Message("user", "Did it move?"), now=OCT_9_3PM + 120)
        call = ToolCall("call-1", "search_email", '{"query": "Acme renewal"}')
        add_message(
            db, "acme", Message("assistant", "Checking.", tool_calls=(call,)), now=OCT_9_3PM + 180
        )
        add_message(
            db, "acme", Message("tool", "No new mail.", tool_call_id="call-1"), now=OCT_9_3PM + 240
        )

    [entry] = rpc.call("session.list")["sessions"]

    assert (entry["last_activity_at"], entry["last_reply_at"]) == (OCT_9_3PM + 240, OCT_9_3PM + 60)


def test_a_message_atlas_sent_is_a_reply_though_its_turn_ends_without_words(rpc: Rpc) -> None:
    # Atlas talks through SendToUser (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
    with closing(connect()) as db:
        _store_session(db, "japan", source="chat", now=OCT_9_3PM)
        send = ToolCall("call-1", "SendToUser", '{"content": "Your Japan dashboard is up."}')
        add_message(db, "japan", Message("assistant", "", tool_calls=(send,)), now=OCT_9_3PM + 60)
        add_message(
            db,
            "japan",
            Message("tool", '{"sent": true}', tool_call_id="call-1", tool_name="SendToUser"),
            now=OCT_9_3PM + 61,
        )
        refused = ToolCall("call-2", "SendToUser", '{"content": ""}')
        add_message(
            db, "japan", Message("assistant", "", tool_calls=(refused,)), now=OCT_9_3PM + 120
        )
        add_message(
            db,
            "japan",
            Message(
                "tool",
                '{"error": "Nothing to send."}',
                tool_call_id="call-2",
                tool_name="SendToUser",
            ),
            now=OCT_9_3PM + 121,
        )
        add_message(db, "japan", Message("assistant", ""), now=OCT_9_3PM + 180)

    [entry] = rpc.call("session.list")["sessions"]

    assert entry["last_reply_at"] == OCT_9_3PM + 61


def _store_session(db: sqlite3.Connection, session_id: str, *, source: Source, now: float) -> None:
    create_session(db, session_id, source=source, model="gpt-6-luna", now=now)
    add_message(db, session_id, Message("user", "Draft the Acme follow-up"), now=now)


def test_the_preview_is_the_first_message_on_one_line_cut_at_60_characters(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Here is the brief.")
    fake_openai.reply("Done.")
    first = (
        "Brief me on Acme:\n\n- who signs\n- when it renews   and what changed since our last call"
    )
    session_id = _new_session(rpc, first)
    rpc.submit(session_id, "Shorter please")

    [entry] = rpc.call("session.list")["sessions"]

    assert entry["preview"] == "Brief me on Acme: - who signs - when it renews and what chan…"


def test_the_list_can_be_limited_to_the_most_recent_sessions(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply("Hello.")
    fake_openai.reply("Hello again.")
    _new_session(rpc, "Hi")
    clock.now = datetime(2026, 10, 9, 16, 0, tzinfo=UTC)
    latest = _new_session(rpc, "Hi again")

    listed = rpc.call("session.list", {"limit": 1})["sessions"]

    assert [entry["id"] for entry in listed] == [latest]


def test_history_returns_the_whole_session_as_the_rep_sees_it_in_order(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply(Reasoning("enc-1"), "Acme renews in March.")
    fake_openai.reply("It moved to April.")
    session_id = _new_session(rpc, "How is Acme doing?")
    clock.now = datetime(2026, 10, 10, 9, 30, tzinfo=UTC)
    rpc.submit(session_id, "Did the renewal move?")

    messages = rpc.call("session.history", {"session_id": session_id})["messages"]

    oct_10 = datetime(2026, 10, 10, 9, 30, tzinfo=UTC).timestamp()
    assert [(m["role"], m["text"], m["created_at"]) for m in messages] == [
        ("rep", "How is Acme doing?", OCT_9_3PM),
        ("atlas", "Acme renews in March.", OCT_9_3PM),
        ("rep", "Did the renewal move?", oct_10),
        ("atlas", "It moved to April.", oct_10),
    ]
    ids = [m["id"] for m in messages]
    assert ids == sorted(set(ids))


def test_the_history_of_a_session_never_stored_is_not_found(rpc: Rpc) -> None:
    unsent = rpc.call("session.create")["session_id"]

    with pytest.raises(RpcError) as refused:
        rpc.call("session.history", {"session_id": unsent})

    assert refused.value.code == 4004


def test_resume_attaches_this_client_and_returns_the_run_going_as_of_the_latest_event(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews ", hold, "in March.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "How is Acme doing?"})
    rpc.event()
    hold.wait_reached()

    with client.websocket_connect("/ws") as other_socket:
        other = Rpc(other_socket)
        while_running = other.call("session.resume", {"session_id": session_id})
        hold.release()
        seen_by_other = other.events_until_complete()
        after_the_run = other.call("session.resume", {"session_id": session_id})

    assert while_running == {
        "running": True,
        "inflight": {
            "prompt": "How is Acme doing?",
            "text": "Acme renews ",
            "parts": [{"kind": "text", "text": "Acme renews "}],
            "waiting": None,
            "call_ids": [],
            "status_line": None,
            "on_cloud_computer": False,
            "comeback": None,
            "thoughts": [],
            "thought_seconds": None,
        },
        "epoch": while_running["epoch"],
        "latest_seq": 1,
        "status_line": None,
        "on_cloud_computer": False,
    }
    assert [(event["seq"], event["type"]) for event in seen_by_other] == [
        (2, "message.delta"),
        (3, "message.complete"),
    ]
    assert seen_by_other[-1]["payload"]["text"] == "Acme renews in March."
    assert after_the_run == {
        "running": False,
        "inflight": None,
        "epoch": while_running["epoch"],
        "latest_seq": 3,
        "status_line": None,
        "on_cloud_computer": False,
    }


def test_after_a_restart_a_resumed_session_continues_with_its_saved_prompt_byte_for_byte(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply(Reasoning("enc-1"), "Acme renews in March.")
    fake_openai.reply("It moved to April.")
    with _engine(fake_openai, clock) as rpc:
        session_id = _new_session(rpc, "How is Acme doing?")
    clock.now = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)

    with _engine(fake_openai, clock) as rpc:
        resumed = rpc.call("session.resume", {"session_id": session_id})
        events = rpc.submit(session_id, "Did the renewal move?")
        listed = rpc.call("session.list")["sessions"]

    before, after = fake_openai.requests
    assert (resumed["running"], resumed["latest_seq"]) == (False, 2)
    assert (
        prompt_sent(after).split("\n\n[CURRENT TASK]")[0]
        == prompt_sent(before).split("\n\n[CURRENT TASK]")[0]
    )
    assert "Conversation started: Friday, October 09, 2026" in prompt_sent(after)
    unknown_zone = "(UTC; the user's timezone is unknown)"
    assert [_summary(item) for item in conversation(after)] == [
        ("user", f"How is Acme doing?\n\n[Now: Friday, October 09, 2026, 15:00 {unknown_zone}]"),
        ("reasoning", "enc-1"),
        ("assistant", "Acme renews in March."),
        ("user", f"Did the renewal move?\n\n[Now: Monday, October 12, 2026, 09:00 {unknown_zone}]"),
    ]
    assert events[-1]["payload"]["text"] == "It moved to April."
    assert [entry["id"] for entry in listed] == [session_id]


@contextmanager
def _engine(fake_openai: FakeOpenAI, clock: MovableClock) -> Generator[Rpc]:
    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket)


def _summary(item: dict[str, Any]) -> tuple[str, str]:
    if item["type"] == "reasoning":
        return "reasoning", item["encrypted_content"]
    return item["role"], item["content"]


def test_a_session_that_was_never_stored_cannot_be_resumed(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("session.resume", {"session_id": "never-created"})

    assert refused.value.code == 4004


def test_a_job_session_cannot_be_resumed_into_chat(rpc: Rpc) -> None:
    with closing(connect()) as db:
        _store_session(db, "job-session", source="job", now=OCT_9_3PM)

    with pytest.raises(RpcError) as refused:
        rpc.call("session.resume", {"session_id": "job-session"})

    assert refused.value.code == 4004
