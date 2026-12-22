"""Where in a chat another AI took over from the last to answer there, and why."""

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class AiChange:
    """`ai` answers from here where `before` did, each as the user knows it ("Claude", "Codex",
    "your OpenAI key"). `at_its_limit`: `before` was used up, `until` when (Unix seconds; None
    when it never said)."""

    ai: str
    before: str
    at_its_limit: bool = False
    until: float | None = None


def answered(
    database: sqlite3.Connection,
    session_id: str,
    ai: str,
    *,
    after: int,
    limits: Mapping[str, float | None],
    instead_of: str | None,
) -> AiChange | None:
    """Record that `ai` answers in the chat from the message `after` on. The change, when another
    answered last, or none has yet and `ai` answers `instead_of` the one asked. `limits`: those
    used up now, and until when."""
    row = database.execute(
        "SELECT ai FROM answering_ai WHERE session_id = ?", (session_id,)
    ).fetchone()
    before = str(row[0]) if row is not None else instead_of
    if row is not None and before == ai:
        return None
    with transaction(database):
        database.execute(
            "INSERT INTO answering_ai (session_id, ai) VALUES (?, ?)"
            " ON CONFLICT (session_id) DO UPDATE SET ai = excluded.ai",
            (session_id, ai),
        )
        if before is None or before == ai:
            return None
        change = AiChange(ai, before, before in limits, limits.get(before))
        database.execute(
            "INSERT OR REPLACE INTO ai_changes"
            " (after_message_id, session_id, ai, before, at_its_limit, until)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (after, session_id, ai, before, change.at_its_limit, change.until),
        )
    return change


def newest_message(database: sqlite3.Connection, session_id: str) -> int:
    """The id of the chat's newest message; 0 with none."""
    [newest] = database.execute(
        "SELECT COALESCE(MAX(id), 0) FROM messages WHERE session_id = ?", (session_id,)
    ).fetchone()
    return int(newest)


def in_chat(database: sqlite3.Connection, session_id: str) -> dict[int, AiChange]:
    """The chat's changes, by the message each came after."""
    return {
        after: AiChange(ai, before, bool(at_its_limit), until)
        for after, ai, before, at_its_limit, until in database.execute(
            "SELECT after_message_id, ai, before, at_its_limit, until FROM ai_changes"
            " WHERE session_id = ?",
            (session_id,),
        )
    }
