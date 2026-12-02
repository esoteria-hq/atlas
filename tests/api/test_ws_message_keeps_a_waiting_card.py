"""A new message in a chat leaves the card waiting there live
(`.scratch/ci-runs-per-pr/issues/20-a-message-keeps-a-waiting-card.md`): asked for something
else while Rosa's website card waits, Atlas takes the new ask and the card can still be sent, by
Atlas or by the user themselves. Grok Bot's draft keeps its Send after the turn moves on ("Draft:
Send still works later", `~/code/atlas-studies/grokbot/prompts/real-system-prompt/cards/
CARD-PRESSES.md:660`), and only a request to stop supersedes the work before it
(`~/code/atlas-studies/grokbot/updates-2026-11-09/chat-evidence/system-prompt-00b0aa1.md:117`): a
Stop still withdraws the card. A computerUse Subagent waiting on its card holds the chat's browser,
so the new ask steers it (MessageSubagent): its first card stays live beside the next."""

import json
from typing import Any

import pytest

from atlas.integrations.cloud_computer_types import Parked, ParkedField
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_browser_send import rosas_card
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import hold_what_reaches_people

pytestmark = pytest.mark.usefixtures("streaming_chat")

type Json = dict[str, Any]

DANA_TOO = "Remove Dana Reyes from my LinkedIn connections too"
DANAS_PROFILE = "https://www.linkedin.com/in/dana-reyes"


def as_listed(rpc: Rpc, card: Json) -> Json:
    [listed] = [
        each
        for each in rpc.call("approval.list", {"include_recent": True})["cards"]
        if each["id"] == card["id"]
    ]
    return listed


def asked_for_dana_too(fake_openai: FakeOpenAI, rpc: Rpc, card: Json) -> None:
    """The user's second ask in the chat while `card` (Rosa's) waits; Atlas answers it."""
    fake_openai.reply("Opening Dana's profile.", when=lambda body: DANA_TOO in json.dumps(body))
    rpc.submit(card["session_id"], DANA_TOO)


@pytest.mark.parametrize("decision", ["approve", "do_it_myself"])
def test_a_second_ask_leaves_the_waiting_website_card_pressable(
    decision: str, fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    hold_what_reaches_people(fake_openai)
    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    asked = len(fake_openai.requests)

    asked_for_dana_too(fake_openai, rpc, card)

    assert any(DANA_TOO in json.dumps(r["input"]) for r in fake_openai.requests[asked:]), (
        "Atlas never took the second ask"
    )
    kept = as_listed(rpc, card)
    assert (kept["status"], kept["review_problem"]) == ("pending", None), (
        "the second ask stopped the card's work"
    )
    decide(rpc, kept, decision)
    done = updates_until_settled(rpc)[-1]
    if decision == "approve":
        assert done["status"] == "sent"
        assert [r.path for r in fake_cloud_computer.requests].count("/parked/send") == 1
    else:
        assert done["status"] == "dismissed"
        assert "/parked/send" not in [r.path for r in fake_cloud_computer.requests]


def test_a_stop_still_withdraws_the_waiting_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    hold_what_reaches_people(fake_openai)
    card = rosas_card(fake_openai, rpc, fake_cloud_computer)

    rpc.call("session.interrupt", {"session_id": card["session_id"]})

    with pytest.raises(RpcError):
        decide(rpc, as_listed(rpc, card), "approve")
    assert "/parked/send" not in [r.path for r in fake_cloud_computer.requests]


def test_steering_the_subagent_on_rosas_card_to_dana_too_keeps_rosas_card_and_brings_danas(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    hold_what_reaches_people(fake_openai)
    card = rosas_card(fake_openai, rpc, fake_cloud_computer)
    fake_cloud_computer.page(
        DANAS_PROFILE, title="Dana Reyes", snapshot="[22]<button />Remove connection"
    )
    fake_cloud_computer.parks(
        22,
        Parked(
            parked_id="parked-22",
            url=DANAS_PROFILE,
            title="Dana Reyes",
            button="Remove connection",
            fields=[ParkedField("Connection", "Dana Reyes")],
            picture="",
        ),
    )
    [subagent] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    steer = {"subagent_id": subagent["id"], "message": "Also remove Dana Reyes"}

    def chat(body: Json) -> bool:
        return DANA_TOO in json.dumps(body) and not in_computer_use(body)

    def steered(body: Json) -> bool:
        return in_computer_use(body) and "Also remove Dana Reyes" in json.dumps(body)

    fake_openai.reply(ToolCall("MessageSubagent", steer), when=chat)
    fake_openai.reply("Removing Dana waits on your card too.", when=chat)
    fake_openai.reply(ToolCall("OpenUrl", {"url": DANAS_PROFILE}), when=steered)
    summary = "Remove Dana Reyes from your LinkedIn connections"
    fake_openai.reply(
        ToolCall("ProposeElementClick", {"ref": 22, "summary": summary}), when=steered
    )
    fake_openai.reply("Status: blocked\nRemoving both waits on the user's cards.", when=steered)

    rpc.submit(card["session_id"], DANA_TOO)
    settle = fake_openai.settle
    assert settle is not None
    settle()

    listed = rpc.call("approval.list")["cards"]
    assert sorted((each["summary"], each["review_problem"]) for each in listed) == [
        (summary, None),
        (card["summary"], None),
    ], "Rosa's card didn't stay live beside Dana's"
    decide(rpc, as_listed(rpc, card), "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
