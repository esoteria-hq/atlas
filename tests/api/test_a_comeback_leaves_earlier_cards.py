"""A Comeback in a chat whose earlier turn left a draft waiting leaves that card as it was: still
waiting, the chat still marked as needing the user, decided in that chat, and Send still wakes
Atlas there (docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md, "It
waits for a quiet chat": an undecided card doesn't hold a Comeback)."""

import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store.db import connect
from tests.api.comeback_chats import at, ended, is_comeback, says, turn_of, wait_until
from tests.api.google_accounts import connect_google
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

ACCOUNT = "sam@acmecloud.com"
TO_HARBOUR = {
    "to": ["front-desk@harbour.pt"],
    "subject": "Two rooms in May",
    "body": "Hello,\n\nDo you have two rooms for 12 to 15 May?",
}


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _item_of(session: str) -> str:
    """The Open item the chat's turn opened."""
    with closing(connect()) as database:
        [(item,)] = database.execute(
            "SELECT i.id FROM open_items i JOIN tasks t ON t.id=i.check_continues_task_id "
            "WHERE t.session_id=?",
            (session,),
        ).fetchall()
    return str(item)


def _pending(rpc: Rpc, card_id: str) -> dict[str, Any]:
    """The card as Approvals lists it, but its valuation, which goes on by itself."""
    [card] = [c for c in rpc.call("approval.list", {})["cards"] if c["id"] == card_id]
    assert card["status"] == "pending"
    return {key: value for key, value in card.items() if key != "financial"}


def test_a_comeback_leaves_an_earlier_turns_waiting_draft_as_it_was(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Sam Patel")
    session = rpc.call("session.create")["session_id"]
    tracked = {
        "action": "add",
        "goal_key": "lisbon-hotel",
        "text": "The user is choosing a hotel in Lisbon for May.",
        "done_when": "A hotel is booked.",
        "waiting_on": "user",
        "check_at": at(9).timestamp(),
        "check_reason": "the Harbour's rate was due to change",
        "evidence": "The user asked for rooms.",
    }
    fake_openai.reply(
        ToolCall("UpdateOpenItems", file_call(tracked)),
        ToolCall("SendToUser", {"content": "Here's the email to the Harbour."}),
        ToolCall("email_send", TO_HARBOUR, call_id="call-harbour"),
    )
    fake_openai.reply("")
    events = rpc.submit(session, "Ask the Harbour hotel for two rooms in May.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    item = _item_of(session)
    before = _pending(rpc, card["id"])
    assert rpc.call("session.marks")["marks"].get(session) == "needs_you"
    fake_openai.reply(says("The Harbour's rate dropped to €180."), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    turn = turn_of(item)
    assert turn is not None and turn.session_id == session
    assert _pending(rpc, card["id"]) == before
    assert rpc.call("session.marks")["marks"].get(session) == "needs_you"
    fake_openai.reply(says("Sent. I'll watch for the Harbour's answer."))

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})

    wait_until(lambda: len(fake_google.sent(ACCOUNT)) == 1)
    wait_until(
        lambda: any(
            "pressed Send" in json.dumps(conversation(body)) for body in fake_openai.requests
        )
    )
    woken = next(b for b in fake_openai.requests if "pressed Send" in json.dumps(conversation(b)))
    assert "Ask the Harbour hotel for two rooms in May." in json.dumps(conversation(woken))
    wait_until(
        lambda: (
            rpc.call("session.history", {"session_id": session})["messages"][-1]["text"]
            == "Sent. I'll watch for the Harbour's answer."
        )
    )
