"""The work no lesson may apply to, read from what the store keeps."""

import json
import sqlite3
from collections.abc import Sequence
from typing import cast

from atlas.store import action_reviews, execution_cards, open_items, tasks, wake_up_rows
from atlas.store.cards_log import Line
from atlas.store.lesson_rules import Never

_SCORED: tuple[tuple[str, Never], ...] = (
    ("buyer", "buyer"),
    ("money", "money"),
    ("asked_to_watch", "watched"),
)


def never(database: sqlite3.Connection, lines: Sequence[Line], *, sure: float) -> dict[str, Never]:
    found: dict[str, Never] = {}
    for line in lines:
        if line.card_id is None:
            continue
        why = _scored(database, line.started.row_id, sure) or _on_item(database, line.card_id)
        if why is not None:
            found[line.card_id] = why
    return found


def of_work(database: sqlite3.Connection, card_id: str, *, sure: float) -> Never | None:
    """None for marginal work."""
    card = execution_cards.find(database, card_id)
    if card is None:
        return None
    row = wake_up_rows.find(database, card.origin_id) if card.origin_id else None
    row = row or wake_up_rows.first_of(database, card_id)
    return _scored(database, row.id if row else None, sure) or _on_item(database, card_id)


def _scored(database: sqlite3.Connection, row_id: str | None, sure: float) -> Never | None:
    if row_id is None:
        return None
    row = database.execute(
        "SELECT scores_json FROM ambient_decisions WHERE observation_id=?", (row_id,)
    ).fetchone()
    loaded: object = json.loads(row[0]) if row and row[0] else {}
    if not isinstance(loaded, dict):
        return None
    scores = cast(dict[str, object], loaded)
    for question, why in _SCORED:
        score: object = scores.get(question)
        if isinstance(score, int | float) and score >= sure:
            return why
    return None


def _on_item(database: sqlite3.Connection, card_id: str) -> Never | None:
    task_id = card_id if execution_cards.find(database, card_id) else None
    if task_id is None and (task := action_reviews.task_for(database, card_id)) is not None:
        task_id = task.id
    owner = execution_cards.owning_card(database, task_id) if task_id else None
    card = execution_cards.find(database, owner) if owner else None
    item = open_items.get(database, card.open_item_id) if card and card.open_item_id else None
    if item is None:
        return None
    if item.deadline is not None:
        return "deadline"
    opened_by = tasks.find(database, item.origin_task_id) if item.origin_task_id else None
    if opened_by is None:
        return None
    root = tasks.root(database, opened_by)
    asked = execution_cards.origin(database, root.id).origin == "user_request"
    return "watched" if asked else None
