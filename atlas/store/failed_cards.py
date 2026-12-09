"""A card whose yes failed with nothing gone stays in front of the user as a stuck card until they
Try again or Dismiss it."""

import sqlite3

from atlas.store import card_dismissals
from atlas.store.approvals import Card, DecidedBy, find_card, find_cards
from atlas.store.db import transaction

_SHOWN = (
    "status = 'failed'"
    " AND id NOT IN (SELECT card_id FROM failed_card_dismissals)"
    " AND NOT (kind = 'finance.buy' AND json_extract(payload, '$.provider') = 'link')"
    " AND COALESCE(json_extract(outcome, '$.take_over'), 0) = 0"
    " AND COALESCE(json_extract(outcome, '$.credits_spent'), 0) = 0"
)


def stuck(database: sqlite3.Connection, card_ids: list[str]) -> set[str]:
    """Those of `card_ids` that failed and are still in front of the user."""
    if not card_ids:
        return set()
    marks = ",".join("?" for _ in card_ids)
    rows = database.execute(
        f"SELECT id FROM approvals WHERE id IN ({marks}) AND {_SHOWN}", card_ids
    ).fetchall()
    return {str(row[0]) for row in rows}


def waiting(database: sqlite3.Connection) -> list[Card]:
    """Every failed card still in front of the user, newest first."""
    rows = database.execute(
        f"SELECT id FROM approvals WHERE {_SHOWN} ORDER BY created_at DESC, rowid DESC"
    ).fetchall()
    return find_cards(database, [str(row[0]) for row in rows])


def dismiss(database: sqlite3.Connection, card_id: str, now: float) -> Card | None:
    """The user is done with the failed card; None, changing nothing, when it isn't one."""
    with transaction(database):
        changed = database.execute(
            "INSERT INTO failed_card_dismissals(card_id, dismissed_at) "
            f"SELECT id, ? FROM approvals WHERE id = ? AND {_SHOWN}",
            (now, card_id),
        ).rowcount
        gone = find_card(database, card_id) if changed else None
        if gone is not None:
            heading = gone.heading or gone.summary
            card_dismissals.record(database, card_id, "approval", heading, now=now)
    return gone


def undismiss(database: sqlite3.Connection, card_id: str) -> Card | None:
    """Bring a dismissed failed card back in front of the user; None when it isn't dismissed."""
    with transaction(database):
        changed = database.execute(
            "DELETE FROM failed_card_dismissals WHERE card_id = ?",
            (card_id,),
        ).rowcount
        if not changed:
            return None
        card_dismissals.forget(database, card_id)
    return find_card(database, card_id)


def try_again(
    database: sqlite3.Connection,
    card_id: str,
    *,
    now: float,
    by: DecidedBy,
    expected_revision: int | None = None,
) -> Card | None:
    """The failed card goes again exactly as approved. None, changing nothing, when it isn't a
    failed card in front of the user."""
    return _again(
        database,
        card_id,
        "decided_at = ?, decided_by = ?,"
        " decided_lit = CASE WHEN ? = 'spoken' THEN decided_lit ELSE NULL END,",
        (now, by, by),
        expected_revision,
    )


def atlas_tries_again(database: sqlite3.Connection, card_id: str) -> Card | None:
    """Atlas's own one try of a failed card, the user's yes kept as they gave it. None, changing
    nothing, when it isn't a failed card in front of the user."""
    return _again(database, card_id, "", (), None)


def _again(
    database: sqlite3.Connection,
    card_id: str,
    decided: str,
    decided_args: tuple[object, ...],
    expected_revision: int | None,
) -> Card | None:
    with transaction(database):
        changed = database.execute(
            f"UPDATE approvals SET status = 'sending', {decided}"
            " problem = NULL, result_id = NULL, result_link = NULL, outcome = NULL,"
            f" reported_at = NULL, reported_in = NULL WHERE id = ? AND {_SHOWN}"
            " AND (? IS NULL OR content_revision = ?)",
            (*decided_args, card_id, expected_revision, expected_revision),
        ).rowcount
    return find_card(database, card_id) if changed else None
