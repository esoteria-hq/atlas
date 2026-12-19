"""A task moves only as its declared lifecycle allows (`lifecycles.TASKS`,
docs/adr/2026-11-10-every-lifecycle-is-declared-once.md)."""

import sqlite3
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import cast

import pytest

from atlas import paths
from atlas.api import routine_guard
from atlas.harness.agent import Agent
from atlas.harness.wall_clock import utc_now
from atlas.store import (
    allowances,
    computer_costs,
    research_charges,
    stuck_cards,
    task_states,
    task_suspension,
    tasks,
    youtube_quota,
)
from atlas.store.db import connect
from tests.store.test_notifications import card_work

_COULDNT_START = "Atlas ran into a problem starting it."


def _now(database: sqlite3.Connection, task_id: str) -> tasks.Task:
    found = tasks.find(database, task_id)
    assert found is not None
    return found


def test_work_the_user_stopped_while_it_started_stays_stopped_when_starting_fails() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        tasks.stop(database, task.id, now=2)
        tasks.fail(database, task.id, _COULDNT_START, now=3)
        after = _now(database, task.id)
        assert (after.status, after.stop_requested) == ("stopped", True)
        assert stuck_cards.find(database, task.id) is None


def test_work_that_couldnt_start_still_fails_with_its_card_stuck() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        tasks.fail(database, task.id, _COULDNT_START, now=3)
        assert _now(database, task.id).status == "failed"
        assert stuck_cards.find(database, task.id) is not None


@pytest.mark.parametrize("ending", ["completed", "stopped"])
def test_waiting_on_the_user_never_brings_back_work_that_ended(ending: str) -> None:
    with closing(connect()) as database:
        task = card_work(database, card=False)
        if ending == "completed":
            tasks.finish(database, task, "completed", now=2, result="Done.")
        else:
            tasks.stop(database, task.id, now=2)
        waits = task_states.wait_on_the_rep(database, task.id, "try-again", now=3, result="Again")
        assert not waits
        assert _now(database, task.id).status == ending


def test_a_brief_that_failed_still_waits_on_try_again() -> None:
    with closing(connect()) as database:
        task = card_work(database, card=False)
        tasks.finish(database, task, "failed", now=2, result="No calendar.")
        assert task_states.wait_on_the_rep(database, task.id, "try-again", now=3, result="Again")
        after = _now(database, task.id)
        assert (after.status, after.wait_reason) == ("waiting", "try-again")


@contextmanager
def _spending_for(database: sqlite3.Connection, task: tasks.Task) -> Generator[None]:
    token = allowances.execution_allowance.set(
        allowances.ExecutionAllowance(database, task.id, utc_now)
    )
    try:
        yield
    finally:
        allowances.execution_allowance.reset(token)


@dataclass(frozen=True)
class _HoursUsedUp:
    machine_id: str = "m1"
    seconds: float = 60
    hour_usd: float = 0.5
    out_of_hours: bool = True


def _out_of_computer_hours(database: sqlite3.Connection) -> None:
    computer_costs.admit(database, _HoursUsedUp(), utc_now)


def _out_of_research_units(database: sqlite3.Connection) -> None:
    paths.config_file().write_text(
        "research_rates:\n  exa:\n    dated: 2026-10-11\n    usd_per_unit: 0.01\n"
        "    exclusive_profile: true\n    retention_policy: atlas_default\n"
        "    retention_review: fixture-only\n    profile_day_units: 100\n    task_units: 5\n"
        "    operations: {exa_search: 10}\n"
    )
    research_charges.reserve(database, "exa", "c1", "exa_search", clock=utc_now)


def _out_of_youtube_quota(database: sqlite3.Connection) -> None:
    paths.config_file().write_text(
        "youtube_projects:\n  atlas-test:\n    exclusive_profile: true\n    "
        "retention_policy: atlas_default\n    retention_review: fixture-only\n    "
        "search_day: 1\n    other_day: 10\n    task_requests: 5\n"
    )
    youtube_quota.reserve(database, "atlas-test", "search", 120)
    youtube_quota.reserve(database, "atlas-test", "search", 120)


