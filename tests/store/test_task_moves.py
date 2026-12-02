"""A task moves only as its declared lifecycle allows (`lifecycles.TASKS`): work the user stopped,
or that finished, never comes back by a write that didn't look where it stood, and work held for
its budget belongs to no run (docs/adr/2026-11-10-every-lifecycle-is-declared-once.md)."""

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
from atlas.store import (
    allowances,
    computer_costs,
    research_charges,
    stuck_cards,
    task_states,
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
        # Start-up recovery's start raised after an await the Stop landed during.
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
    token = allowances.execution_allowance.set(allowances.ExecutionAllowance(database, task.id))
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
    computer_costs.admit(database, _HoursUsedUp())


def _out_of_research_units(database: sqlite3.Connection) -> None:
    paths.config_file().write_text(
        "research_rates:\n  exa:\n    dated: 2026-10-11\n    usd_per_unit: 0.01\n"
        "    exclusive_profile: true\n    retention_policy: atlas_default\n"
        "    retention_review: fixture-only\n    profile_day_units: 100\n    task_units: 5\n"
        "    operations: {exa_search: 10}\n"
    )
    research_charges.reserve(database, "exa", "c1", "exa_search")


def _out_of_youtube_quota(database: sqlite3.Connection) -> None:
    paths.config_file().write_text(
        "youtube_projects:\n  atlas-test:\n    exclusive_profile: true\n    "
        "retention_policy: atlas_default\n    retention_review: fixture-only\n    "
        "search_day: 1\n    other_day: 10\n    task_requests: 5\n"
    )
    # At 120, past the run's minute of lease (`card_work`): it is between turns.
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
        # Its run's lease has run out, so it is between turns (`task_suspension.suspend_family`).
        task = card_work(database)
        with _spending_for(database, task), pytest.raises(allowances.AllowanceExceeded):
            spend(database)
        held = _now(database, task.id)
        assert (held.status, held.wait_reason) == ("waiting", wait)
        assert (held.owner, held.lease_until) == (None, 0)
        assert held.epoch > task.epoch
        # Its card still says why it paused, as the run's end said it before.
        assert stuck_cards.find(database, task.id) is not None
        # The run that met the budget no longer owns the work: its end changes nothing.
        tasks.finish(database, task, "completed", now=4, result="Done.")
        assert _now(database, task.id).status == "waiting"


@pytest.mark.parametrize("ending", ["completed", "failed", "waiting", "ready"])
def test_a_run_that_ends_after_the_user_stopped_its_work_leaves_it_stopped(ending: str) -> None:
    with closing(connect()) as database:
        task = card_work(database)
        # The user's Stop lands while the run awaits (a source read, a reconciliation).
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
