"""A busy profile's first reads of Documents and the Trail stay within their budgets."""

import time
from typing import Any

from tests.api import heavy_profile as seed
from tests.api.first_read_budget import KB, sent
from tests.api.first_read_budget import database as database
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock


def test_a_year_of_documents_stays_within_budget(
    rpc: Rpc, database: Any, clock: MovableClock
) -> None:
    seed.documents_year(database, now=clock().timestamp())

    answer = rpc.call("document.list")

    assert sent(answer) < 70 * KB
    # A week of briefs and a month of the chats' documents, of the year's 2,000.
    assert len(answer["documents"]) <= 130


def test_a_year_of_what_atlas_did_stays_within_budget(rpc: Rpc, database: Any) -> None:
    # The Trail reads the wall clock, not the engine's (trail_handlers.list_trail).
    now = time.time()
    seed.decided_year(database, now=now - 3_600, per_day=4)
    seed.results_today(database, now=now - 60, count=40)

    first = rpc.call("trail.list", {})
    results = rpc.call("trail.list", {"before": None, "unseen_results": True})

    assert sent(first) < 155 * KB
    assert len(first["records"]) == 50 and first["next"] is not None
    assert sent(results) < 125 * KB
    assert (len(results["records"]), results["next"]) == (40, None)
    assert sent(rpc.call("financial.summary", {})) < 1 * KB
    assert sent(rpc.call("worth.tally", {})) < 1 * KB