@pytest.mark.parametrize(
    ("spend", "wait"),
    [
        (_out_of_computer_hours, "budget"),
        (_out_of_research_units, "quota"),
        (_out_of_youtube_quota, "quota"),
    ],
)
def test_work_held_for_its_budget_belongs_to_no_run(
    spend: Callable[[sqlite3.Connection], None], wait: str
) -> None:
    with closing(connect()) as database:
        task = card_work(database)
        with _spending_for(database, task), pytest.raises(allowances.AllowanceExceeded):
            spend(database)
        held = _now(database, task.id)
        assert (held.status, held.wait_reason) == ("waiting", wait)
        assert (held.owner, held.lease_until) == (None, 0)
        assert held.epoch > task.epoch
        assert stuck_cards.find(database, task.id) is not None
        tasks.finish(database, task, "completed", now=4, result="Done.")
        assert _now(database, task.id).status == "waiting"


@pytest.mark.parametrize("ending", ["completed", "failed", "waiting", "ready"])
def test_a_run_that_ends_after_the_user_stopped_its_work_leaves_it_stopped(ending: str) -> None:
    with closing(connect()) as database:
        task = card_work(database)
        tasks.stop(database, task.id, now=2)
        tasks.finish(database, task, cast(tasks.TaskStatus, ending), now=3, result="Late.")
        after = _now(database, task.id)
        assert (after.status, after.stop_requested) == ("stopped", True)
        assert after.result != "Late."
        assert stuck_cards.find(database, task.id) is None


def test_a_stopped_runs_own_end_still_lets_its_work_go() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        tasks.stop(database, task.id, now=2)
        tasks.finish(database, task, "stopped", now=3)
        after = _now(database, task.id)
        assert (after.status, after.owner, after.lease_until) == ("stopped", None, 0)


def test_a_routine_found_unready_after_the_user_stopped_it_shows_no_stuck_card() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        tasks.stop(database, task.id, now=2)
        environment = routine_guard.Environment(lambda: datetime.fromtimestamp(3, UTC), None)
        routine_guard.stuck(
            routine_guard.ExecutionConnection(database, cast(Agent, None), environment),
            task,
            "Gmail isn't connected.",
        )
        assert _now(database, task.id).status == "stopped"
        assert stuck_cards.find(database, task.id) is None


def test_task_states_release_yield_complete_and_stop_going() -> None:
    with closing(connect()) as database:
        staged = card_work(database, card=False)
        task_states.release_to_ready(database, staged.id)
        ready = _now(database, staged.id)
        assert (ready.status, ready.owner, ready.lease_until) == ("ready", None, 0)

        yielding = card_work(database, card=False)
        task_states.yield_to_waiting(database, yielding.id, yielding.owner, yielding.epoch)
        waited = _now(database, yielding.id)
        assert (waited.status, waited.owner, waited.lease_until) == ("waiting", None, 0)

        answering = card_work(database, card=False)
        task_states.wait_on_the_rep(database, answering.id, "answer", now=2)
        assert task_states.complete_answered(database, answering.id, now=3)
        assert not task_states.complete_answered(database, answering.id, now=4)
        done_ans = _now(database, answering.id)
        assert (done_ans.status, done_ans.wait_reason) == ("completed", None)

        resolved = card_work(database, card=False)
        task_states.wait_on_the_rep(database, resolved.id, "resolved", now=2)
        task_states.complete_resolved(database, resolved.id, now=3)
        done_res = _now(database, resolved.id)
        assert (done_res.status, done_res.wait_reason) == ("completed", "resolved")

        task_states.stop_going(database)
        assert _now(database, staged.id).status == "stopped"
        assert _now(database, done_res.id).status == "completed"


def test_resume_family_readies_routine_paused_tasks_only() -> None:
    with closing(connect()) as database:
        parent = card_work(database, card=False)
        child = tasks.begin(
            database,
            session_id=parent.session_id,
            message_id=parent.message_id,
            instruction="helper",
            trigger="job",
            toolset="chat",
            owner="engine",
            now=1,
            parent_id=parent.id,
        )
        task_suspension.suspend_family(database, parent.id, "routine-pause", now=2)
        assert _now(database, parent.id).wait_reason == "routine-pause"
        assert _now(database, child.id).wait_reason == "routine-pause"

        task_suspension.resume_family(database, parent.id, "routine-pause", now=3)
        assert (_now(database, parent.id).status, _now(database, parent.id).wait_reason) == (
            "ready",
            None,
        )
        assert (_now(database, child.id).status, _now(database, child.id).wait_reason) == (
            "ready",
            None,
        )
