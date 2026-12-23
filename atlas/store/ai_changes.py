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


@dataclass(frozen=True)
class Answer:
    """`ai` answers in a chat from the message `after` on. `instead_of`: the one asked first, whose
    place it took. `limits`: those used up just then, and until when."""

    after: int
    ai: str
    instead_of: str | None
    limits: Mapping[str, float | None]


def answered(database: sqlite3.Connection, session_id: str, answer: Answer) -> AiChange | None:
    """Record it. The change it makes, when another answered last, or none has yet and it took one's
    place."""
    earlier = [each for each in _answers(database, session_id) if each.after <= answer.after]
    if earlier and earlier[-1].ai == answer.ai:
        return None
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO ai_answers"
            " (after_message_id, session_id, ai, instead_of, used_up)"
            " SELECT id, session_id, ?, ?, ? FROM messages WHERE id = ? AND session_id = ?",
            (
                answer.ai,
                answer.instead_of,
                json.dumps(dict(answer.limits)),
                answer.after,
                session_id,
            ),
        )
    before = [each for each in earlier if each.after < answer.after]
    return _changes([*before, answer]).get(answer.after)


def newest_message(database: sqlite3.Connection, session_id: str) -> int:
    """The id of the newest message the chat shows; 0 with none. Never a summary, which it leaves
    out."""
    [newest] = database.execute(
        "SELECT COALESCE(MAX(id), 0) FROM messages WHERE session_id = ? AND summary = 0",
        (session_id,),
    ).fetchone()
    return int(newest)


def in_chat(database: sqlite3.Connection, session_id: str) -> dict[int, AiChange]:
    """The chat's changes, by the message each came after."""
    return _changes(_answers(database, session_id))


def _answers(database: sqlite3.Connection, session_id: str) -> list[Answer]:
    rows = database.execute(
        "SELECT after_message_id, ai, instead_of, used_up FROM ai_answers"
        " JOIN messages ON messages.id = after_message_id"
        " WHERE ai_answers.session_id = ? AND (active = 1 OR compacted = 1)"
        " ORDER BY after_message_id",
        (session_id,),
    )
    return [Answer(after, ai, asked, json.loads(limits)) for after, ai, asked, limits in rows]


def _changes(answers: Iterable[Answer]) -> dict[int, AiChange]:
    found: dict[int, AiChange] = {}
    last: str | None = None
    for each in answers:
        before = last or each.instead_of
        if before is not None and before != each.ai:
            at_its_limit = before in each.limits
            found[each.after] = AiChange(each.ai, before, at_its_limit, each.limits.get(before))
        last = each.ai
    return found
