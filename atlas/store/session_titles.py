"""What naming a session reads and keeps: the user's words in it so far, the chats still waiting
for a name and how many times naming a session has failed (`harness.titles`)."""

import sqlite3

from atlas.store.db import transaction
from atlas.store.sessions import REPS_CHAT

# A session the model hasn't named: no title yet, or a placeholder Atlas wrote itself (a chat
# Atlas started, or a chat's first line from before chats waited for the model's name).
UNNAMED = "(sessions.title_source IS NULL OR sessions.title_source = 'derived')"
# The messages the user sees (`sessions.SHOWN`).
_SHOWN = "((active = 1 OR compacted = 1) AND summary = 0)"


def users_words(connection: sqlite3.Connection, session_id: str, *, chars: int) -> str:
    """The user's messages in the session, oldest first, a blank line apart, cut to `chars`;
    empty when they wrote nothing but files. A hidden wake's words, for the model alone, are
    Atlas's, not theirs."""
    rows = connection.execute(
        f"SELECT content FROM messages WHERE session_id = ? AND role = 'user' AND {_SHOWN}"
        " AND coalesce(json_extract(display_metadata, '$.hidden'), 0) = 0"
        " ORDER BY id",
        (session_id,),
    ).fetchall()
    return "\n\n".join(text.strip() for (text,) in rows if text.strip())[:chars]


def unnamed_chats(connection: sqlite3.Connection, *, fewer_tries_than: int) -> list[str]:
    """The user's chats the model hasn't named that they wrote in and whose naming failed fewer
    than `fewer_tries_than` times, most recently active first."""
    rows = connection.execute(
        f"SELECT id FROM sessions WHERE {REPS_CHAT} AND {UNNAMED} AND title_tries < ?"
        " AND EXISTS (SELECT 1 FROM messages WHERE session_id = sessions.id AND role = 'user')"
        " ORDER BY last_activity_at DESC, rowid DESC",
        (fewer_tries_than,),
    ).fetchall()
    return [session_id for (session_id,) in rows]


def count_try(connection: sqlite3.Connection, session_id: str) -> None:
    """One more try to name the session came to nothing."""
    with transaction(connection):
        connection.execute(
            "UPDATE sessions SET title_tries = title_tries + 1 WHERE id = ?", (session_id,)
        )
