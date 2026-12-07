"""What a session's model has read, from its stored history (every message it still sees, the ones
compression summarized included, never one an edit took away): the tools whose results it holds,
one tool's results as stored, and the user's own words in it. A decision reads these again on
every call, so after a restart or a retry it reads what the run read before."""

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


def results_of(connection: sqlite3.Connection, session_id: str, tool: str) -> list[str]:
    """Every result of `tool` the session's history holds, as the tool returned it, oldest
    first."""
    rows = connection.execute(
        f"SELECT content FROM messages WHERE session_id = ? AND role = 'tool' AND {_SEEN}"
        " AND tool_name = ? ORDER BY id",
        (session_id, tool),
    )
    return [row[0] for row in rows]


def users_words(connection: sqlite3.Connection, session_id: str) -> list[str]:
    """What the user wrote in the session, oldest first: their own messages in their chat or
    Compose, never a message Atlas put there for them (a wake, news), compression's summary (the
    model's words, from everything it read) or any other session's."""
    rows = connection.execute(
        f"SELECT m.content FROM messages m JOIN sessions s ON s.id = m.session_id"
        f" WHERE m.session_id = ? AND m.role = 'user' AND {_SEEN} AND m.summary = 0"
        " AND s.source IN ('chat', 'compose')"
        " AND COALESCE(json_extract(m.display_metadata, '$.from_atlas'), 0) = 0"
        " ORDER BY m.id",
        (session_id,),
    )
    return [row[0] for row in rows]
