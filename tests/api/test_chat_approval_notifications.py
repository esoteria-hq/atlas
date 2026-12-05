"""A chat's approval card notifies like any card waiting for the user's yes, so a chat in the
background is never silent; while that chat is in front of the user in a focused window (the
Device claims with it as `viewing_session_id`) it tells them nothing."""

import json

import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Json, Rpc
from tests.api.slack_cards import card_of, connect_esoteria
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack

TO_DEALS = {"channel": "#deals", "text": "Acme signs Thursday."}


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


def _waiting_for_a_yes(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, Json]:
    fake_openai.reply(ToolCall("slack_send", TO_DEALS, call_id="call-1"))
    fake_openai.reply("It's on a card for your yes.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Send this requested Slack message: " + json.dumps(TO_DEALS))
    return session, card_of(events)


def test_a_chats_card_waiting_for_a_yes_notifies_with_its_heading(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, card = _waiting_for_a_yes(fake_openai, rpc)
    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert (notice["kind"], notice["session_id"], notice["card_id"]) == (
        "approval",
        session,
        card["id"],
    )
    assert notice["heading"] == (card["heading"] or card["summary"])


def test_a_chats_card_in_front_of_the_rep_tells_them_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, _card = _waiting_for_a_yes(fake_openai, rpc)
    viewed = rpc.call("notification.claim", {"device_id": "mac", "viewing_session_id": session})
    assert viewed["notifications"] == []
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []
