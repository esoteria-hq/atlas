"""What a session's model has read, from its stored history (every message it still sees, the ones
compression summarized included, never one an edit took away): the tools whose results it holds.
A decision reads these again on every call, so after a restart or a retry it reads what the run
read before."""

import sqlite3

# The messages the model still reads, whole or in compression's summary.
_SEEN = "(active = 1 OR compacted = 1)"


def tools_answered(connection: sqlite3.Connection, session_id: str) -> frozenset[str]:
    """The tools whose results the session's history holds, by the name each was saved under."""
    rows = connection.execute(
        "SELECT DISTINCT tool_name FROM messages WHERE session_id = ? AND role = 'tool'"
        f" AND {_SEEN} AND tool_name IS NOT NULL",
        (session_id,),
    )
    return frozenset(row[0] for row in rows)
