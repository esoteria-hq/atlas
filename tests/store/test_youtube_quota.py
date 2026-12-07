"""A run YouTube's project quota refuses finishes its turn and pauses before its next one: a cap
never stops a run mid-step."""

import time
from contextlib import closing

import pytest

from atlas import paths
from atlas.harness.wall_clock import utc_now
from atlas.store import allowances, stuck_cards, task_suspension, tasks, youtube_quota
from atlas.store.db import connect
from tests.store.test_notifications import card_work

_QUOTA = (
    "youtube_projects:\n  sales:\n    exclusive_profile: true\n"
    "    retention_policy: atlas_default\n    retention_review: fixture-only\n"
    "    search_day: 1\n    other_day: 1\n    task_requests: 5\n"
)


def test_a_run_refused_youtube_quota_finishes_its_turn_then_pauses() -> None:
    paths.config_file().write_text(_QUOTA)
    with closing(connect()) as database:
        work = card_work(database)
        database.execute("UPDATE tasks SET lease_until=? WHERE id=?", (time.time() + 60, work.id))
        token = allowances.execution_allowance.set(
            allowances.ExecutionAllowance(database, work.id, utc_now)
        )
        try:
            youtube_quota.reserve(database, "sales", "search", time.time())
            with pytest.raises(allowances.AllowanceExceeded):
                youtube_quota.reserve(database, "sales", "search", time.time())
        finally:
            allowances.execution_allowance.reset(token)
        marked = tasks.find(database, work.id)
        assert marked is not None
        assert (marked.status, marked.wait_reason) == ("running", "quota")
        assert task_suspension.stops_at_its_turn(database, marked)
        assert stuck_cards.find(database, work.id) is None
