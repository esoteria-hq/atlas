"""Work on the user's ChatGPT subscription when their plan reaches its Codex usage limit
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import time
from datetime import timedelta
from typing import Any

from atlas.harness.codex_turns import AT_ITS_LIMIT
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_codex import Call, FakeCodex, Started, Step, reviewing
from tests.waits import HANG_GUARD, quiet_for

type Json = dict[str, Any]

REPORT = "Acme renews in March."
RESEARCH: Json = {"subagent_type": "executor", "description": "Research", "prompt": "Research Acme"}
ROUTINE: Json = {
    "action": "create",
    "name": "Acme pricing watch",
    "prompt": "Check Acme's pricing page for changes",
    "schedule": "0 9 * * 1",
}


def _said(content: str, call_id: str = "call_send") -> Call:
    return Call("SendToUser", {"content": content, "end_turn": True}, call_id)


def _child(started: Started) -> bool:
    return "Your assignment:" in started.prompt


def _reported(started: Started) -> bool:
    return not _child(started) and REPORT in started.prompt


def _task(rpc: Rpc, task_id: str) -> Json:
    listed = rpc.call("task.list", {"task_id": task_id})["tasks"]
    return next(task for task in listed if task["id"] == task_id)


def _until(rpc: Rpc, task_id: str, *statuses: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        task = _task(rpc, task_id)
        if task["status"] in statuses:
            return task
        time.sleep(0.01)
    raise AssertionError(f"the task never reached {statuses}")


def test_a_routines_run_at_the_plans_limit_waits_for_the_reset_then_finishes_by_itself(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    resets = clock.now + timedelta(minutes=40)
    fake_codex.at_its_limit(resets.timestamp())
    fake_codex.turn(
        Step(Call("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        Step("Nothing changed."),
    )

    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]

    waiting = _until(rpc, task_id, "waiting", "failed", "completed")
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "plan-limit")
    assert len(fake_codex.runs) == 1
    health = rpc.call("model.health")
    assert health["kind"] == "plan_limit"
    assert health["fix"] == "yours"
    assert health["resets_at"] == resets.timestamp()
    assert health["problem"] == AT_ITS_LIMIT
    clock.now = resets - timedelta(minutes=1)
    assert quiet_for(1, lambda: len(fake_codex.runs) > 1)
    fake_codex.plan_resets()
    clock.now = resets + timedelta(minutes=2)

    done = _until(rpc, task_id, "completed", "failed")
    assert done["status"] == "completed"
    assert len(fake_codex.runs) == 2
    assert rpc.call("model.health")["problem"] is None
    [check] = rpc.call("routine.list")["routines"][0]["checks"]
    assert (check["task_id"], check["outcome"]) == (task_id, "quiet")


def test_a_subagent_at_the_plans_limit_waits_and_its_parent_hears_its_report_after_the_reset(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    fake_codex.turn(
        Step(Call("Task", RESEARCH, "call_task")),
        Step(_said("Researching Acme in the background.", "call_on_it")),
    )
    fake_codex.turn(Step(REPORT), when=_child)
    fake_codex.turn(Step(_said("Acme renews in March, per the research.")), when=_reported)
    resets = clock.now + timedelta(minutes=40)
    fake_codex.at_its_limit(resets.timestamp(), when=_child)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")

    [helper] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    helper = _until(rpc, helper["id"], "waiting", "failed", "completed")
    assert (helper["status"], helper["wait_reason"]) == ("waiting", "plan-limit")
    parent = _task(rpc, helper["parent_id"])
    assert (parent["status"], parent["wait_reason"]) == ("waiting", "children")
    fake_codex.plan_resets()
    clock.now = resets + timedelta(minutes=2)

    events = rpc.events_until_complete(session_id=session)
    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme renews in March, per the research."
    ]
    assert _task(rpc, helper["id"])["status"] == "completed"
    assert _task(rpc, helper["parent_id"])["status"] == "completed"


def test_the_users_chat_turn_at_the_plans_limit_still_ends_saying_so(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp())
    session = rpc.call("session.create")["session_id"]

    done = rpc.submit(session, "Who is Dana at Acme?")[-1]["payload"]

    assert (done["status"], done["error"], done["reason"]) == ("error", AT_ITS_LIMIT, "model_busy")
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["wait_reason"] != "plan-limit"
    health = rpc.call("model.health")
    assert (health["kind"], health["fix"], health["problem"]) == (
        "plan_limit",
        "yours",
        AT_ITS_LIMIT,
    )
    assert health["resets_at"] is not None

    # Leaving the rate-limited subscription clears the banner immediately.
    rpc.call("model_key.leave_subscription", {})
    assert rpc.call("model.health")["problem"] is None


def test_auto_review_at_the_plans_limit_fails_safe_into_its_card(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    fake_codex.at_its_limit((clock.now + timedelta(hours=2)).timestamp(), when=reviewing)
    fake_codex.turn(
        Step(Call("UpdateRoutine", ROUTINE, "call_first")),
        Step(_said("It waits for your Allow.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Keep an eye on Acme's pricing")

    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert card["status"] == "pending"
    assert rpc.call("routine.list")["routines"] == []
    assert any(reviewing(call) for call in fake_codex.calls)
