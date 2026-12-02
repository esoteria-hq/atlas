"""pages.changed for What Atlas did past its first two hundred results: a result seen there
still names the page."""

import time
from contextlib import closing

from atlas.store import trail_seen
from atlas.store.db import connect
from tests.api import heavy_profile as seed
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import looks_often as looks_often
from tests.api.page_change_cases import named_since, settled
from tests.api.rpc import Rpc
from tests.waits import until


def test_a_result_seen_past_the_first_two_hundred_names_what_atlas_did(
    rpc: Rpc, looks_often: None
) -> None:
    rpc.event()
    with closing(connect()) as database:
        seed.results_today(database, now=time.time() - 60, count=230)
    assert until(named_since(rpc, "trail"))
    settled(rpc)

    # Home reads every page of the unseen Results (`home-results.ts`), so it draws the oldest.
    pages = [rpc.call("trail.list", {"unseen_results": True})]
    while pages[-1]["next"] is not None:
        pages.append(rpc.call("trail.list", {"unseen_results": True, "before": pages[-1]["next"]}))
    oldest = pages[-1]["records"][-1]["id"]
    with closing(connect()) as database:
        trail_seen.mark_seen(database, [oldest], now=time.time())

    assert until(named_since(rpc, "trail"))
