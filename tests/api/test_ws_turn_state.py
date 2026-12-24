"""A chat's turn state (`turn.state`)."""

import time
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import approvals, db
from tests.api.rpc import Json, Rpc
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.clock import MovableClock
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.reviewer import blocked, review
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT
from tests.waits import HANG_GUARD

TO_CONTRACT = {"record": PILOT, "changes": {"stage": "Contract sent"}}
REASON = "This moves the Acme pilot to Contract sent. Nobody asked for that change."


@pytest.fixture
def chat(client: TestClient) -> Iterator[Rpc]:
    with client.websocket_connect("/ws") as socket:
        yield Rpc(socket, turn_states=True)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0, "look_every": 0.01}


def _said(events: list[Json], session: str) -> list[Json]:
    return [
        event["payload"]
        for event in events
        if event["type"] == "turn.state" and event["payload"]["session_id"] == session
    ]


def _turns(said: list[Json]) -> list[Json]:
    return [state["turn"] for state in said]


def _until(rpc: Rpc, session: str, turn: Json, seen: list[Json] | None = None) -> list[Json]:
    said = list(seen or [])
    deadline = time.monotonic() + HANG_GUARD
    while not said or said[-1]["turn"] != turn:
        assert time.monotonic() < deadline, f"never heard {turn}; heard {_turns(said)}"
        said.extend(_said(rpc.received(), session))
        time.sleep(0.02)
    return said


def _send(words: str) -> ToolCall:
    return ToolCall("SendToUser", {"content": words, "end_turn": True})


IDLE_ANSWERED = {"state": "idle", "ended": "answered"}


def test_a_turn_works_while_its_run_goes_and_ends_answered(
    fake_openai: FakeOpenAI, chat: Rpc, clock: MovableClock
) -> None:
    fake_openai.reply(_send("Acme renews on 1 March."))
    session = chat.call("session.create")["session_id"]

    said = _until(chat, session, IDLE_ANSWERED, _said(chat.submit(session, "When?"), session))

    assert _turns(said) == [{"state": "working"}, IDLE_ANSWERED]
    [turn_id] = {state["turn_id"] for state in said}
    assert turn_id is not None
    assert {(state["built_at"], state["fresh_for"]) for state in said} == {
        (clock.now.timestamp(), 90.0)
    }


def test_a_turn_waiting_on_an_approval_card_says_so_and_works_again_once_allowed(
    fake_openai: FakeOpenAI, chat: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    crm_cards.seed_pages(fake_hubspot)
    review(
        fake_openai,
        blocked(REASON, "Update deal stages in HubSpot when the user asks"),
        blocked(REASON, "Update deal stages in HubSpot when the user asks"),
    )
    fake_openai.reply(ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "EditCrmRecord",
            {**TO_CONTRACT, "request_approval": True, "block_reason": REASON},
            call_id="call-2",
        )
    )
    fake_openai.reply("It waits for your Allow.")
    session = chat.call("session.create")["session_id"]
    events = chat.submit(session, "Move the Acme pilot to Contract sent")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]

    waiting = {"state": "waiting", "on": "card"}
    said = _until(chat, session, waiting, _said(events, session))
    assert {"state": "working"} in _turns(said)
    assert IDLE_ANSWERED not in _turns(said)

    fake_openai.reply(_send("Moved the Acme pilot to Contract sent."))
    chat.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    said = _until(chat, session, IDLE_ANSWERED)

    assert {"state": "working"} in _turns(said)
    assert waiting not in _turns(said)


def test_a_turn_woken_by_one_of_two_cards_still_waits_on_the_other(
    fake_openai: FakeOpenAI, chat: Rpc, fake_hubspot: FakeHubSpot, clock: MovableClock
) -> None:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    hubspot = crm_cards.seed_pages(fake_hubspot)
    chat.call(
        "permission_levels.set",
        {"connection_id": hubspot, "action": "EditCrmRecord", "level": "needs_approval"},
    )
    fake_openai.reply(ToolCall("EditCrmRecord", TO_CONTRACT, call_id="call-1"))
    fake_openai.reply("It waits for your Allow.")
    session = chat.call("session.create")["session_id"]
    events = chat.submit(session, "Move the Acme pilot to Contract sent")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    waiting = {"state": "waiting", "on": "card"}
    raised_in = _until(chat, session, waiting, _said(events, session))[-1]["turn_id"]
    with closing(db.connect()) as database:
        first = approvals.find_card(database, card["id"])
        assert first is not None
        approvals.create_card(
            database,
            session_id=session,
            tool_call_id="call-2",
            connection_id=first.connection_id,
            account=first.account,
            kind="crm.change",
            payload=first.payload,
            summary=first.summary,
            now=clock.now.timestamp(),
        )
    clock.now = clock.now + timedelta(seconds=5)
    fake_openai.reply(_send("Moved the Acme pilot to Contract sent."))

    chat.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})

    woken, settled = _left(chat, session, {"state": "working"})
    assert settled["turn"] == waiting
    assert settled["turn_id"] == woken["turn_id"] != raised_in


