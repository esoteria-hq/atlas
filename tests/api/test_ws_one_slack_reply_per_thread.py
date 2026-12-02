"""One Slack reply card waits per thread: a newer reply Atlas drafts in the same thread replaces
the one still waiting; a message to the channel itself is a conversation of its own."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.slack_cards import ASKED_LINK, connect_esoteria
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack

type Json = dict[str, Any]


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> None:
    connect_esoteria(rpc, browser, fake_slack)


def run(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, call_id: str) -> Json:
    """A chat run of its own in which the model calls slack_send once; the card it proposed."""
    fake_openai.reply(ToolCall("slack_send", arguments, call_id=call_id))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Answer Priya in Slack.")
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def test_a_newer_reply_in_the_same_slack_thread_replaces_the_waiting_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    run(fake_openai, rpc, {"link": ASKED_LINK, "text": "Thursday at 10?"}, "call-1")
    second = run(fake_openai, rpc, {"link": ASKED_LINK, "text": "Thursday at 2?"}, "call-2")

    assert [card["id"] for card in rpc.call("approval.list")["cards"]] == [second["id"]]


def test_a_message_to_the_channel_leaves_a_waiting_thread_reply(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    first = run(fake_openai, rpc, {"link": ASKED_LINK, "text": "Thursday at 10?"}, "call-1")
    second = run(fake_openai, rpc, {"channel": "#acme-deal", "text": "Agenda below."}, "call-2")

    waiting = {card["id"] for card in rpc.call("approval.list")["cards"]}
    assert waiting == {first["id"], second["id"]}
