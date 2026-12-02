"""Requested texts execute through the selected Mac; unknown sends are never replayed. A text
drafted (DraftExternalMessage) waits on its card for the user's Send. A direct send to a person
the user allowed goes once Auto Review lets it. An Auto Review block keeps its draft card."""

from typing import Any

from fastapi.testclient import TestClient

from tests.api.campaign_reviews import after_the_wake
from tests.api.fake_mac import FakeMac, mac_on_the_line, start_run
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import allowed, blocked, review, reviewed

type Json = dict[str, Any]
PRIYA = "+15551234567"
DRAFTED = {"platform": "imessage", "person": PRIYA, "body": "Thursday 3pm works"}
WITH_PRIYA = {"chat_id": "42", "name": PRIYA, "group": False, "people": [PRIYA]}
ASKED = {
    "chat_id": "42",
    "chat": PRIYA,
    "group": False,
    "sender": PRIYA,
    "from_me": False,
    "sent": "2026-10-09T09:00:00.000Z",
    "service": "iMessage",
    "text": "Can we meet Thursday?",
}


def prepare_read(fake_openai: FakeOpenAI, rpc: Rpc, mac: FakeMac) -> str:
    session = start_run(fake_openai, rpc, "DraftExternalMessage", DRAFTED)
    ask = mac.next_ask()
    assert ask["method"] == "imessage.read"
    mac.answer(ask, {"conversation": WITH_PRIYA, "messages": [ASKED], "more": True})
    return session


def test_requested_text_sends_the_exact_words_after_send_click(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        prepare_read(fake_openai, rpc, mac)
        card = card_of(rpc.events_until_complete())
        assert card["text_message"]["text"] == "Thursday 3pm works"
        decide(rpc, card, "approve")
        ask = mac.next_ask()
        assert (ask["method"], ask["params"]) == (
            "imessage.send",
            {"chat_id": "42", "to": PRIYA, "text": "Thursday 3pm works"},
        )
        mac.answer(ask, {"sent_to": PRIYA})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert rpc.call("approval.list")["cards"] == []


def test_a_text_after_the_users_own_answer_shows_no_message_it_replies_to(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    answered = {**ASKED, "sender": "me", "from_me": True, "text": "Let me check."}
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "DraftExternalMessage", DRAFTED)
        ask = mac.next_ask()
        assert ask["method"] == "imessage.read"
        # The user already answered Priya from their phone: their text is the newest.
        mac.answer(ask, {"conversation": WITH_PRIYA, "messages": [answered, ASKED], "more": True})
        card = card_of(rpc.events_until_complete())
    assert card["text_message"]["replying_to"] is None


def test_a_requested_text_starts_a_new_conversation(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        start_run(
            fake_openai,
            rpc,
            "DraftExternalMessage",
            {"platform": "imessage", "person": "+447700900123", "body": "Hi"},
        )
        mac.refuse(mac.next_ask(), "not_found", "No conversation yet.")
        card = card_of(rpc.events_until_complete())
        decide(rpc, card, "approve")
        ask = mac.next_ask()
        assert ask["method"] == "imessage.send"
        assert ask["params"] == {"chat_id": None, "to": "+447700900123", "text": "Hi"}
        mac.answer(ask, {"sent_to": "+447700900123"})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"


def test_disconnect_after_a_send_request_pauses_without_blindly_retrying(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        session = prepare_read(fake_openai, rpc, mac)
        card = card_of(rpc.events_until_complete())
        decide(rpc, card, "approve")
        assert mac.next_ask()["method"] == "imessage.send"
    assert updates_until_settled(rpc)[-1]["status"] == "unknown"
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["wait_reason"] == "reconciliation"
    assert not rpc.call("task.continue", {"task_id": task["id"]})["accepted"]


def test_the_rep_can_stop_a_send_wait_on_the_device(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        session = prepare_read(fake_openai, rpc, mac)
        card = card_of(rpc.events_until_complete())
        decide(rpc, card, "approve")
        assert mac.next_ask()["method"] == "imessage.send"
        [task] = rpc.call("task.list", {"session_id": session})["tasks"]
        assert rpc.call("task.stop", {"task_id": task["id"]})["accepted"]
    assert rpc.call("task.list", {"session_id": session})["tasks"][0]["status"] == "stopped"


def allow_priya(fake_openai: FakeOpenAI, rpc: Rpc, mac: FakeMac) -> None:
    prepare_read(fake_openai, rpc, mac)
    card = card_of(rpc.events_until_complete())
    decide(rpc, card, "always_allow")
    mac.answer(mac.next_ask(), {"sent_to": PRIYA})
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    after_the_wake(rpc, card["session_id"])


def test_a_text_sent_directly_goes_once_auto_review_lets_it_with_no_card(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        allow_priya(fake_openai, rpc, mac)
        review(fake_openai, allowed("The user asked to text Priya this, without a draft."))
        start_run(fake_openai, rpc, "SendIMessage", {"person": PRIYA, "body": "Thursday works"})
        ask = mac.next_ask()
        mac.answer(ask, {"conversation": WITH_PRIYA, "messages": [ASKED], "more": True})
        ask = mac.next_ask()
        assert (ask["method"], ask["params"]) == (
            "imessage.send",
            {"chat_id": "42", "to": PRIYA, "text": "Thursday works"},
        )
        mac.answer(ask, {"sent_to": PRIYA})
        events = rpc.events_until_complete()
    assert [e for e in events if e["type"] == "approval.request"] == []
    assert len(reviewed(fake_openai)) == 1


def test_a_direct_text_auto_review_blocks_waits_on_its_draft_card_with_the_reason(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    reason = "Nobody asked for this text to go without a draft."
    with mac_on_the_line(client, "imessage") as mac:
        allow_priya(fake_openai, rpc, mac)
        review(fake_openai, blocked(reason, None))
        start_run(fake_openai, rpc, "SendIMessage", {"person": PRIYA, "body": "Thursday works"})
        ask = mac.next_ask()
        mac.answer(ask, {"conversation": WITH_PRIYA, "messages": [ASKED], "more": True})
        card = card_of(rpc.events_until_complete())
    assert (card["kind"], card["status"]) == ("imessage.send", "pending")
    assert card["auto_review_reason"] == reason
