"""What the user typed in a chat, as they typed it."""

import sqlite3


def in_chat(connection: sqlite3.Connection, session_id: str) -> list[str]:
    """The user's own words in the chat, oldest first."""
    rows = connection.execute(
        "SELECT content FROM messages WHERE session_id=? AND role='user' AND summary=0 ORDER BY id",
        (session_id,),
    )
    return [str(content) for (content,) in rows]