def _left(rpc: Rpc, session: str, turn: Json) -> tuple[Json, Json]:
    said: list[Json] = []
    deadline = time.monotonic() + HANG_GUARD
    while True:
        turns = _turns(said)
        if turn in turns:
            start = turns.index(turn)
            other = [state for state in said[start:] if state["turn"] != turn]
            if other:
                return said[start], other[0]
        assert time.monotonic() < deadline, f"never heard {turn} then another; heard {turns}"
        said.extend(_said(rpc.received(), session))
        time.sleep(0.02)


def test_a_stop_ends_the_turn_stopped(fake_openai: FakeOpenAI, chat: Rpc) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews ", hold, "in March.")
    session = chat.call("session.create")["session_id"]
    chat.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()
    _until(chat, session, {"state": "working"})

    chat.call("session.interrupt", {"session_id": session})

    said = _until(chat, session, {"state": "idle", "ended": "stopped"})
    assert {state["state"] for state in _turns(said)} <= {"stopping", "idle"}


def test_a_stop_with_nothing_going_tells_the_window_the_turn_is_over(
    fake_openai: FakeOpenAI, chat: Rpc
) -> None:
    fake_openai.reply(_send("Acme renews on 1 March."))
    session = chat.call("session.create")["session_id"]
    _until(chat, session, IDLE_ANSWERED, _said(chat.submit(session, "When?"), session))

    answer = chat.call("session.interrupt", {"session_id": session})

    assert answer == {"status": "not_running"}
    assert _turns(_until(chat, session, IDLE_ANSWERED)) == [IDLE_ANSWERED]


def test_a_window_that_reconnects_hears_the_turn_afresh_after_its_missed_events(
    fake_openai: FakeOpenAI, chat: Rpc, client: TestClient
) -> None:
    hold = Hold()
    fake_openai.reply("Acme renews ", hold, "in March.")
    created = chat.call("session.create")
    session = created["session_id"]
    chat.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    hold.wait_reached()
    _until(chat, session, {"state": "working"})

    with client.websocket_connect("/ws") as socket:
        again = Rpc(socket, turn_states=True)
        caught_up = again.call(
            "session.events.since",
            {"session_id": session, "epoch": created["epoch"], "last_seen": 0},
        )
        assert caught_up["truncated"] is False
        assert _turns(_until(again, session, {"state": "working"})) == [{"state": "working"}]

        hold.release()
        _until(again, session, {"state": "idle", "ended": "answered"})


def test_a_window_that_opens_a_chat_hears_its_turn(fake_openai: FakeOpenAI, chat: Rpc) -> None:
    fake_openai.reply(_send("Acme renews on 1 March."))
    session = chat.call("session.create")["session_id"]
    _until(chat, session, IDLE_ANSWERED, _said(chat.submit(session, "When?"), session))

    chat.call("session.resume", {"session_id": session})

    assert _turns(_until(chat, session, IDLE_ANSWERED)) == [IDLE_ANSWERED]


def test_stopping_a_turn_waiting_on_a_non_kept_card_dismisses_it_and_ends_stopped(
    fake_openai: FakeOpenAI, chat: Rpc
) -> None:
    routine = {
        "action": "create",
        "name": "Acme pricing watch",
        "prompt": "Check Acme's pricing page for changes",
        "schedule": "0 9 * * 1",
    }
    reason = "This sets up recurring work the user never asked for."
    review(
        fake_openai,
        blocked(reason, "Let Atlas set up its own work"),
        blocked(reason, "Let Atlas set up its own work"),
    )
    fake_openai.reply(ToolCall("UpdateRoutine", routine, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {**routine, "request_approval": True, "block_reason": reason},
            call_id="call-2",
        )
    )
    fake_openai.reply(_send("It waits for your Allow."))
    session = chat.call("session.create")["session_id"]
    events = chat.submit(session, "Keep an eye on Acme's pricing")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    _until(chat, session, {"state": "waiting", "on": "card"}, _said(events, session))

    answer = chat.call("session.interrupt", {"session_id": session})

    assert answer == {"status": "interrupted"}
    _until(chat, session, {"state": "idle", "ended": "stopped"})
    [listed] = [
        each
        for each in chat.call("approval.list", {"include_recent": True})["cards"]
        if each["id"] == card["id"]
    ]
    assert listed["status"] == "dismissed"
