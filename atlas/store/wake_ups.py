"""Atlas's Wake-ups: the runs a change in a connected app started (a Connection assessment among
them), which Forget everything forgets with the user's chats
(docs/adr/2026-10-31-forget-everything-takes-atlass-wake-ups.md)."""

import sqlite3

from atlas.store.forgetting import Sessions


def sessions(database: sqlite3.Connection) -> list[str]:
    """The sessions of Atlas's Wake-ups: what a change in a connected app said and what Atlas made
    of it. A brief, a routine's run, an Open item's check or a notice that began on a change runs
    with another toolset, and stays."""
    rows = database.execute(
        "SELECT DISTINCT session_id FROM tasks WHERE parent_id IS NULL AND trigger = 'event'"
        " AND toolset IN ('wake_up', 'connection_assessment')"
    ).fetchall()
    return [row[0] for row in rows]


FORGETTING = (Sessions("Wake-ups", sessions),)
