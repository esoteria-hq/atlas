"""Atlas's Wake-ups, which Forget everything forgets with the user's chats
(docs/adr/2026-10-31-forget-everything-takes-atlass-wake-ups.md)."""

import sqlite3

from atlas.store.forgetting import Sessions


def sessions(database: sqlite3.Connection) -> list[str]:
    """The sessions of Atlas's Wake-ups; a brief, routine run, Open item check or notice that
    began on a change is not one."""
    rows = database.execute(
        "SELECT DISTINCT session_id FROM tasks WHERE parent_id IS NULL AND trigger = 'event'"
        " AND toolset IN ('wake_up', 'connection_assessment')"
    ).fetchall()
    return [row[0] for row in rows]


FORGETTING = (Sessions("Wake-ups", sessions),)
