"""The cloud computer's cost checkpoint: seconds the broker reports again unmoved write nothing,
so a sleeping computer leaves the database as it was (the page watcher reads every page again
once it changes, ESO-601)."""

from contextlib import closing

from atlas.integrations.machine_broker import ComputerUsage
from atlas.store import computer_costs
from atlas.store.db import connect


def test_seconds_reported_again_unmoved_write_nothing() -> None:
    usage = ComputerUsage("machine-1", seconds=120.0, hour_usd=0.5, pricing_configured=True)
    with closing(connect()) as database, closing(connect()) as watcher:
        computer_costs.allocate(database, usage, now=1_000.0)
        before = watcher.execute("PRAGMA data_version").fetchone()[0]

        computer_costs.allocate(database, usage, now=1_001.0)
        assert watcher.execute("PRAGMA data_version").fetchone()[0] == before

        moved = ComputerUsage("machine-1", seconds=180.0, hour_usd=0.5, pricing_configured=True)
        computer_costs.allocate(database, moved, now=1_060.0)
        assert watcher.execute("PRAGMA data_version").fetchone()[0] != before
        assert database.execute(
            "SELECT seconds FROM computer_cost_checkpoint WHERE machine_id='machine-1'"
        ).fetchone() == (180.0,)
