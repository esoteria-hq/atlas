"""Purchase cards (`finance.buy`) as Link's answer moves them, and the job that follows them; a
Ramp purchase left paying by a restart.

A Link purchase card (its payload's `provider`, "link") is never approved in Atlas: it waits
(`pending`) while Link waits for the rep, its payload noting Link's last word (`link_status`); the
rep's Allow in Link claims it for paying (`sending`, through `approvals.start_sending`, so it is
paid at most once); Deny, expiry or Link failing settle it from `pending` at once. Each change is
one compare-and-swap.

The `link.purchases` job (a row, `202610121500_follow_link_purchases.sql`) runs every look while a
purchase waits or is being paid, and rests otherwise (its next run at `RESTING`, 9999-12-31) until
a new purchase makes it due. It follows Link's purchases alone: a Ramp purchase waits for the
rep's Approve, and is paid by the approval, not by the job.
"""

import json
import sqlite3
from typing import Literal

from atlas.store.approvals import Card, JsonObject, find_card
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS

JOB = "link.purchases"
# When a resting job would run next: never, until a purchase makes it due.
RESTING = 253402300799.0
_LINK = "kind = 'finance.buy' AND json_extract(payload, '$.provider') = 'link'"
_UNDER_WAY = f"{_LINK} AND status IN {APPROVALS.sql('in_play')}"


def purchases(database: sqlite3.Connection, status: Literal["pending", "sending"]) -> list[Card]:
    """Every Link purchase card with `status`, oldest first."""
    rows = database.execute(
        f"SELECT id FROM approvals WHERE {_LINK} AND status = ? ORDER BY created_at, rowid",
        (status,),
    ).fetchall()
    found = (find_card(database, card_id) for (card_id,) in rows)
    return [card for card in found if card is not None]


def note_payload(database: sqlite3.Connection, card_id: str, payload: JsonObject) -> Card | None:
    """The waiting card's payload as Link moved it (its `link_status`). None, changing nothing,
    when the card no longer waits."""
    return _swap(
        database,
        card_id,
        "UPDATE approvals SET payload = ? WHERE id = ? AND status = 'pending'",
        (json.dumps(payload), card_id),
    )


def settle_waiting(
    database: sqlite3.Connection,
    card_id: str,
    status: Literal["failed", "unknown"],
    *,
    problem: str,
    payload: JsonObject,
    now: float,
) -> Card | None:
    """A waiting purchase Link ended without paying (denied, expired, failed), or one Atlas can no
    longer follow. None, changing nothing, when the card no longer waits."""
    with transaction(database):
        moved = APPROVALS.move(
            database,
            card_id,
            status,
            sources=("pending",),
            sets={"problem": problem, "payload": json.dumps(payload), "decided_at": now},
        )
    return find_card(database, card_id) if moved else None


def settle_left_paying(database: sqlite3.Connection, provider: str, *, problem: str) -> None:
    """At start: `provider`'s purchases the last process was still paying may have been paid, so
    they end unknown with `problem`, never paid again."""
    with transaction(database):
        database.execute(
            "UPDATE approvals SET status = 'unknown', problem = ? WHERE kind = 'finance.buy'"
            " AND status = 'sending' AND json_extract(payload, '$.provider') = ?",
            (problem, provider),
        )


def keep_picture(database: sqlite3.Connection, card_id: str, picture: str) -> None:
    """The picture (a JPEG, base64) of the page the purchase ended on, read with
    `card_picture`."""
    with transaction(database):
        database.execute("UPDATE approvals SET picture = ? WHERE id = ?", (picture, card_id))


def rest_while_idle(database: sqlite3.Connection) -> None:
    """Let the job rest when no purchase waits or is being paid; a purchase made meanwhile keeps
    it due, as this is one statement."""
    with transaction(database):
        database.execute(
            f"UPDATE jobs SET next_run_at = ? WHERE id = ?"
            f" AND NOT EXISTS (SELECT 1 FROM approvals WHERE {_UNDER_WAY})",
            (RESTING, JOB),
        )


def wake_if_under_way(database: sqlite3.Connection, *, now: float) -> None:
    """Make the job due now when a purchase waits or is being paid (at start, after a rest)."""
    with transaction(database):
        database.execute(
            f"UPDATE jobs SET next_run_at = MIN(next_run_at, ?) WHERE id = ?"
            f" AND EXISTS (SELECT 1 FROM approvals WHERE {_UNDER_WAY})",
            (now, JOB),
        )


def _swap(
    database: sqlite3.Connection, card_id: str, statement: str, values: tuple[object, ...]
) -> Card | None:
    with transaction(database):
        changed = database.execute(statement, values).rowcount
    return find_card(database, card_id) if changed else None
