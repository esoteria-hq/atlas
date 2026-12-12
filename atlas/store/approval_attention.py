"""An approval card the user set aside with Not now: off Approvals and
Home until the morning `execution_attention.next_morning` names, then back as it was, as an Atlas
card is. Setting it aside never decides it: it still waits for the rep's yes."""

import sqlite3

from atlas.store import action_reviews, execution_cards, failed_cards, notifications
from atlas.store.db import transaction


def _waits(database: sqlite3.Connection, card_id: str) -> bool:
    row = database.execute("SELECT status FROM approvals WHERE id=?", (card_id,)).fetchone()
    if row is None:
        return False
    return row[0] == "pending" or bool(failed_cards.stuck(database, [card_id]))


def set_aside(database: sqlite3.Connection, card_id: str, until: float) -> None:
    """Settles the notification its work left for it. Raises ValueError when it no longer waits."""
    if not _waits(database, card_id):
        raise ValueError("This card no longer waits for you.")
    with transaction(database):
        database.execute(
            "INSERT INTO approval_attention(card_id,until_at) VALUES(?,?) "
            "ON CONFLICT(card_id) DO UPDATE SET until_at=excluded.until_at",
            (card_id, until),
        )
        if task := action_reviews.task_for(database, card_id):
            owner = execution_cards.owning_card(database, task.id)
            notifications.settle(database, [task.id, owner or task.id])


def back_now(database: sqlite3.Connection, card_id: str, now: float) -> None:
    """Raises ValueError when it no longer waits."""
    if not _waits(database, card_id):
        raise ValueError("This card no longer waits for you.")
    with transaction(database):
        if database.execute("DELETE FROM approval_attention WHERE card_id=?", (card_id,)).rowcount:
            _came_again(database, card_id, now)


def owners_aside(database: sqlite3.Connection) -> set[str]:
    owners: set[str] = set()
    for (card_id,) in database.execute("SELECT card_id FROM approval_attention").fetchall():
        if (task := action_reviews.task_for(database, card_id)) and (
            owner := execution_cards.owning_card(database, task.id)
        ):
            owners.add(owner)
    return owners


def until(database: sqlite3.Connection, card_ids: list[str]) -> dict[str, float]:
    """A card not set aside is absent."""
    if not card_ids:
        return {}
    marks = ",".join("?" for _ in card_ids)
    return {
        row[0]: float(row[1])
        for row in database.execute(
            f"SELECT card_id,until_at FROM approval_attention WHERE card_id IN ({marks})",
            card_ids,
        )
    }


def wake(database: sqlite3.Connection, now: float) -> list[str]:
    """Brings back the cards whose morning came, starting their owning Atlas card's day again;
    returns their ids."""
    rows = database.execute(
        "SELECT card_id FROM approval_attention WHERE until_at<=?", (now,)
    ).fetchall()
    if not rows:
        return []
    with transaction(database):
        for (card_id,) in rows:
            database.execute("DELETE FROM approval_attention WHERE card_id=?", (card_id,))
            _came_again(database, card_id, now)
    return [row[0] for row in rows]


def _came_again(database: sqlite3.Connection, card_id: str, now: float) -> None:
    if (task := action_reviews.task_for(database, card_id)) and (
        owner := execution_cards.owning_card(database, task.id)
    ):
        database.execute("UPDATE execution_cards SET shown_at=? WHERE task_id=?", (now, owner))
