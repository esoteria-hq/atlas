"""What each approval card is worth: Atlas's figure, kept as it was worked out when the card was
proposed, and the user's own figure for it, kept beside it."""

import sqlite3
from collections.abc import Sequence
from datetime import UTC
from typing import cast

from atlas.store.db import transaction
from atlas.store.worth import SaidBy, Worth, book_named

_COLUMNS = "card_id, said_by, deal_id, amount_cents, currency, book, basis, how, source"


def shown_figure_condition(row: str) -> str:
    """The SQL test that `row`, a card_worth row's name in a query, is its card's one figure as it
    reads: the user's when they gave one, else Atlas's."""
    return (
        f"({row}.said_by = 'rep' OR NOT EXISTS (SELECT 1 FROM card_worth said"
        f" WHERE said.card_id = {row}.card_id AND said.said_by = 'rep'))"
    )


def keep(database: sqlite3.Connection, card_id: str, worth: Worth, *, now: float) -> None:
    """Keep `worth` as the card's, by whoever `worth.by` says, in place of theirs kept before."""
    with transaction(database):
        database.execute(
            f"INSERT OR REPLACE INTO card_worth ({_COLUMNS}, set_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                card_id,
                worth.by,
                worth.deal_id,
                worth.amount_cents,
                worth.currency,
                worth.book,
                worth.basis,
                worth.how,
                worth.source,
                now,
            ),
        )


def keep_deal_change(database: sqlite3.Connection, deal_id: str, change: str, said: str) -> None:
    """`change` put a figure the user gave a card on the deal's page, saying `said`."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO card_deal_changes (deal_id, change, said) VALUES (?, ?, ?)",
            (deal_id, change, said),
        )


def deal_changes(database: sqlite3.Connection, deal_id: str) -> list[tuple[str, str]]:
    """Each change the user's figures on cards made on the deal's page and what it said, newest
    first."""
    rows = database.execute(
        "SELECT change, said FROM card_deal_changes WHERE deal_id = ? ORDER BY rowid DESC",
        (deal_id,),
    )
    return [(str(change), str(said)) for change, said in rows]


def drop_deal_changes(database: sqlite3.Connection, changes: Sequence[str]) -> None:
    """These changes are undone already: no forget undoes them again."""
    with transaction(database):
        database.executemany(
            "DELETE FROM card_deal_changes WHERE change = ?", [(change,) for change in changes]
        )


def drop_deals_changes(database: sqlite3.Connection, deal_id: str) -> None:
    with transaction(database):
        database.execute("DELETE FROM card_deal_changes WHERE deal_id = ?", (deal_id,))


def users_figure(database: sqlite3.Connection, card_id: str) -> Worth | None:
    """The user's own figure for the card, if they gave one."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM card_worth WHERE card_id = ? AND said_by = 'rep'", (card_id,)
    ).fetchone()
    return None if row is None else _worth(row)[1]


def users_figures(
    database: sqlite3.Connection, deal_id: str, *, waiting: bool
) -> list[tuple[str, Worth]]:
    """The figures the user gave the deal's waiting cards (`waiting`), or its decided ones, by
    card, the newest first."""
    rows = database.execute(
        f"SELECT {', '.join(f'w.{column}' for column in _COLUMNS.split(', '))} FROM card_worth w"
        " JOIN approvals a ON a.id = w.card_id"
        " WHERE w.said_by = 'rep' AND w.deal_id = ? AND (a.status = 'pending') = ?"
        " ORDER BY w.set_at DESC, w.rowid DESC",
        (deal_id, waiting),
    ).fetchall()
    return [_worth(row) for row in rows]


def forget_reps(database: sqlite3.Connection, card_id: str) -> None:
    """Forget the user's own figure for the card: Atlas's, if it kept one, is the card's again."""
    with transaction(database):
        database.execute("DELETE FROM card_worth WHERE card_id = ? AND said_by = 'rep'", (card_id,))


def said_on(database: sqlite3.Connection, deal_id: str, amount_cents: int) -> list[str]:
    rows = database.execute(
        "SELECT card_id FROM card_worth WHERE said_by = 'rep' AND deal_id = ? AND amount_cents = ?"
        " ORDER BY card_id",
        (deal_id, amount_cents),
    )
    return [row[0] for row in rows]


def atlas_figure(database: sqlite3.Connection, card_id: str) -> Worth | None:
    """Atlas's own figure for the card, whatever the user said."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM card_worth WHERE card_id = ? AND said_by = 'atlas'", (card_id,)
    ).fetchone()
    return None if row is None else _worth(row)[1]


def worth_of_cards(database: sqlite3.Connection, card_ids: list[str]) -> dict[str, Worth]:
    """The worth of each of these cards that has one, by card id: the user's figure where they
    gave one, else Atlas's."""
    placeholders = ", ".join("?" for _ in card_ids)
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM card_worth w WHERE card_id IN ({placeholders})"
        f" AND {shown_figure_condition('w')}",
        card_ids,
    ).fetchall()
    return dict(_worth(row) for row in rows)


def worth_of_work(database: sqlite3.Connection, task_id: str) -> Worth | None:
    """What an Atlas card's work is worth, from the Rolodex, never the model: the open deal the
    first approval card it prepared reaches, else the largest open deal of someone it is about;
    None when it reaches no open deal."""
    from atlas import config
    from atlas.store import app_items, execution_cards, worth

    reviews = execution_cards.reviews(database, task_id)
    shown = worth_of_cards(database, reviews)
    for card_id in reviews:
        if (found := shown.get(card_id)) is not None and found.deal_id is not None:
            return found
    item = app_items.of_card(database, task_id)
    reached = list(item.people) if item else _on_the_meeting(database, task_id)
    if not reached:
        return None
    people = worth.people_reached(reached)
    return worth.worth_of_people(people, zone=config.rep_timezone() or UTC)


def _on_the_meeting(database: sqlite3.Connection, task_id: str) -> list[str]:
    from atlas.store import meetings

    row = database.execute(
        "SELECT meeting_id FROM briefs WHERE task_id=? AND meeting_id IS NOT NULL", (task_id,)
    ).fetchone()
    snapshot = meetings.meeting(database, row[0]) if row else None
    attendees: object = snapshot.get("attendees") if snapshot else None
    if not isinstance(attendees, list):
        return []
    return [a for a in cast(list[object], attendees) if isinstance(a, str)]


def _worth(row: tuple[object, ...]) -> tuple[str, Worth]:
    card_id, said_by, deal_id, cents, currency, book, basis, how, source = row
    return str(card_id), Worth(
        deal_id=None if deal_id is None else str(deal_id),
        amount_cents=int(str(cents)),
        currency=str(currency),
        book=book_named(book) or "grow",
        basis=str(basis),
        how=str(how),
        source=None if source is None else str(source),
        by=_said_by(str(said_by)),
    )


def _said_by(said_by: str) -> SaidBy:
    return "rep" if said_by == "rep" else "atlas"
