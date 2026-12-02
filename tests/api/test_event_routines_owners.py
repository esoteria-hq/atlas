"""Accepted event routines own matching observations once under their saved scope: one routine owns
a matching Slack change once, compatible routines with the same goal share one investigation, a
routine can't start on a change in an app that never tells Atlas, and Atlas can save an exact-goal
event continuation without a poll time."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.api.event_routine_cases import app_options as app_options
from tests.api.event_routine_cases import warm
from tests.api.model_calls import wait_calls
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_slack_events import configured, deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.waits import until


def test_one_accepted_event_routine_owns_a_matching_slack_change_once(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = configured(rpc, browser, fake_slack, fake_openai)
    fake_openai.reply("Verified delivery quietly.")
    assert deliver(browser, clock, payload("Warmup")).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    saved = rpc.call(
        "routine.save",
        {
            "name": "PO invoice handoff",
            "instruction": (
                "For this selected PO conversation, prepare its invoice handoff "
                "after verifying current evidence."
            ),
            "trigger": {
                "kind": "event",
                "source": "slack.thread",
                "connection_id": account,
                "resource": "C0DEAL:1791558000.000100",
            },
        },
    )["routine"]
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Invoice handoff ready",
                "text": "The current PO supports the requested invoice handoff.",
                "category": "grow",
                "reason": "The customer PO advances its opportunity.",
            },
        )
    )
    assert deliver(browser, clock, payload()).status_code == 202
    wait_calls(rpc, fake_openai, 3)
    cards = until(lambda: rpc.call("execution.list")["cards"])
    assert len(cards) == 1 and cards[0]["routine_id"] == saved["id"]
    current = str(fake_openai.requests[-1]["input"])
    assert "For this selected PO conversation" in current
    assert "current PO is approved" in current
    assert deliver(browser, clock, payload()).json()["duplicate"]
    assert len(rpc.call("execution.list")["cards"]) == 1


@pytest.mark.parametrize("source", ["business.changed", "device.file", "google.chat"])
def test_a_routine_cant_start_on_a_change_in_an_app_that_never_tells_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    source: str,
) -> None:
    from tests.api.rpc import RpcError

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    with pytest.raises(RpcError, match="run it at a set time instead"):
        rpc.call(
            "routine.save",
            {
                "name": "Deal moved",
                "instruction": "Prepare the next step when the deal changes.",
                "trigger": {"kind": "event", "source": source, "connection_id": account},
            },
        )
    assert rpc.call("routine.list")["routines"] == []


def test_atlas_can_save_an_exact_goal_event_continuation_without_a_poll_time(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    creates(
        fake_openai,
        {
            "name": "Invoice continuation",
            "prompt": "Prepare the invoice when the exact PO thread changes.\n"
            "Finished when: Invoice paid and verified",
            "goal": "po-invoice:123",
            "event": {
                "source": "slack.thread",
                "connection_id": account,
                "resource": "C0DEAL:1791558000.000100",
            },
        },
    )
    fake_openai.reply("The PO continuation is saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(
        session, "Keep preparing this customer's invoice when the selected PO conversation changes."
    )
    saved = rpc.call("routine.list")["routines"]
    assert len(saved) == 1 and saved[0]["next_at"] is None
    assert saved[0]["automation"]["completion_condition"] == "Invoice paid and verified"


def test_compatible_same_goal_event_routines_share_one_investigation(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    session = rpc.call("session.create")["session_id"]
    # Atlas schedules the same goal twice, to different end dates: two routines, one goal.
    for days, name in ((2, "First invoice"), (3, "Second invoice")):
        creates(
            fake_openai,
            {
                "name": name,
                "prompt": "Prepare the same invoice handoff\nFinished when: Invoice handed off",
                "goal": "same-po",
                "ends_at": (clock() + timedelta(days=days)).timestamp(),
                "event": {
                    "source": "slack.thread",
                    "connection_id": account,
                    "resource": "C0DEAL:1791558000.000100",
                },
            },
        )
        fake_openai.reply("Saved.")
        rpc.submit(session, "Keep preparing the invoice handoff when the PO thread changes.")
    first, second = rpc.call("routine.list")["routines"]
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "One invoice ready",
                "text": "One accepted invoice handoff is ready.",
                "category": "grow",
                "reason": "The same customer purchase advances.",
            },
        )
    )
    assert deliver(browser, clock, payload()).status_code == 202
    # Two chats of three model calls each (the skill, the save, the reply) and one run.
    wait_calls(rpc, fake_openai, 9)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1 and cards[0]["routine_id"] in {first["id"], second["id"]}
    assert len(fake_openai.requests) == 9
