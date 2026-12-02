"""A card's own moment (.scratch/card-lifecycle/spec.md, "A card's end time"): the run that makes
a card of Atlas's own work may say it is useful only until then, with why ("before Kush's 3 pm
call"). Kept as given; `card_expiry` ends the card at the earliest of it, its Open item's deadline
and the end of the user's working day, so it can only make a card leave sooner."""

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Moment:
    at: float
    why: str


def keep(database: sqlite3.Connection, task_id: str, at: float | None, why: str = "") -> None:
    """The card is useful until `at` from now on, for `why`; None takes its moment off, as a card
    written again without one has none."""
    if at is None:
        database.execute("DELETE FROM card_useful_until WHERE task_id=?", (task_id,))
        return
    database.execute(
        "INSERT INTO card_useful_until(task_id,useful_until,why) VALUES(?,?,?) "
        "ON CONFLICT(task_id) DO UPDATE SET useful_until=excluded.useful_until,why=excluded.why",
        (task_id, at, why),
    )


def find(database: sqlite3.Connection, task_id: str) -> Moment | None:
    row = database.execute(
        "SELECT useful_until,why FROM card_useful_until WHERE task_id=?", (task_id,)
    ).fetchone()
    return Moment(float(row[0]), str(row[1])) if row else None


def until(database: sqlite3.Connection, task_id: str) -> float | None:
    """When the card stops being useful by its own word; None when it set no moment."""
    moment = find(database, task_id)
    return moment.at if moment else None
