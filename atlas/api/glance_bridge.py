"""Periodic tick runner that bridges new high-signal Glances into Atlas's observation stream."""

import sqlite3

from atlas.proactive import glance_bridge

EVERY = 60.0


class GlanceBridge:
    """Runs the Glances proactive bridge on its first tick (initializing the cursor without
    backlog flood) and then every `EVERY` seconds; a failed tick retries on the next pass."""

    def __init__(
        self,
        database: sqlite3.Connection,
        *,
        every: float = EVERY,
        cooldown_seconds: float = glance_bridge.COOLDOWN_SECONDS,
    ) -> None:
        self._database = database
        self._every = every
        self._cooldown_seconds = cooldown_seconds
        self._next_at: float | None = None

    def tick(self, now: float) -> int:
        if self._next_at is not None and now < self._next_at:
            return 0
        emitted = glance_bridge.run_pass(
            self._database,
            now=now,
            cooldown_seconds=self._cooldown_seconds,
        )
        self._next_at = now + self._every
        return emitted
