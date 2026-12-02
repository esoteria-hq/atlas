"""The work no lesson may apply to (.scratch/proactivity-lessons/spec.md: a lesson is never about a
buyer, money, a deadline, or something the user asked Atlas to watch), read from what the store
keeps: the cards of the Cards log, for the Lessons review's code to refuse an edit citing one
(`lesson_rules.judged`), and the work of an Atlas card, which never comes quietly however a lesson
or the Quiet level reads (`of_work`, `card_arrival`). The model is told the same, and wrote
"Draft replies to dana@northwind.io: keep bringing them quietly" anyway (live 2026-11-19), so code
checks it:

- the Decision model was sure the change that started the card's work is a buyer's, about money,
  or one the user asked to be told of (its score at least `sure`, the bar a yes must reach to lift
  a stop, `config.DecisionModel.sure`);
- the card's Open item has a deadline;
- or the user's own work opened that Open item: they asked Atlas to watch it."""

import json
import sqlite3
from collections.abc import Sequence
from typing import cast

from atlas.store import action_reviews, execution_cards, open_items, tasks, wake_up_rows
from atlas.store.cards_log import Line
from atlas.store.lesson_rules import Never

# The Decision model's yes questions that mark a change no lesson may rest on, in the order read.
_SCORED: tuple[tuple[str, Never], ...] = (
    ("buyer", "buyer"),
    ("money", "money"),
    ("asked_to_watch", "watched"),
)


def never(database: sqlite3.Connection, lines: Sequence[Line], *, sure: float) -> dict[str, Never]:
    """Each card of `lines` no lesson may rest on, by its id, with why."""
    found: dict[str, Never] = {}
    for line in lines:
        if line.card_id is None:
            continue
        why = _scored(database, line.started.row_id, sure) or _on_item(database, line.card_id)
        if why is not None:
            found[line.card_id] = why
    return found


def of_work(database: sqlite3.Connection, card_id: str, *, sure: float) -> Never | None:
    """Why no lesson may apply to the work of the Atlas card `card_id`, as `never` reads a line of
    it: the change that started it (the row its card names, else the first one admitted, as the
    Cards log finds it) and its Open item. None for marginal work."""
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
    """Why the card's Open item keeps it from any lesson: a deadline, or the user's own work
    opened it."""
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
