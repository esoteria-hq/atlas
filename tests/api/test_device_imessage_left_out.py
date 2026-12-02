"""Someone Left out on their Rolodex page is never texted, however their number is written: a text
Atlas proposes to them is refused before any card, a text Always allow or Text anyone without
asking would let go is refused the same, and Send on a text card made before they were Left out
is refused with nothing reaching the Mac. The page keeps why about "the user"; the model reads it
so, and the user reads it said to them."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.fake_mac import FakeMac, mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI
from tests.left_out_pages import left_out, person

type Json = dict[str, Any]

NORA = "+14155550199"
WITH_NORA: Json = {
    "chat_id": "42",
    "name": "Nora Lim",
    "group": False,
    "people": [NORA],
    "service": "iMessage",
}
TEAM: Json = {
    "chat_id": "77",
    "name": "Deal team",
    "group": True,
    "people": ["+15551234567", NORA],
    "service": "iMessage",
}
REFUSED = (
    "Atlas leaves Nora Lim ({}) out of every draft: the user asked it to (the user said not to"
    " text her). The user can lift it by telling Atlas to write to them again."
)
REFUSED_TO_USER = (
    "Atlas leaves Nora Lim ({}) out of every draft: you asked it to (you said not to text her)."
    " You can lift it by telling Atlas to write to them again."
)


@pytest.fixture(autouse=True)
def nora() -> None:
    config.save_rep_timezone("America/Los_Angeles")
    person("Nora Lim", "+1 (415) 555-0199")


def _leave_nora_out() -> None:
    left_out("+1 (415) 555-0199", by="user", why="the user said not to text her")


def _texted(fake_openai: FakeOpenAI, rpc: Rpc, mac: FakeMac, tool: str, arguments: Json) -> None:
    """A run that texts with `tool`; the Mac reads the conversation `arguments` names (Nora's,
    the deal team's for its chat_id)."""
    start_run(fake_openai, rpc, tool, arguments)
    ask = mac.next_ask()
    assert ask["method"] == "imessage.read"
    chat = TEAM if arguments.get("chat_id") == "77" else WITH_NORA
    mac.answer(ask, {"conversation": chat, "messages": [], "more": False})


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("DraftExternalMessage", {"platform": "imessage", "person": "(415) 555-0199"}),
        ("SendIMessage", {"person": "415-555-0199"}),
        ("DraftExternalMessage", {"platform": "imessage", "chat_id": "77"}),
    ],
)
def test_a_text_atlas_proposes_to_someone_left_out_is_refused_before_any_card(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, tool: str, arguments: Json
) -> None:
    _leave_nora_out()
    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, tool, {**arguments, "body": "Still on for Thursday?"})
        events = rpc.events_until_complete()
        assert mac.asks_nothing_for(0.5)

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {"error": REFUSED.format(NORA)}


def test_text_anyone_without_asking_never_texts_someone_left_out(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    rpc.call("text_sends.without_asking", {"on": True})
    _leave_nora_out()
    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, "SendIMessage", {"person": "(415) 555-0199", "body": "Hi"})
        events = rpc.events_until_complete()
        assert mac.asks_nothing_for(0.5)

    assert "approval.request" not in [e["type"] for e in events]
    assert tool_output(fake_openai) == {"error": REFUSED.format(NORA)}


def test_an_allowed_recipient_left_out_since_is_never_texted(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, "SendIMessage", {"person": NORA, "body": "Thursday?"})
        card = card_of(rpc.events_until_complete())
        decide(rpc, card, "always_allow")
        mac.answer(mac.next_ask(), {"sent_to": NORA})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
    _leave_nora_out()
    fake_openai.requests.clear()

    with mac_on_the_line(client, "imessage") as mac:
        _texted(fake_openai, rpc, mac, "SendIMessage", {"person": "(415) 555-0199", "body": "Hi"})
        events = rpc.events_until_complete()
        assert mac.asks_nothing_for(0.5)

    assert "approval.request" not in [e["type"] for e in events]


@pytest.mark.parametrize("decision", ["approve", "always_allow"])
def test_send_on_a_text_card_to_someone_left_out_since_is_refused_and_nothing_is_sent(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, decision: str
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        _texted(
            fake_openai,
            rpc,
            mac,
            "DraftExternalMessage",
            {"platform": "imessage", "person": "(415) 555-0199", "body": "Thursday?"},
        )
        card = card_of(rpc.events_until_complete())
        _leave_nora_out()

        with pytest.raises(RpcError) as refused:
            decide(rpc, card, decision)
        assert mac.asks_nothing_for(0.5)

    assert refused.value.message == REFUSED_TO_USER.format(NORA)
    [waiting] = rpc.call("approval.list")["cards"]
    assert (waiting["id"], waiting["status"]) == (card["id"], "pending")
