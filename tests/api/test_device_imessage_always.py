"""Which texts (`imessage.send`) skip their card, Grok Bot's way: every text asks by default;
Always allow {person} on a text card adds that person to the allowed recipients once the text went,
and Text anyone without asking skips the card for every text. A text that skips its card still goes
through Auto Review, whose block brings the card back; a group text, or one carrying a file, always
keeps its card. Atlas choosing to send now never skips one."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.store import approvals, sessions, text_allowances
from atlas.store.db import connect
from tests.api.campaign_reviews import after_the_wake
from tests.api.fake_mac import FakeMac, mac_on_the_line, start_run, tool_output
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.test_device_imessage_files import ONE_PAGER as PDF
from tests.api.test_device_imessage_files import proposed
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import blocked, review, reviewed

type Json = dict[str, Any]
PRIYA = "+15551234567"
WITH_PRIYA = {
    "chat_id": "42",
    "name": "Priya Rao",
    "group": False,
    "people": [PRIYA],
    "service": "iMessage",
}
TEAM = {"chat_id": "77", "name": "Deal team", "group": True, "people": [PRIYA, "+15550000002"]}


def _texted(fake_openai: FakeOpenAI, rpc: Rpc, mac: FakeMac, arguments: Json, chat: Json) -> None:
    start_run(fake_openai, rpc, "imessage_send", arguments)
    ask = mac.next_ask()
    assert ask["method"] == "imessage.read"
    mac.answer(ask, {"conversation": chat, "messages": [], "more": False})


def _allowed(rpc: Rpc) -> list[tuple[str, str]]:
    listed = rpc.call("text_sends.read")["allowed_recipients"]
    return [(each["handle"], each["name"]) for each in listed]


def _sent_now(mac: FakeMac, words: str) -> None:
    ask = mac.next_ask()
    assert (ask["method"], ask["params"]["text"]) == ("imessage.send", words)
    mac.answer(ask, {"sent_to": PRIYA})


def test_always_allow_on_a_text_adds_that_person_once_it_went(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, {"person": PRIYA, "text": "Thursday works"}, WITH_PRIYA)
        card = card_of(rpc.events_until_complete())
        assert (card["always_allow"], card["yes_word"]) == (True, "Send")

        decide(rpc, card, "always_allow")
        assert _allowed(rpc) == []
        _sent_now(mac, "Thursday works")
        settled = updates_until_settled(rpc)[-1]

    assert (settled["status"], settled["allowed_recipient_outcome"]) == ("sent", "added")
    assert _allowed(rpc) == [(PRIYA, "Priya Rao")]
    assert rpc.call("auto_review.read")["allow_automatically"] == []


def _allow_priya(client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    """Priya is an allowed recipient: the user pressed Always allow on a text to her."""
    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, {"person": PRIYA, "text": "Thursday works"}, WITH_PRIYA)
        card = card_of(rpc.events_until_complete())
        decide(rpc, card, "always_allow")
        _sent_now(mac, "Thursday works")
        updates_until_settled(rpc)
    # The Send woke Atlas in that chat; its turn ends before the next request.
    after_the_wake(rpc, card["session_id"])
    fake_openai.requests.clear()


def test_a_text_to_an_allowed_recipient_goes_after_review_with_no_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _allow_priya(client, rpc, fake_openai)
    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, {"person": PRIYA, "text": "On my way"}, WITH_PRIYA)
        _sent_now(mac, "On my way")
        events = rpc.events_until_complete()

    assert [e for e in events if e["type"] == "approval.request"] == []
    assert tool_output(fake_openai)["status"] == "sent"
    assert len(reviewed(fake_openai)) == 1


def test_atlas_choosing_to_send_now_never_skips_a_texts_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        arguments = {"person": PRIYA, "text": "On my way", "send_now": True}
        _texted(fake_openai, rpc, mac, arguments, WITH_PRIYA)
        card = card_of(rpc.events_until_complete())

    assert (card["kind"], card["status"]) == ("imessage.send", "pending")
    assert reviewed(fake_openai) == []


def test_a_text_to_an_allowed_recipient_that_auto_review_blocks_waits_on_its_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _allow_priya(client, rpc, fake_openai)
    reason = "Nobody asked for this text."
    review(fake_openai, blocked(reason, None))
    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, {"person": PRIYA, "text": "On my way"}, WITH_PRIYA)
        card = card_of(rpc.events_until_complete())

    assert (card["kind"], card["status"]) == ("imessage.send", "pending")
    assert card["auto_review_reason"] == reason


def test_removing_an_allowed_recipient_brings_their_texts_card_back(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _allow_priya(client, rpc, fake_openai)
    left = rpc.call("text_sends.remove_recipient", {"handle": PRIYA})
    assert left == {"without_asking": False, "allowed_recipients": []}
    with pytest.raises(RpcError):
        rpc.call("text_sends.remove_recipient", {"handle": PRIYA})

    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, {"person": PRIYA, "text": "On my way"}, WITH_PRIYA)
        card = card_of(rpc.events_until_complete())
    assert card["status"] == "pending"


def test_send_texts_without_asking_skips_the_card_for_every_text_after_review(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    assert rpc.call("text_sends.read")["without_asking"] is False
    assert rpc.call("text_sends.without_asking", {"on": True})["without_asking"] is True

    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, {"person": PRIYA, "text": "On my way"}, WITH_PRIYA)
        _sent_now(mac, "On my way")
        events = rpc.events_until_complete()

    assert [e for e in events if e["type"] == "approval.request"] == []
    assert len(reviewed(fake_openai)) == 1
    assert _allowed(rpc) == []


def test_a_group_text_keeps_its_card_and_offers_no_always_allow_even_with_texts_unasked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    rpc.call("text_sends.without_asking", {"on": True})
    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, {"chat_id": "77", "text": "Thursday works"}, TEAM)
        card = card_of(rpc.events_until_complete())

        assert (card["status"], card["always_allow"]) == ("pending", False)
        with pytest.raises(RpcError):
            decide(rpc, card, "always_allow")
    assert reviewed(fake_openai) == []
    assert _allowed(rpc) == []


def test_a_text_with_a_file_to_an_allowed_recipient_keeps_its_card_and_offers_no_always_allow(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _allow_priya(client, rpc, fake_openai)
    with mac_on_the_line(client, "imessage") as mac:
        card = card_of(proposed(fake_openai, rpc, mac, [("One-pager.pdf", PDF, "application/pdf")]))

        assert (card["status"], card["always_allow"]) == ("pending", False)
        with pytest.raises(RpcError):
            decide(rpc, card, "always_allow")
    assert reviewed(fake_openai) == []


def test_always_allow_refuses_a_private_link_added_in_the_same_decision(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, {"person": PRIYA, "text": "Thursday works"}, WITH_PRIYA)
        card = card_of(rpc.events_until_complete())

        with pytest.raises(RpcError, match="always asks first"):
            decide(
                rpc, card, "always_allow", {"text": "https://docs.google.com/document/d/private"}
            )

        decide(rpc, card, "approve")
        _sent_now(mac, "Thursday works")
        settled = updates_until_settled(rpc)[-1]

    assert settled["status"] == "sent"
    assert _allowed(rpc) == []


def test_restart_recovers_the_recipient_when_the_send_had_already_finished(
    fake_openai: FakeOpenAI,
) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "prior-chat", source="chat", model="test", now=1.0)
        card = approvals.create_card(
            database,
            session_id="prior-chat",
            tool_call_id="send",
            connection_id=None,
            account="Mac",
            kind="imessage.send",
            payload={"to": PRIYA, "conversation": "Priya Rao", "text": "Thursday works"},
            summary="Text to Priya Rao",
            now=1.0,
        )
        approvals.start_sending(database, card.id, card.payload, now=2.0, by="pressed")
        text_allowances.choose(database, card.id, PRIYA, "Priya Rao", now=2.0)
        approvals.finish(database, card.id, "sent")

    with (
        rep_client(create_app(openai=fake_openai.client(), run_briefs=False)) as client,
        client.websocket_connect("/ws") as socket,
    ):
        assert _allowed(Rpc(socket)) == [(PRIYA, "Priya Rao")]
