"""A check coming due again is a timer firing, not a change to what a Comeback's card was prepared
from: the draft one Comeback made stays decidable when its item's next check brings a second
Comeback, and Send on it still sends and wakes Atlas in that chat
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import open_items
from atlas.store.db import connect
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    check_rows,
    ended,
    is_comeback,
    says,
    wait_until,
)
from tests.api.google_accounts import connect_google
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


def _card(rpc: Rpc, card_id: str) -> dict[str, Any]:
    [card] = [c for c in rpc.call("approval.list", {})["cards"] if c["id"] == card_id]
    return card


def _stale(card_id: str) -> list[tuple[str, str]]:
    with closing(connect()) as database:
        return database.execute(
            "SELECT source,resource FROM review_source_guards WHERE card_id=? AND invalidated=1",
            (card_id,),
        ).fetchall()


def _check_again(item: str, hour: int) -> None:
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {"check_at": at(hour).timestamp(), "check_reason": "the user hasn't pressed Send"},
            evidence="Looked again.",
            task_id="",
            now=at(hour - 1).timestamp(),
        )


def test_a_comebacks_draft_stays_decidable_when_its_items_next_check_comes_again(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("UTC")
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Sam Patel")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "I drafted the email to the Harbour."}),
        ToolCall("email_send", TO_HARBOUR, call_id="call-harbour"),
        when=is_comeback,
    )
    fake_openai.reply("", when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    [card] = [c for c in rpc.call("approval.list", {})["cards"] if c["session_id"] == session]
    shown = rpc.call("session.history", {"session_id": session})["messages"]
    assert shown[-1]["comeback"] and shown[-1]["text"] == "I drafted the email to the Harbour."

    _check_again(item, 11)
    fake_openai.reply(says("The draft to the Harbour still waits for your Send."), when=is_comeback)
    clock.now = at(11, 5)
    wait_until(lambda: len(check_rows(item)) == 2 and ended(item))

    assert _card(rpc, card["id"])["status"] == "pending"
    assert _stale(card["id"]) == []
    fake_openai.reply(says("Sent. I'll watch for the Harbour's answer."))
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})

    wait_until(lambda: len(fake_google.sent(ACCOUNT)) == 1)
    wait_until(
        lambda: any("pressed Send" in json.dumps(conversation(b)) for b in fake_openai.requests)
    )
    wait_until(
        lambda: (
            rpc.call("session.history", {"session_id": session})["messages"][-1]["text"]
            == "Sent. I'll watch for the Harbour's answer."
        )
    )
