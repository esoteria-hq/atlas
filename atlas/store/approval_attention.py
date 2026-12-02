"""An approval card the rep set aside with Not now (GLOSSARY: Card attention): off Approvals and
Home until the morning `execution_attention.next_morning` names, then back as it was, as an Atlas
card is. Setting it aside never decides it: it still waits for the rep's yes."""

import sqlite3

from atlas.store import action_reviews, execution_cards, failed_cards, notifications
from atlas.store.db import transaction


def _waits(database: sqlite3.Connection, card_id: str) -> bool:
    """Whether the card still waits for the user: pending, or stuck after its yes failed with
    nothing gone (`failed_cards`), which Home and Needs you set aside alike."""
    row = database.execute("SELECT status FROM approvals WHERE id=?", (card_id,)).fetchone()
    if row is None:
        return False
    return row[0] == "pending" or bool(failed_cards.stuck(database, [card_id]))


def set_aside(database: sqlite3.Connection, card_id: str, until: float) -> None:
    """Set the waiting (or stuck) card aside until `until`; the notification its work left for it
    is settled. ValueError when it no longer waits."""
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
    """The card the user set aside waits for them again at once, as it was, and comes in front of
    them now, as at its morning (`wake`). ValueError when it no longer waits."""
    if not _waits(database, card_id):
        raise ValueError("This card no longer waits for you.")
    with transaction(database):
        if database.execute("DELETE FROM approval_attention WHERE card_id=?", (card_id,)).rowcount:
            _came_again(database, card_id, now)


def owners_aside(database: sqlite3.Connection) -> set[str]:
    """The Atlas cards owning the work of approval cards set aside, their morning come or not: the
    user chose Not now, so what such a card waits on doesn't end until it is back (`wake`,
    `back_now`), its day starting again then (`card_expiry.expire_due`)."""
    owners: set[str] = set()
    for (card_id,) in database.execute("SELECT card_id FROM approval_attention").fetchall():
        if (task := action_reviews.task_for(database, card_id)) and (
            owner := execution_cards.owning_card(database, task.id)
        ):
            owners.add(owner)
    return owners


def until(database: sqlite3.Connection, card_ids: list[str]) -> dict[str, float]:
    """When each of these cards set aside comes back; a card not set aside is absent."""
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
    """The cards whose morning came are back, as they were: they tell the user nothing new. Each
    came in front of the user now, so the Atlas card owning its work starts its day again, as an
    Atlas card back from Not now does (`execution_attention.wake`): what it waits on ends at the
    end of this day (`card_expiry`), not of the day it was set aside in. Their ids, for the caller
    to show them again."""
    rows = database.execute(
        "SELECT card_id FROM approval_attention WHERE until_at<=?", (now,)
    ).fetchall()
    with transaction(database):
        for (card_id,) in rows:
            database.execute("DELETE FROM approval_attention WHERE card_id=?", (card_id,))
            _came_again(database, card_id, now)
    return [row[0] for row in rows]


def _came_again(database: sqlite3.Connection, card_id: str, now: float) -> None:
    """The approval card is back in front of the user now, so the Atlas card owning its work
    starts its day again."""
    if (task := action_reviews.task_for(database, card_id)) and (
        owner := execution_cards.owning_card(database, task.id)
    ):
        database.execute("UPDATE execution_cards SET shown_at=? WHERE task_id=?", (now, owner))
