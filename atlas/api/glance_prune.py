"""The daily prune of Glances older than 90 days (`glances.prune`) and the periodic proactive
Glances bridge (`GlanceBridge`), on the recovery loop's pass."""

import sqlite3

from atlas.api.engine_work import Concern, EveryPass
from atlas.api.glance_bridge import GlanceBridge
from atlas.store import glances

DAY = 86400.0


class GlancePrune:
    """Prunes on its first tick and then once a day; a prune that fails is tried again next tick."""

    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database
        self._next_at: float | None = None

    def tick(self, now: float) -> None:
        if self._next_at is not None and now < self._next_at:
            return
        glances.prune(self._database, now=now)
        self._next_at = now + DAY


def glance_concerns(database: sqlite3.Connection) -> list[Concern]:
    """The Glances upkeep concerns: daily retention pruning and the proactive observation bridge."""
    return [
        Concern("glance_prune", cadence=EveryPass(GlancePrune(database).tick)),
        Concern("glance_bridge", cadence=EveryPass(GlanceBridge(database).tick)),
    ]
