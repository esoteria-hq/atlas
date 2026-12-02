"""A card whose yes failed with nothing gone (`failed`, never `unknown`) stays in front of the rep
as a stuck card until they Try again, which runs the same approved action once more, or Dismiss it
(`.scratch/card-system/spec.md` decision 1: never silent). Dismiss leaves the card `failed`, so
What Atlas did still says it didn't go; it is kept in `failed_card_dismissals`. A send its lost
connection turned back never fails: it waits again (`returned_cards`). A card of Atlas's own work
may be tried once more by Atlas itself (`atlas_tries_again`, `failed_yeses`)."""

import sqlite3

from atlas.store import card_dismissals
from atlas.store.approvals import Card, DecidedBy, find_card, find_cards
from atlas.store.db import transaction

_SHOWN = "status = 'failed' AND id NOT IN (SELECT card_id FROM failed_card_dismissals)"


def stuck(database: sqlite3.Connection, card_ids: list[str]) -> set[str]:
    """Those of `card_ids` that failed and are still in front of the rep."""
    if not card_ids:
        return set()
    marks = ",".join("?" for _ in card_ids)
    rows = database.execute(
        f"SELECT id FROM approvals WHERE id IN ({marks}) AND {_SHOWN}", card_ids
    ).fetchall()
    return {str(row[0]) for row in rows}


def waiting(database: sqlite3.Connection) -> list[Card]:
    """Every failed card still in front of the rep, newest first."""
    rows = database.execute(
        f"SELECT id FROM approvals WHERE {_SHOWN} ORDER BY created_at DESC, rowid DESC"
    ).fetchall()
    return find_cards(database, [str(row[0]) for row in rows])


def dismiss(database: sqlite3.Connection, card_id: str, now: float) -> Card | None:
    """The user is done with the failed card, its dismissal kept for the reason they may give
    (`card_dismissals`); None, changing nothing, when it isn't one."""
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


def try_again(
    database: sqlite3.Connection,
    card_id: str,
    *,
    now: float,
    by: DecidedBy,
    expected_revision: int | None = None,
) -> Card | None:
    """The failed card goes again exactly as approved: `sending`, its last outcome cleared and to
    be told to its work afresh. None, changing nothing, when it isn't a failed card in front of
    the rep."""
    return _again(
        database,
        card_id,
        "decided_at = ?, decided_by = ?,"
        " decided_lit = CASE WHEN ? = 'spoken' THEN decided_lit ELSE NULL END,",
        (now, by, by),
        expected_revision,
    )


def atlas_tries_again(database: sqlite3.Connection, card_id: str) -> Card | None:
    """Atlas's own one try of a failed card (`failed_yeses`), as Try again goes, the user's yes
    kept as they gave it: when and how they decided stay theirs. None, changing nothing, when it
    isn't a failed card in front of the user."""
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
