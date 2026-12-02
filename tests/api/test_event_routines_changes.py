"""An event routine's owner when workflows conflict or change: conflicting workflows ask one card,
whose choices stay unique and answerable across pages, then start only the scope chosen; a retained
owner never becomes ambient work after its workflow changes, an edit fences a workflow already
investigating, and a stopped workflow releases later events to Atlas."""

import pytest
from fastapi.testclient import TestClient

from tests.api.event_routine_cases import app_options as app_options
from tests.api.event_routine_cases import event_routine, warm
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_slack_events import deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.waits import HANG_GUARD


def test_conflicting_workflows_ask_one_card_then_start_only_the_exact_selected_scope(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    chosen = event_routine(rpc, account, "Invoice")
    event_routine(rpc, account, "Discount")
    assert deliver(browser, clock, payload()).status_code == 202
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("execution.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    card = rpc.call("execution.list")["cards"][0]
    assert len(fake_openai.requests) == 2
    pending = rpc.call("task.questions", {"task_id": card["task"]["id"]})
    assert set(pending["questions"][0]["options"]) == {"Discount", "Invoice"}
    assert not rpc.call(
        "task.answer",
        {
            "task_id": card["task"]["id"],
            "question_id": pending["question_id"],
            "text": "Combine both",
        },
    )["accepted"]
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Invoice ready",
                "text": "The accepted invoice handoff is ready.",
                "category": "grow",
                "reason": "Advances the customer purchase.",
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {"task_id": card["task"]["id"], "question_id": pending["question_id"], "text": "Invoice"},
    )["accepted"]
    wait_calls(rpc, fake_openai, 3)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1 and cards[0]["id"] == card["id"]
    assert cards[0]["routine_id"] == chosen["id"]
    assert cards[0]["answers"][0]["answer"] == "Invoice"
    assert "Prepare only Invoice" in str(fake_openai.requests[-1]["input"])
    assert "Prepare only Discount" not in str(fake_openai.requests[-1]["input"])


@pytest.mark.parametrize(
    "names", [["Invoice", "Invoice"], ["One", "Two", "Three", "Four", "Five", "Six"]]
)
def test_conflict_choices_remain_unique_and_answerable_across_pages(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    names: list[str],
) -> None:
    import time

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    saved = [event_routine(rpc, account, name) for name in names]
    assert deliver(browser, clock, payload()).status_code == 202
    deadline = time.monotonic() + HANG_GUARD
    while not rpc.call("execution.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    card = rpc.call("execution.list")["cards"][0]
    task_id = card["task"]["id"]
    question = rpc.call("task.questions", {"task_id": task_id})
    assert question["questions"], question
    options = question["questions"][0]["options"]
    assert 2 <= len(options) <= 4 and len(set(options)) == len(options)
    if len(names) > 4:
        assert options[-1] == "Show more workflows"
        assert rpc.call(
            "task.answer",
            {"task_id": task_id, "question_id": question["question_id"], "text": options[-1]},
        )["accepted"]
        next_question = rpc.call("task.questions", {"task_id": task_id})
        assert next_question["question_id"] != question["question_id"]
        assert not rpc.call(
            "task.answer",
            {"task_id": task_id, "question_id": question["question_id"], "text": options[0]},
        )["accepted"]
        question = next_question
        options = question["questions"][0]["options"]
        assert 2 <= len(options) <= 4
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Selected work ready",
                "text": "The selected workflow's preparation is ready.",
                "category": "grow",
                "reason": "Advances the purchase.",
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {"task_id": task_id, "question_id": question["question_id"], "text": options[-1]},
    )["accepted"]
    wait_calls(rpc, fake_openai, 3)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1 and cards[0]["id"] == card["id"]
    assert cards[0]["routine_id"] in {routine["id"] for routine in saved}


@pytest.mark.parametrize("change", ["edit", "stop", "delete"])
def test_retained_owner_never_becomes_ambient_after_workflow_changes(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    change: str,
) -> None:
    import time

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    assert rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})["accepted"]
    assert deliver(browser, clock, payload()).status_code == 202
    time.sleep(0.3)
    if change == "edit":
        updated = rpc.call(
            "routine.save",
            {
                "id": routine["id"],
                "name": "Invoice revised",
                "instruction": "Prepare revised invoice",
                "enabled": True,
                "trigger": {
                    "kind": "event",
                    "source": "slack.thread",
                    "connection_id": account,
                    "resource": "C0DEAL:1791558000.000100",
                },
            },
        )["routine"]
        assert updated["id"] == routine["id"]
    else:
        assert rpc.call("routine." + change, {"routine_id": routine["id"]})["accepted"]
    time.sleep(1.3)
    assert len(fake_openai.requests) == 2
    assert not rpc.call("execution.list")["cards"]
    assert deliver(browser, clock, payload()).json()["duplicate"]


def test_edit_fences_an_event_workflow_already_investigating(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time

    from tests.fakes.fake_openai import Hold

    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    held = Hold()
    fake_openai.reply(
        held,
        ToolCall(
            "PublishResultCard",
            {
                "title": "Obsolete invoice",
                "text": "Work from the old instructions.",
                "category": "grow",
                "reason": "Old customer scope.",
            },
        ),
    )
    assert deliver(browser, clock, payload()).status_code == 202
    held.wait_reached()
    try:
        rpc.call(
            "routine.save",
            {
                "id": routine["id"],
                "name": "Revised invoice",
                "instruction": "Use the corrected PO.",
                "trigger": {
                    "kind": "event",
                    "source": "slack.thread",
                    "connection_id": account,
                    "resource": "C0DEAL:1791558000.000100",
                },
            },
        )
    finally:
        held.release()
    deadline = time.monotonic() + HANG_GUARD
    while any(task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert not rpc.call("execution.list")["cards"]


def test_a_stopped_workflow_releases_later_events_to_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    assert rpc.call("routine.stop", {"routine_id": routine["id"]})["accepted"]
    fake_openai.reply("The new message was assessed quietly.")
    assert deliver(browser, clock, payload("After")).status_code == 202
    wait_calls(rpc, fake_openai, 3)
    assert "Prepare only Invoice" not in str(fake_openai.requests[-1]["input"])
