"""Where in a chat another AI took over from the last to answer there, and why. Worked out from
which AI answered after each message the chat still has, so an answer edited away or asked for
again leaves no note of its own behind."""

import json
import sqlite3
from collections.abc import Iterable, Mapping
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


type _Row = tuple[int, str, str | None, str]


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
    earlier = [row for row in _rows(database, session_id) if row[0] <= after]
    if earlier and earlier[-1][1] == ai:
        return None
    row: _Row = (after, ai, instead_of, json.dumps(limits))
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO ai_answers"
            " (after_message_id, session_id, ai, instead_of, used_up)"
            " SELECT id, session_id, ?, ?, ? FROM messages WHERE id = ? AND session_id = ?",
            (ai, instead_of, row[3], after, session_id),
        )
    return _changes([*(each for each in earlier if each[0] < after), row]).get(after)


def newest_message(database: sqlite3.Connection, session_id: str) -> int:
    """The id of the chat's newest message; 0 with none."""
    [newest] = database.execute(
        "SELECT COALESCE(MAX(id), 0) FROM messages WHERE session_id = ?", (session_id,)
    ).fetchone()
    return int(newest)


def in_chat(database: sqlite3.Connection, session_id: str) -> dict[int, AiChange]:
    """The chat's changes, by the message each came after."""
    return _changes(_rows(database, session_id))


def _rows(database: sqlite3.Connection, session_id: str) -> list[_Row]:
    return database.execute(
        "SELECT after_message_id, ai, instead_of, used_up FROM ai_answers"
        " JOIN messages ON messages.id = after_message_id"
        " WHERE ai_answers.session_id = ? AND (active = 1 OR compacted = 1)"
        " ORDER BY after_message_id",
        (session_id,),
    ).fetchall()


def _changes(rows: Iterable[_Row]) -> dict[int, AiChange]:
    found: dict[int, AiChange] = {}
    last: str | None = None
    for after, ai, instead_of, used_up in rows:
        before = last or instead_of
        if before is not None and before != ai:
            limits: dict[str, float | None] = json.loads(used_up)
            found[after] = AiChange(ai, before, before in limits, limits.get(before))
        last = ai
    return found
