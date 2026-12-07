"""What an app of the apps table answered to a card's action, as the card keeps it."""

import json
import logging
import sqlite3
from typing import Any

from atlas.connections.reach import Reach
from atlas.store import prospect_imports, saved_results
from atlas.store.approvals import Card

logger = logging.getLogger(__name__)

ANSWER_CHARS = 4_000


def kept(
    card: Card, reach: Reach, database: sqlite3.Connection, title: str, answer: dict[str, Any]
) -> tuple[str, str | None]:
    """The answer as the card keeps it, and where it is saved whole when longer than
    `ANSWER_CHARS` (None when it isn't, or couldn't be saved)."""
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
    return start, saved_results.saved_path(saved.name)


def saved_words(saved_as: str | None) -> str:
    return f" Its whole answer is saved as {saved_as} for Atlas to read." if saved_as else ""
