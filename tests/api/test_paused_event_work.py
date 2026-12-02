"""Event work paused with its routine waits on the rep's own choice: its card never says it needs
them, and Continue can't resume it until the routine is resumed."""

import time

import pytest
from fastapi.testclient import TestClient

from tests.api.event_routine_cases import event_routine, warm
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_slack_events import deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.waits import HANG_GUARD, until


@pytest.fixture
def app_options():
    return {"observe_sources": True}


def _paused_work(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> tuple[Json, Json]:
    """An event routine and its work, paused by the rep while Atlas was on it."""
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    held = Hold()
    fake_openai.reply(
        held,
        ToolCall(
            "PublishResultCard",
            {
                "title": "Invoice follow-up",
                "text": "The invoice needs a PO.",
                "category": "grow",
                "reason": "Open invoice.",
            },
        ),
    )
    assert deliver(browser, clock, payload()).status_code == 202
    held.wait_reached()
    try:
        assert rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})["accepted"]
    finally:
        held.release()
    deadline = time.monotonic() + HANG_GUARD
    while True:
        paused = [
            task
            for task in rpc.call("task.list")["tasks"]
            if task["parent_id"] is None and task["wait_reason"] == "routine-pause"
        ]
        if paused and paused[0]["status"] == "waiting":
            return routine, paused[0]
        assert time.monotonic() < deadline, rpc.call("task.list")
        time.sleep(0.02)


def test_a_paused_event_routines_card_does_not_need_the_rep(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    _, task = _paused_work(rpc, browser, fake_slack, fake_openai, clock)

    card = rpc.call("execution.get", {"task_id": task["id"]})["card"]

    assert card["needs_you"] is False


def test_continue_on_work_paused_with_its_routine_says_resume_the_routine_first(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    _, task = _paused_work(rpc, browser, fake_slack, fake_openai, clock)

    with pytest.raises(RpcError, match="Resume the routine first"):
        rpc.call("task.continue", {"task_id": task["id"]})

    [still] = [t for t in rpc.call("task.list")["tasks"] if t["id"] == task["id"]]
    assert (still["status"], still["wait_reason"]) == ("waiting", "routine-pause")


def test_a_paused_owner_leaves_the_change_to_the_active_one_whatever_it_does_next(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    paused = event_routine(rpc, account, "Invoice")
    active = event_routine(rpc, account, "Discount")
    assert rpc.call("routine.set", {"routine_id": paused["id"], "enabled": False})["accepted"]
    held = Hold()
    fake_openai.reply(
        held,
        ToolCall(
            "PublishResultCard",
            {
                "title": "Discount handoff",
                "text": "The discount handoff is ready.",
                "category": "grow",
                "reason": "Advances the purchase.",
            },
        ),
    )

    assert deliver(browser, clock, payload()).status_code == 202
    held.wait_reached()
    try:
        rpc.call("routine.delete", {"routine_id": paused["id"]})
    finally:
        held.release()

    until(lambda: rpc.call("execution.list")["cards"])
    [card] = rpc.call("execution.list")["cards"]
    assert card["routine_id"] == active["id"], card
