"""Switching a routine back on makes it run again, and a routine that can't run again says why:
a one-off that ran is finished, a goal that ended is ended."""

import time
from contextlib import closing
from datetime import timedelta

import pytest

from atlas.store import routines
from atlas.store.db import connect, transaction
from tests.api.atlas_goals import make_atlas_goal
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_routine_cards import wait_for_card
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


def _weekly(rpc: Rpc) -> Json:
    return rpc.call(
        "routine.save",
        {
            "name": "Monday pipeline",
            "instruction": "Review my pipeline",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]


def _listed(rpc: Rpc, routine_id: str) -> Json:
    return next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine_id)


def test_a_stopped_routine_switched_on_is_scheduled_and_runs(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine = _weekly(rpc)
    assert rpc.call("routine.stop", {"routine_id": routine["id"]})["accepted"]
    assert _listed(rpc, routine["id"])["next_at"] is None

    assert rpc.call("routine.set", {"routine_id": routine["id"], "enabled": True})["accepted"]

    switched = _listed(rpc, routine["id"])
    assert switched["enabled"] is True
    assert switched["next_at"] is not None
    assert switched["ended"] is None
    fake_openai.reply("Three quiet deals.")
    started = rpc.call("routine.run", {"routine_id": routine["id"]})
    assert started["status"] == "started"
    assert wait_for_card(rpc, started["task_id"], "completed")["task"]["result"] == (
        "Three quiet deals."
    )


def test_a_one_off_that_ran_is_finished_and_switching_it_on_says_why(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    at = (clock.now + timedelta(hours=1)).timestamp()
    routine = rpc.call(
        "routine.save",
        {
            "name": "Renewal nudge",
            "instruction": "Check the renewal",
            "trigger": {"kind": "once", "at": at, "timezone": "UTC"},
        },
    )["routine"]
    assert _listed(rpc, routine["id"])["ended"] is None
    fake_openai.reply("Renewal checked.")
    clock.now = clock.now + timedelta(hours=2)
    deadline = time.monotonic() + HANG_GUARD
    while not (runs := _listed(rpc, routine["id"])["runs"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    task_id = runs[0]["id"]
    wait_for_card(rpc, task_id, "completed")

    finished = _listed(rpc, routine["id"])
    assert (finished["enabled"], finished["ended"]) == (False, "finished")
    with pytest.raises(RpcError, match="Reschedule this completed one-off routine"):
        rpc.call("routine.set", {"routine_id": routine["id"], "enabled": True})


def test_resuming_an_open_items_check_resumes_tracking_the_item(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """Resume on an Open item's check does what the item's own Resume does: the item is tracked
    again and its check runs, as its Pause paused both."""
    from tests.api.open_item_steps import perform

    session = rpc.call("session.create")["session_id"]
    item = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "add",
            "goal_key": "resumed-check-po",
            "text": "Waiting for the Acme PO.",
            "done_when": "PO accepted.",
            "next": "Read current mail for the PO.",
            "waiting_on": "them",
            "check_at": clock().timestamp() + 60,
            "evidence": "The user asked to follow the PO.",
        },
    )["item"]
    with closing(connect()) as database, transaction(database):
        # The item's check routine of the release before, switched off by the upgrade.
        check = routines.save(
            database,
            routine_id=None,
            name="Waiting for the Acme PO",
            instruction="Follow up the item.",
            schedule=None,
            timezone="UTC",
            enabled=False,
            next_at=None,
            now=clock().timestamp(),
        ).id
        database.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision) VALUES(?,?,1)",
            (item["id"], check),
        )
    paused = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "edit",
            "id": item["id"],
            "monitoring": "paused",
            "inactive_reason": "The user paused it.",
            "evidence": "The user said so.",
        },
    )["item"]
    assert paused["monitoring"] == "paused"

    before = len(fake_openai.requests)
    fake_openai.reply("The PO is still pending; stay quiet.")

    assert rpc.call("routine.set", {"routine_id": check, "enabled": True})["accepted"]

    with closing(connect()) as database:
        resumed = database.execute(
            "SELECT status,monitoring FROM open_items WHERE id=?", (item["id"],)
        ).fetchone()
    assert tuple(resumed) == ("open", "active")
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < before + 1:
        assert time.monotonic() < deadline, "the resumed check never ran"
        time.sleep(0.02)
    assert "Waiting for the Acme PO." in str(fake_openai.requests[-1]["input"])


def test_a_goal_that_ended_is_ended_and_switching_it_on_says_why(rpc: Rpc) -> None:
    routine = _weekly(rpc)
    make_atlas_goal(routine["id"])
    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE routine_automation SET state='expired' WHERE routine_id=?", (routine["id"],)
        )
    assert _listed(rpc, routine["id"])["ended"] == "ended"
    with pytest.raises(RpcError, match="This routine has ended"):
        rpc.call("routine.set", {"routine_id": routine["id"], "enabled": True})
