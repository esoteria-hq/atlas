"""The cards the user dismissed, which What Atlas did lists, each with
Bring back: an Atlas card, or an approval card dismissed on its own. An approval card a result's
Dismiss took with it is kept against that result and comes back with it. An Atlas card Atlas
withdrew itself (its ask already done or no longer applying) keeps Atlas's reason."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step

type DismissedCardKind = Literal["atlas", "approval"]
type DismissReason = Literal["not_useful", "already_handled", "wrong_time", "stop_bringing"]


@dataclass(frozen=True)
class Dismissal:
    card_id: str
    card: DismissedCardKind
    heading: str
    dismissed_at: float
    withdrawn_reason: str | None = None


def record(
    database: sqlite3.Connection,
    card_id: str,
    card: DismissedCardKind,
    heading: str,
    *,
    now: float,
    with_card: str | None = None,
    withdrawn_reason: str | None = None,
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO card_dismissals(card_id,card,heading,dismissed_at,with_card,"
            "withdrawn_reason) VALUES(?,?,?,?,?,?) ON CONFLICT(card_id) DO UPDATE SET "
            "heading=excluded.heading,dismissed_at=excluded.dismissed_at,"
            "with_card=excluded.with_card,withdrawn_reason=excluded.withdrawn_reason,reason=NULL",
            (card_id, card, heading, now, with_card, withdrawn_reason),
        )


_FAILED_OFF = "a.status='failed' AND a.id IN (SELECT card_id FROM failed_card_dismissals)"
_CURRENT = (
    "SELECT d.card_id,d.card,d.heading,d.dismissed_at,d.withdrawn_reason "
    "FROM card_dismissals d "
    "LEFT JOIN execution_attention e ON d.card='atlas' AND e.task_id=d.card_id "
    "LEFT JOIN approvals a ON d.card='approval' AND a.id=d.card_id "
    f"WHERE (e.declined=1 OR a.status='dismissed' OR ({_FAILED_OFF}))"
)


def listed(database: sqlite3.Connection) -> list[Dismissal]:
    """Newest first; a failed card, which Bring back can't make wait again, is left out."""
    rows = database.execute(
        f"{_CURRENT} AND d.with_card IS NULL AND a.status IS NOT 'failed' "
        "ORDER BY d.dismissed_at DESC,d.card_id"
    ).fetchall()
    return [Dismissal(*row) for row in rows]


def find(database: sqlite3.Connection, card_id: str) -> Dismissal | None:
    """None for a card that isn't still dismissed."""
    row = database.execute(f"{_CURRENT} AND d.card_id=?", (card_id,)).fetchone()
    return Dismissal(*row) if row else None


def give_reason(database: sqlite3.Connection, card_id: str, reason: DismissReason) -> None:
    """A later reason replaces an earlier one. The caller has checked the user dismissed it."""
    with transaction(database):
        database.execute("UPDATE card_dismissals SET reason=? WHERE card_id=?", (reason, card_id))


def reason_of(database: sqlite3.Connection, card_id: str) -> DismissReason | None:
    """None when the user gave none, Atlas withdrew the card, or it isn't dismissed."""
    row = database.execute(
        "SELECT reason FROM card_dismissals WHERE card_id=?", (card_id,)
    ).fetchone()
    return _reason(row[0]) if row and row[0] else None


def _reason(value: str) -> DismissReason:
    match value:
        case "not_useful" | "already_handled" | "wrong_time" | "stop_bringing":
            return value
        case _:
            raise ValueError(f"Not a reason on a dismiss: {value!r}")


def taken_with(database: sqlite3.Connection, card_id: str) -> list[str]:
    return [
        row[0]
        for row in database.execute(
            "SELECT card_id FROM card_dismissals WHERE with_card=? ORDER BY dismissed_at",
            (card_id,),
        )
    ]


def forget(database: sqlite3.Connection, card_id: str) -> None:
    with transaction(database):
        database.execute("DELETE FROM card_dismissals WHERE card_id=?", (card_id,))


def forget_gone(database: sqlite3.Connection) -> None:
    """Run after the sessions whose cards went with them are forgotten."""
    with transaction(database):
        database.execute(
            "DELETE FROM card_dismissals WHERE (card='approval' AND card_id NOT IN "
            "(SELECT id FROM approvals)) OR (card='atlas' AND card_id NOT IN "
            "(SELECT task_id FROM execution_cards))"
        )


FORGETTING = (
    Step(
        "dismissed cards",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_gone(forgetting.database),
    ),
)
