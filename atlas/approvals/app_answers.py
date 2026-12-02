"""What an app of the apps table answered to a card's action, as the card keeps it: words as words,
anything else as JSON, and past `ANSWER_CHARS` its start, the whole saved in the session's saved
results for Atlas to read."""

import json
import logging
import sqlite3
from typing import Any

from atlas.connections.reach import Reach
from atlas.store import prospect_imports, saved_results
from atlas.store.approvals import Card

logger = logging.getLogger(__name__)

# How much of the app's answer the card keeps; a longer one is saved whole.
ANSWER_CHARS = 4_000


def kept(
    card: Card, reach: Reach, database: sqlite3.Connection, title: str, answer: dict[str, Any]
) -> tuple[str, str | None]:
    """The app's answer as the card keeps it, and where it is saved whole when it is longer than
    `ANSWER_CHARS` (its start kept at a line's end; None when it isn't, or couldn't be)."""
    words = answer.get("text") if set(answer) == {"text"} else None
    text = words if isinstance(words, str) else json.dumps(answer, ensure_ascii=False)
    if len(text) <= ANSWER_CHARS:
        return text, None
    prospect_imports.retain_card(database, card.id, answer)
    whole = text if isinstance(words, str) else json.dumps(answer, ensure_ascii=False, indent=1)
    start = whole[:ANSWER_CHARS]
    start = start[: start.rfind("\n")] if "\n" in start else start
    try:
        saved = saved_results.save(
            card.session_id,
            title,
            whole,
            now=reach.now(),
        )
    except OSError:
        logger.exception("couldn't save %s", title)
        return start, None
    # As `atlas.tools.saved` names a saved result, so Read opens it.
    return start, f"saved/{saved.name}.txt"


def saved_words(saved_as: str | None) -> str:
    """What the outcome's words add for an answer saved whole: where Atlas reads it."""
    return f" Its whole answer is saved as {saved_as} for Atlas to read." if saved_as else ""
