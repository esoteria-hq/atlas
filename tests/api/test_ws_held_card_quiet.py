"""A turn held on a card says nothing more: the card is the ask (Grok Bot's "send no message
describing the card"), so words the run ends on after a call whose card waits on the user are its
own, never sent for it, and it is not reminded that they reached nobody. On the Mac, a coding job
launched under Ask every time showed "The launch is waiting on the user's approval card; nothing to
deliver yet" as a chat message (ticket 31, run 2026-11-12-03-33-25-71829)."""

import json

import pytest

from atlas import paths
from atlas.harness.undelivered_reply import UNDELIVERED_REPLY
from tests.api.cloud_computers import name_cloud_computer
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_coding_jobs import LAUNCH, RELAY, coding_agent
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import blocked, review
from tests.fakes.side_calls import is_side_call

ON_IT = "On it, handing the login loop to a coding job."
NOTE_TO_ITSELF = "The launch is waiting on the user's approval card; nothing to deliver yet."


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def _chat(body: Json) -> bool:
    return not is_side_call(body)


def _sent(events: list[Json]) -> list[str]:
    return [event["payload"]["content"] for event in events if event["type"] == "message.sent"]


def test_words_after_a_launch_held_on_its_card_are_not_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    review(fake_openai, blocked("Nobody asked for this coding job.", None))
    retry = {**LAUNCH, "request_approval": True, "block_reason": "Nobody asked for it."}
    fake_openai.reply(ToolCall("SendToUser", {"content": ON_IT}), coding_agent(LAUNCH), when=_chat)
    fake_openai.reply(coding_agent(retry, "retry"), when=_chat)
    fake_openai.reply(NOTE_TO_ITSELF, when=_chat)
    fake_openai.reply("", when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Fix the login loop in our site's repo")

    assert [e for e in events if e["type"] == "approval.request"], "the launch waits on its card"
    assert _sent(events) == [ON_IT]
    calls = [body for body in fake_openai.requests if _chat(body)]
    told = [UNDELIVERED_REPLY in json.dumps(body["input"], ensure_ascii=False) for body in calls]
    assert told == [False, False, False]


@pytest.mark.parametrize(
    "about_the_card",
    [
        # Mac run 2026-11-12-19-49-46-84518, case 3, rows 420 and 425 of the same turn.
        "The job for your login fix is set up and waits on your OK to run.",
        "The job's still waiting on your approval card. Approve it whenever you're ready.",
    ],
)
def test_a_message_about_the_card_while_it_waits_is_not_sent(
    about_the_card: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    review(fake_openai, blocked("Nobody asked for this coding job.", None))
    retry = {**LAUNCH, "request_approval": True, "block_reason": "Nobody asked for it."}
    fake_openai.reply(ToolCall("SendToUser", {"content": ON_IT}), coding_agent(LAUNCH), when=_chat)
    fake_openai.reply(coding_agent(retry, "retry"), when=_chat)
    fake_openai.reply(ToolCall("SendToUser", {"content": about_the_card}), when=_chat)
    fake_openai.reply("", when=_chat)
    fake_openai.reply("", when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Fix the login loop in our site's repo")

    assert [e for e in events if e["type"] == "approval.request"], "the launch waits on its card"
    assert _sent(events) == [ON_IT]


# Live run 2026-11-12-21-41-51-87752, case 1, try 1, rows 57-62: the message about the card was
# refused, and the words the run then ended on reached the user under the waiting card.
ABOUT_THE_CARD = ToolCall(
    "SendToUser",
    {
        "content": "The job's launch card is ready; approve it on your Mac and I'll pick it up "
        "from there.",
        "end_turn": True,
    },
)


@pytest.mark.parametrize(
    "after_the_card",
    [
        pytest.param(ABOUT_THE_CARD, id="a refused message about the card"),
        pytest.param(coding_agent({"action": "list"}, "list"), id="a read"),
    ],
)
def test_closing_words_are_not_sent_while_the_card_holds_the_turn(
    after_the_card: ToolCall,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    review(fake_openai, blocked("Nobody asked for this coding job.", None))
    retry = {**LAUNCH, "request_approval": True, "block_reason": "Nobody asked for it."}
    fake_openai.reply(ToolCall("SendToUser", {"content": ON_IT}), coding_agent(LAUNCH), when=_chat)
    fake_openai.reply(coding_agent(retry, "retry"), when=_chat)
    fake_openai.reply(after_the_card, when=_chat)
    fake_openai.reply("Ending my turn here, the card carries the ask.", when=_chat)
    fake_openai.reply("", when=_chat)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Fix the login loop in our site's repo")

    assert [e for e in events if e["type"] == "approval.request"], "the launch waits on its card"
    assert _sent(events) == [ON_IT]
    history = rpc.call("session.history", {"session_id": session})["messages"]
    shown = [p["content"] for m in history for p in m["parts"] if p["kind"] == "message"]
    assert shown == [ON_IT]
