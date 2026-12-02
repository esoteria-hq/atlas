"""Events on paused work: a paused matching routine never falls back to ambient work, events held
for it never block newer ones on the connection, a workflow chosen for an event can't resume
monitoring the user paused, and an event on a paused outcome, or on its source, returns or names
that outcome instead of adding active work."""

from datetime import timedelta

from fastapi.testclient import TestClient

from tests.api.event_routine_cases import app_options as app_options
from tests.api.event_routine_cases import event_routine, paused_deal_item, thread_payload, warm
from tests.api.model_calls import wait_calls
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_slack_events import deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.waits import HANG_GUARD


def test_paused_matching_routine_never_falls_back_to_ambient_work(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    assert rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})["accepted"]
    assert deliver(browser, clock, payload()).status_code == 202
    time.sleep(1)
    assert len(fake_openai.requests) == 2
    assert not rpc.call("execution.list")["cards"]
    assert deliver(browser, clock, payload()).json()["duplicate"]
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Resumed invoice",
                "text": "The selected PO handoff is ready.",
                "category": "grow",
                "reason": "Advances the purchase.",
            },
        )
    )
    assert rpc.call("routine.set", {"routine_id": routine["id"], "enabled": True})["accepted"]
    wait_calls(rpc, fake_openai, 3)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1 and cards[0]["routine_id"] == routine["id"]


def test_events_held_for_a_paused_workflow_never_block_newer_events_on_the_connection(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time

    from tests.api.test_slack_events import WORKSPACE
    from tests.fakes.slack_content import SlackPost

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    assert rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})["accepted"]
    for number in range(25):
        assert deliver(browser, clock, payload("Held" + str(number))).status_code == 202
    time.sleep(0.6)
    assert len(fake_openai.requests) == 2
    other = "1791559000.000200"
    fake_slack.content(WORKSPACE).add(
        SlackPost("C0DEAL", "U2", other, "A separate renewal question needs an answer.")
    )
    fake_openai.reply("The separate renewal conversation was assessed quietly.")
    clock.now += timedelta(seconds=1)
    assert deliver(browser, clock, thread_payload("Unowned", other)).status_code == 202
    wait_calls(rpc, fake_openai, 3)
    assert "Prepare only Invoice" not in str(fake_openai.requests[-1]["input"])


def test_a_workflow_chosen_for_an_event_cannot_resume_monitoring_the_rep_paused(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import json
    import time

    from tests.api.test_open_item_identity import perform

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    session, paused = paused_deal_item(rpc, fake_openai, account, clock)
    event_routine(rpc, account, "Invoice")
    event_routine(rpc, account, "Discount")
    assert deliver(browser, clock, payload()).status_code == 202
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("execution.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    card = rpc.call("execution.list")["cards"][0]
    pending = rpc.call("task.questions", {"task_id": card["task"]["id"]})
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "edit",
                    "id": paused["id"],
                    "expected_revision": paused["revision"],
                    "monitoring": "active",
                    "inactive_reason": "",
                    "check_at": clock().timestamp() + 3600,
                    "evidence": "The new Slack message asks about the invoice.",
                }
            ),
        )
    )
    fake_openai.reply("Recorded the invoice question privately.")
    before = len(fake_openai.requests)
    assert rpc.call(
        "task.answer",
        {"task_id": card["task"]["id"], "question_id": pending["question_id"], "text": "Invoice"},
    )["accepted"]
    wait_calls(rpc, fake_openai, before + 2)
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert "error" in outputs[-1]
    state = perform(fake_openai, rpc, session, {"action": "get", "id": paused["id"]})["item"]
    assert state["monitoring"] == "paused"


def test_a_new_event_on_a_paused_outcome_returns_it_instead_of_adding_active_work(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import json

    from tests.api.test_open_item_identity import perform

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    session, paused = paused_deal_item(rpc, fake_openai, account, clock)
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "deal-invoice-again",
                    "text": "Prepare the invoice the buyer asked about again.",
                    "done_when": "The invoice is paid.",
                    "next": "Prepare the invoice.",
                    "waiting_on": "user",
                    "check_at": clock().timestamp() + 3600,
                    "evidence": "The buyer asked again in the deal thread.",
                }
            ),
        )
    )
    fake_openai.reply("The paused invoice outcome stays paused.")
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Again")).status_code == 202
    wait_calls(rpc, fake_openai, before + 2)
    added = next(
        json.loads(part["output"])
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert added["item"]["id"] == paused["id"]
    assert "paused" in added["note"]
    listed = perform(fake_openai, rpc, session, {"action": "search"})
    assert [item["id"] for item in listed["items"]] == [paused["id"]]
    assert listed["items"][0]["monitoring"] == "paused"


def test_an_event_on_a_paused_outcomes_source_names_that_outcome_before_atlas_starts(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    _session, paused = paused_deal_item(rpc, fake_openai, account, clock)
    fake_openai.reply("The paused invoice outcome stays paused.")
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Again")).status_code == 202
    wait_calls(rpc, fake_openai, before + 1)
    given = str(fake_openai.requests[before]["input"])
    assert "the user paused or stopped" in given
    assert "Do not resume or act on them. Add new evidence." in given
    assert "ask the user once whether to bring it back, saying why now" in given
    assert paused["id"] in given and "The user paused the invoice follow-up." in given
