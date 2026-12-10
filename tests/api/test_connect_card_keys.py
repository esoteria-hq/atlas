"""A Connect card for an app that connects with a key asks for the key in the chat:
Save (`connect_card.save_key`) connects it exactly as the Connectors page
does (`connection.add_key`), a key the app refuses says so and the card waits on, and once it is
connected Atlas carries on as it does after any Connect card, never seeing the key."""

import json
import logging
from pathlib import Path

import pytest

from atlas import paths
from tests.api.finance_chat import switch_finance
from tests.api.rpc import Json, Rpc, RpcError
from tests.credential_files import files_holding
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_stripe import FakeStripe, StripeAccount

KEY = "inst-key-acme-0123456789"
STRIPE_KEY = "rk_test_atlas_acme_0123456789"
STRIPE_ACCOUNT = StripeAccount("acct_acme", "billing@acme.com", "Acme Inc")
INSTANTLY_HINT = (
    "In Instantly, open Settings, then Integrations, then API Keys. Press Create API Key, give it"
    " all scopes, and paste it here."
)


@pytest.fixture
def acme(fake_instantly: FakeInstantly) -> FakeInstantly:
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=KEY)
    return fake_instantly


def _asked(rpc: Rpc, fake_openai: FakeOpenAI, connector: str = "instantly") -> tuple[str, Json]:
    fake_openai.reply(
        ToolCall("ask_to_connect", {"connector": connector, "why": "to read replies"}, "ask")
    )
    fake_openai.reply("Paste your key and I'll carry on.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "How are my campaigns doing?")
    [card] = [event["payload"]["card"] for event in events if event["type"] == "connect.card"]
    return session, card


def _said(rpc: Rpc, session: str) -> list[str]:
    history = rpc.call("session.history", {"session_id": session})["messages"]
    return [message["text"] for message in history if message["role"] == "rep"]


def test_a_key_apps_connect_card_says_where_to_find_its_key(
    rpc: Rpc, fake_openai: FakeOpenAI, acme: FakeInstantly
) -> None:
    _, card = _asked(rpc, fake_openai)

    assert (card["name"], card["state"]) == ("Instantly", "waiting")
    assert card["key_help"] == {
        "words": INSTANTLY_HINT,
        "link": "https://app.instantly.ai/app/settings/integrations",
    }


def test_a_key_the_app_refuses_says_so_and_the_card_waits_on(
    rpc: Rpc, fake_openai: FakeOpenAI, acme: FakeInstantly
) -> None:
    session, card = _asked(rpc, fake_openai)

    saved = rpc.call("connect_card.save_key", {"card_id": card["id"], "key": "inst-key-wrong-0000"})

    refused = rpc.call(
        "connection.add_key",
        {"connector": "instantly", "key": "inst-key-wrong-0000", "settings": {}},
    )["refused"]
    assert refused
    assert saved["refused"] == refused
    assert saved["card"]["state"] == "waiting"
    assert rpc.call("connection.list")["connections"] == []
    assert _said(rpc, session) == ["How are my campaigns doing?"]


def test_save_connects_the_app_as_connectors_does_and_atlas_carries_on_never_seeing_the_key(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    acme: FakeInstantly,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    session, card = _asked(rpc, fake_openai)
    fake_openai.reply("Your Acme campaigns have 3 replies.")

    saved = rpc.call("connect_card.save_key", {"card_id": card["id"], "key": f"  {KEY} "})

    assert saved["refused"] is None
    assert saved["card"]["state"] == "connected"
    assert saved["card"]["connected_account"] == "Acme Outbound"
    [connected] = rpc.call("connection.list")["connections"]
    assert (connected["provider"], connected["state"]) == ("instantly", "connected")
    events = rpc.events_until_complete(session_id=session)
    assert _said(rpc, session)[-1] == "I connected Instantly: carry on."
    assert KEY not in json.dumps(fake_openai.requests)
    assert KEY not in json.dumps([events, rpc.received(), saved])
    assert KEY not in json.dumps(rpc.call("session.history", {"session_id": session}))
    assert KEY not in caplog.text
    assert [each.parent for each in files_holding(isolated_home, KEY)] == [paths.credentials_dir()]


def test_save_is_only_for_a_waiting_card_that_asks_for_a_key(
    rpc: Rpc, fake_openai: FakeOpenAI, acme: FakeInstantly
) -> None:
    _, hubspot = _asked(rpc, fake_openai, "hubspot")
    assert hubspot["key_help"] is None
    with pytest.raises(RpcError, match="HubSpot connects on the Connectors page."):
        rpc.call("connect_card.save_key", {"card_id": hubspot["id"], "key": KEY})

    _, instantly = _asked(rpc, fake_openai)
    rpc.call("connect_card.not_now", {"card_id": instantly["id"]})
    rpc.events_until_complete()
    with pytest.raises(RpcError, match="no longer waits"):
        rpc.call("connect_card.save_key", {"card_id": instantly["id"], "key": KEY})


@pytest.mark.parametrize("fake_stripe", [False], indirect=True)
def test_a_sign_in_or_key_app_without_oauth_client_asks_for_and_saves_its_key_in_chat(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_stripe: FakeStripe
) -> None:
    switch_finance(stripe=True)
    fake_stripe.add_account(STRIPE_ACCOUNT)
    fake_stripe.add_key(STRIPE_KEY, STRIPE_ACCOUNT.id)
    session, card = _asked(rpc, fake_openai, "stripe")

    assert card["key_help"] is not None
    assert card["key_help"]["link"] == "https://dashboard.stripe.com/apikeys"
    assert (
        rpc.call("connect_card.list", {"session_id": session})["cards"][0]["key_help"]
        == (card["key_help"])
    )

    fake_openai.reply("Your Stripe balance is $0.")
    saved = rpc.call("connect_card.save_key", {"card_id": card["id"], "key": STRIPE_KEY})

    assert saved["refused"] is None
    assert saved["card"]["state"] == "connected"
    assert saved["card"]["key_help"] == card["key_help"]
    rpc.events_until_complete(session_id=session)
    assert _said(rpc, session)[-1] == "I connected Stripe: carry on."


def test_a_sign_in_or_key_app_with_oauth_client_offers_sign_in_but_still_saves_a_fallback_key(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_stripe: FakeStripe
) -> None:
    switch_finance(stripe=True)
    fake_stripe.add_account(STRIPE_ACCOUNT)
    fake_stripe.add_key(STRIPE_KEY, STRIPE_ACCOUNT.id)
    session, card = _asked(rpc, fake_openai, "stripe")

    assert card["key_help"] is None

    fake_openai.reply("Your Stripe balance is $0.")
    saved = rpc.call("connect_card.save_key", {"card_id": card["id"], "key": STRIPE_KEY})

    assert saved["refused"] is None
    assert saved["card"]["state"] == "connected"
    rpc.events_until_complete(session_id=session)
    assert _said(rpc, session)[-1] == "I connected Stripe: carry on."
