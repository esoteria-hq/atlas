"""Forget everything cleanup for the self-improvement signal, attribution, and refinement tables."""

from __future__ import annotations

import sqlite3

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step


def forget_all(database: sqlite3.Connection) -> None:
    with transaction(database):
        database.execute("DELETE FROM draft_revisions")
        database.execute("DELETE FROM attribution_events")
        database.execute("DELETE FROM refinement_ledger")
        database.execute("DELETE FROM harness_entry_outcomes")


FORGETTING = (
    Step(
        "self-improvement history",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_all(forgetting.database),
    ),
)
