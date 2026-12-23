"""Work on the user's Claude subscription when their plan reaches its usage limit
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.harness import claude_turns
from atlas.harness.claude_turns import AT_ITS_LIMIT
from atlas.store import tasks
from atlas.store.db import connect
from tests.api.comeback_chats import chat_with_item, ended, turn_of
from tests.api.loop_passes import engine_passes
from tests.api.rpc import Rpc
from tests.api.task_statuses import task_of, until_status
from tests.fakes import fake_claude as claude_code
from tests.fakes.clock import MovableClock
from tests.fakes.fake_claude import FakeClaude, Session, Step, Use, claude_program, reviewing
from tests.fakes.fake_openai import FakeOpenAI
from tests.store.work_origins import woken
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

REPORT = "Acme renews in March."
RESEARCH: Json = {"subagent_type": "executor", "description": "Research", "prompt": "Research Acme"}
ROUTINE: Json = {
    "action": "create",
    "name": "Acme pricing watch",
    "prompt": "Check Acme's pricing page for changes",
    "schedule": "0 9 * * 1",
}


def _atlas(name: str, arguments: Json, call_id: str | None = None) -> Use:
    return Use(f"mcp__atlas__{name}", arguments, call_id)


def _said(content: str, call_id: str = "toolu_send") -> Use:
    return _atlas("SendToUser", {"content": content, "end_turn": True}, call_id)


def _child(session: Session) -> bool:
    return "Your assignment:" in session.prompt


def _reported(session: Session) -> bool:
    return not _child(session) and REPORT in session.prompt


def _wait_for(found: Callable[[], tasks.Task | None]) -> tasks.Task:
    deadline = time.monotonic() + HANG_GUARD
    while (task := found()) is None:
        assert time.monotonic() < deadline, "it never started"
        time.sleep(0.02)
    return task


def _routine(rpc: Rpc) -> str:
    return rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]


def test_a_routines_run_at_the_plans_limit_waits_for_the_reset_then_finishes_by_itself(
    rpc: Rpc, fake_claude: FakeClaude, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    routine = _routine(rpc)
    resets = clock.now + timedelta(minutes=40)
    fake_claude.at_its_limit(resets.timestamp())
    fake_claude.turn(
        Step(_atlas("UpdateRoutineProgress", {"action": "update", "quiet": True})),
        Step("Nothing changed."),
    )

    task_id = rpc.call("routine.run", {"routine_id": routine})["task_id"]

    waiting = until_status(rpc, task_id, "waiting", "failed", "completed")
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "plan-limit")
    assert len(fake_claude.sessions) == 1
    health = rpc.call("model.health")
    assert health["kind"] == "plan_limit"
    assert health["fix"] == "yours"
    assert health["resets_at"] == resets.timestamp()
    assert health["problem"] == AT_ITS_LIMIT
    clock.now = resets - timedelta(minutes=1)
    engine_passes(fake_openai)
    still = task_of(rpc, task_id)
    assert (still["status"], still["wait_reason"]) == ("waiting", "plan-limit")
    assert len(fake_claude.sessions) == 1
    fake_claude.plan_resets()
    clock.now = resets + timedelta(minutes=2)

    done = until_status(rpc, task_id, "completed", "failed")
    assert done["status"] == "completed"
    assert len(fake_claude.sessions) == 2
    assert rpc.call("model.health")["problem"] is None
    assert claude_code.AT_ITS_LIMIT not in fake_claude.sessions[1].prompt
    [check] = rpc.call("routine.list")["routines"][0]["checks"]
    assert (check["task_id"], check["outcome"]) == (task_id, "quiet")
    assert rpc.call("execution.list")["cards"] == []


def test_a_wake_up_at_the_plans_limit_waits_for_the_reset_then_finishes_by_itself(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    resets = clock.now + timedelta(minutes=40)
    fake_claude.at_its_limit(resets.timestamp())
    fake_claude.turn(Step("Nothing about Acme's deal needs the user."))
    with closing(connect()) as database:
        wake_up = woken(database)
        tasks.requeue(database, wake_up, now=clock.now.timestamp())

    waiting = until_status(rpc, wake_up.id, "waiting", "failed", "completed")
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "plan-limit")
    fake_claude.plan_resets()
    clock.now = resets + timedelta(minutes=2)

    assert until_status(rpc, wake_up.id, "completed", "failed")["status"] == "completed"
    assert len(fake_claude.sessions) == 2


def test_a_comeback_at_the_plans_limit_waits_for_the_reset_in_its_chat(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config.save_rep_timezone("UTC")
    due, resets = clock.now + timedelta(hours=1), clock.now + timedelta(hours=2)
    _, item = chat_with_item(fake_openai, rpc, due.timestamp())
    monkeypatch.setenv("PATH", f"{claude_program(tmp_path / 'bin').parent}:/usr/bin:/bin")
    config.save_line("model", "claude-subscription")
    claude = FakeClaude()
    claude_turns.use_client(claude.connect)
    try:
        claude.at_its_limit(resets.timestamp())
        claude.turn(Step("Nothing new on the hotels."))

        clock.now = due + timedelta(minutes=5)
        comeback = _wait_for(lambda: turn_of(item))
        waiting = until_status(rpc, comeback.id, "waiting", "failed", "completed")
        assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "plan-limit")
        claude.plan_resets()
        clock.now = resets + timedelta(minutes=2)

        assert until_status(rpc, comeback.id, "completed", "failed")["status"] == "completed"
        assert ended(item)
        assert len(claude.sessions) == 2
    finally:
        claude_turns.use_client(None)


def test_a_subagent_at_the_plans_limit_waits_and_its_parent_hears_its_report_after_the_reset(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    fake_claude.turn(
        Step(_atlas("Task", RESEARCH, "toolu_task")),
        Step(_said("Researching Acme in the background.", "toolu_on_it")),
    )
    fake_claude.turn(Step(REPORT), when=_child)
    fake_claude.turn(Step(_said("Acme renews in March, per the research.")), when=_reported)
    resets = clock.now + timedelta(minutes=40)
    fake_claude.at_its_limit(resets.timestamp(), when=_child)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Delegate the Acme research")

    [helper] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    helper = until_status(rpc, helper["id"], "waiting", "failed", "completed")
    assert (helper["status"], helper["wait_reason"]) == ("waiting", "plan-limit")
    parent = task_of(rpc, helper["parent_id"])
    assert (parent["status"], parent["wait_reason"]) == ("waiting", "children")
    fake_claude.plan_resets()
    clock.now = resets + timedelta(minutes=2)

    events = rpc.events_until_complete(session_id=session)
    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "Acme renews in March, per the research."
    ]
    assert task_of(rpc, helper["id"])["status"] == "completed"
    assert task_of(rpc, helper["parent_id"])["status"] == "completed"
    assert [s for s in fake_claude.sessions if not _child(s)][-1].prompt.count(REPORT) == 1


def test_a_chat_at_the_plans_limit_waits_for_the_reset_then_answers_by_itself(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    resets = clock.now + timedelta(hours=2)
    fake_claude.at_its_limit(resets.timestamp())
    fake_claude.turn(Step(_said("Dana runs sales at Acme.")))
    session = rpc.call("session.create")["session_id"]

    assert rpc.submit(session, "Who is Dana at Acme?")[-1]["payload"]["status"] == "yielded"

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "plan-limit")
    waits = task["plan_limit"]
    assert (waits["plan"], waits["said"]) == ("Claude", AT_ITS_LIMIT)
    assert waits["resets_at"] == resets.timestamp()
    assert resets.timestamp() <= waits["goes_on_at"] <= resets.timestamp() + 60
    fake_claude.plan_resets()
    clock.now = resets + timedelta(minutes=2)

    assert until_status(rpc, task["id"], "completed", "failed")["status"] == "completed"
    [asked, answered] = rpc.call("session.history", {"session_id": session})["messages"]
    assert asked["text"] == "Who is Dana at Acme?"
    assert "Dana runs sales at Acme." in str(answered["parts"])


def test_auto_review_at_the_plans_limit_fails_safe_into_its_card(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    fake_claude.at_its_limit((clock.now + timedelta(hours=2)).timestamp(), when=reviewing)
    fake_claude.turn(
        Step(Use("mcp__atlas__UpdateRoutine", ROUTINE, "toolu_first")),
        Step(_said("It waits for your Allow.")),
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Keep an eye on Acme's pricing")

    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert card["status"] == "pending"
    assert rpc.call("routine.list")["routines"] == []
    assert any(reviewing(call) for call in fake_claude.calls)
