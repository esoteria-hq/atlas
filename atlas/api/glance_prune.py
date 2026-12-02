"""The daily prune of Glances older than 90 days (`glances.prune`), on the recovery loop's pass, as
the observations are pruned on the admission loop's: once when the engine starts and then each day
on the engine's clock (.scratch/glances/spec.md, The engine store)."""

import sqlite3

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
