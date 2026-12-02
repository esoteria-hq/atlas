"""A send its connection turned back, because the connection needs reconnecting, waits again: never
failed, never sent on the old yes, its yes refused until the user reconnects, then sent once on a
fresh one (Grok Bot's draft that rolls back to editable on a sign-in,
`~/code/atlas-studies/grokbot/prompts/real-system-prompt/cards/CARD-STATES-AND-RELIABILITY.md:72`)."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.approvals.checked_sends import LANDS_WITHIN
from atlas.store import approvals
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import ESOTERIA, VIVEK, card_of, connect_esoteria, decide
from tests.api.slack_chat import connect_slack
from tests.api.spoken_decisions import challenge, voice
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.waits import until

type Json = dict[str, Any]

TO_DEALS = {"platform": "slack", "channel": "#deals", "body": "Acme signs Thursday."}


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


def drafted(fake_openai: FakeOpenAI, rpc: Rpc) -> Json:
    fake_openai.reply(ToolCall("DraftExternalMessage", TO_DEALS, call_id="call-1"))
    fake_openai.reply("Drafted.")
    session_id = rpc.call("session.create")["session_id"]
    return card_of(rpc.submit(session_id, "Tell #deals that Acme signs Thursday."))


def listed(rpc: Rpc, card_id: str) -> Json:
    cards = rpc.call("approval.list", {"include_recent": True})["cards"]
    return next(card for card in cards if card["id"] == card_id)


def posted(fake_slack: FakeSlack) -> list[str]:
    return [
        post.text for post in fake_slack.content(ESOTERIA).posts if post.channel_id == "C0DEALS"
    ]


def ended(rpc: Rpc, card: Json) -> Json:
    """The card once its send has ended, however it ended."""
    return until(lambda: (now := listed(rpc, card["id"]))["status"] != "sending" and now)


def turned_back(rpc: Rpc, card: Json) -> Json:
    decide(rpc, card, "approve")
    back = ended(rpc, card)
    assert back["status"] == "pending"
    return back


def slack(rpc: Rpc) -> Json:
    [connection] = rpc.call("connection.list")["connections"]
    return connection


def test_a_send_slack_signed_atlas_out_of_waits_again_marked_with_its_connection(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    card = drafted(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_slack.refuse(VIVEK.member_id, "token_revoked")

    back = turned_back(rpc, card)

    assert back["failed_before"]["connection_id"] == slack(rpc)["id"]
    assert back["failed_before"]["at"] > 0
    assert (back["problem"], back["stuck"]) == (None, False)
    assert slack(rpc)["state"] == "needs_reconnect"
    assert posted(fake_slack) == []
    # A send that waits again settles nothing, so the chat is not woken over it.
    assert len(fake_openai.requests) == asked


def test_the_chat_hears_a_connect_card_for_slack_under_the_message_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    card = drafted(fake_openai, rpc)
    fake_slack.refuse(VIVEK.member_id, "token_revoked")

    turned_back(rpc, card)

    heard = [
        event["payload"]["card"]
        for event in rpc.received()
        if event["type"] == "connect.card" and event["session_id"] == card["session_id"]
    ]
    assert [(each["tool_call_id"], each["connector"], each["state"]) for each in heard[-1:]] == [
        ("call-1", "slack", "waiting")
    ]
    [listed_card] = rpc.call("connect_card.list", {"session_id": card["session_id"]})["cards"]
    assert listed_card["id"] == heard[-1]["id"]


def test_a_yes_while_its_connection_is_lost_is_refused_and_sends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    card = drafted(fake_openai, rpc)
    fake_slack.refuse(VIVEK.member_id, "token_revoked")
    back = turned_back(rpc, card)
    tried = len(fake_slack.calls("chat.postMessage"))

    with pytest.raises(RpcError) as refused:
        decide(rpc, back, "approve")

    assert refused.value.message == "Reconnect Slack first."
    assert listed(rpc, card["id"])["status"] == "pending"
    assert len(fake_slack.calls("chat.postMessage")) == tried


def test_after_reconnecting_a_fresh_yes_sends_it_once(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    clock: MovableClock,
) -> None:
    card = drafted(fake_openai, rpc)
    fake_slack.refuse(VIVEK.member_id, "token_revoked")
    back = turned_back(rpc, card)
    lost = slack(rpc)["id"]

    asked = len(fake_openai.requests)

    clock.now = clock.now + LANDS_WITHIN
    connect_slack(rpc, browser, fake_slack, ESOTERIA, VIVEK)

    assert (slack(rpc)["id"], slack(rpc)["state"]) == (lost, "connected")
    assert posted(fake_slack) == []
    # Connecting answers the chat's Connect card and wakes nothing: the fresh yes sends it.
    until(
        lambda: (
            [
                each["state"]
                for each in rpc.call("connect_card.list", {"session_id": card["session_id"]})[
                    "cards"
                ]
            ]
            == ["connected"]
        )
    )
    assert len(fake_openai.requests) == asked
    decide(rpc, back, "approve")
    assert ended(rpc, card)["status"] == "sent"
    assert posted(fake_slack) == ["Acme signs Thursday."]
    assert listed(rpc, card["id"])["failed_before"] is None


def test_a_returned_cards_confirmed_spoken_yes_is_spent_and_a_fresh_one_is_asked_again(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    clock: MovableClock,
) -> None:
    card = drafted(fake_openai, rpc)
    fake_slack.refuse(VIVEK.member_id, "token_revoked")
    first = challenge(rpc, voice(card))
    rpc.call("approval.decide", voice(card, confirm_id=first["confirm_id"]))
    back = ended(rpc, card)
    assert back["status"] == "pending"
    with closing(connect()) as database:
        stored = approvals.find_card(database, card["id"])
        assert stored is not None
        assert (stored.decided_by, stored.decided_lit) == (None, None)

    with pytest.raises(RpcError) as refused:
        rpc.call("approval.decide", voice(back))
    assert (refused.value.message, refused.value.data) == ("Reconnect Slack first.", None)

    clock.now = clock.now + LANDS_WITHIN
    connect_slack(rpc, browser, fake_slack, ESOTERIA, VIVEK)
    again = listed(rpc, card["id"])
    assert again["spoken_confirm"] is not None
    with pytest.raises(RpcError):
        rpc.call("approval.decide", voice(again, confirm_id=first["confirm_id"]))
    second = challenge(rpc, voice(again))
    assert second["confirm_id"] not in (None, first["confirm_id"])
    rpc.call("approval.decide", voice(again, confirm_id=second["confirm_id"]))
    assert ended(rpc, card)["status"] == "sent"
    assert posted(fake_slack) == ["Acme signs Thursday."]
