"""A research provider's daily unit cap counts the last day's calls, whatever became of them: a
call whose units the provider never told counts its bound that day, not every day after."""

import time
from contextlib import closing

import pytest

from atlas import paths
from atlas.harness.wall_clock import utc_now
from atlas.store import allowances, research_charges, stuck_cards, task_suspension, tasks
from atlas.store.db import connect
from tests.store.test_notifications import card_work

RATES = (
    "research_rates:\n  exa:\n    dated: 2026-10-11\n    usd_per_unit: 0.01\n"
    "    exclusive_profile: true\n    retention_policy: atlas_default\n"
    "    retention_review: fixture-only\n    profile_day_units: 10\n    task_units: 10\n"
    "    operations: {exa_search: 10}\n"
)


def test_a_call_with_untold_units_counts_against_its_day_only() -> None:
    paths.config_file().write_text(RATES)
    with closing(connect()) as database:
        reservation, rate, bound = research_charges.reserve(
            database, "exa", "c1", "exa_search", clock=utc_now
        )
        research_charges.settle(reservation, None, rate, bound)

        with pytest.raises(allowances.AllowanceExceeded):
            research_charges.reserve(database, "exa", "c1", "exa_search", clock=utc_now)

        database.execute("UPDATE call_allowances SET created_at=?", (time.time() - 2 * 86400,))
        research_charges.reserve(database, "exa", "c1", "exa_search", clock=utc_now)


def test_a_run_refused_research_units_finishes_its_turn_then_pauses() -> None:
    paths.config_file().write_text(RATES)
    with closing(connect()) as database:
        work = card_work(database)
        database.execute("UPDATE tasks SET lease_until=? WHERE id=?", (time.time() + 60, work.id))
        token = allowances.execution_allowance.set(
            allowances.ExecutionAllowance(database, work.id, utc_now)
        )
        try:
            research_charges.reserve(database, "exa", "c1", "exa_search", clock=utc_now)
            with pytest.raises(allowances.AllowanceExceeded):
                research_charges.reserve(database, "exa", "c1", "exa_search", clock=utc_now)
        finally:
            allowances.execution_allowance.reset(token)
        marked = tasks.find(database, work.id)
        assert marked is not None
        assert (marked.status, marked.wait_reason) == ("running", "quota")
        assert task_suspension.stops_at_its_turn(database, marked)
        assert stuck_cards.find(database, work.id) is None
