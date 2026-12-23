"""Which apps on the user's Mac Atlas may use:
the apps the user pressed Always allow for,
kept until they remove one in Settings, and what one request's own "Let Atlas use … on your Mac?"
card for an app says: allowed for the rest of the request, not allowed, or still waiting."""

import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

from atlas.card_kinds import CardKind
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS

MAC_APP_CARD: CardKind = "mac_app.use"

type InRequest = Literal["allowed", "not_allowed", "waiting"]


@dataclass(frozen=True)
class Grant:
    bundle_id: str
    app: str
    granted_at: float


def always_allow(
    database: sqlite3.Connection, bundle_id: str, app: str, card_id: str, *, now: float
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO mac_app_grants (bundle_id, app, card_id, granted_at) VALUES (?,?,?,?)"
            " ON CONFLICT(bundle_id) DO UPDATE SET app=excluded.app, card_id=excluded.card_id,"
            " granted_at=excluded.granted_at",
            (bundle_id, app, card_id, now),
        )
        # The worker may run after removal. Keep the original choice with the
        # approval in the same transaction, independently of the live grant.
        database.execute(
            "UPDATE approvals SET outcome=json_set(coalesce(outcome,'{}'),"
            " '$.always', json('true'))"
            " WHERE id=? AND kind=? AND status='sending' AND json_extract(payload,'$.bundle_id')=?",
            (card_id, MAC_APP_CARD, bundle_id),
        )


def always_allowed(database: sqlite3.Connection, bundle_id: str) -> bool:
    return (
        database.execute("SELECT 1 FROM mac_app_grants WHERE bundle_id=?", (bundle_id,)).fetchone()
        is not None
    )


def granted_by(database: sqlite3.Connection, card_id: str) -> bool:
    return (
        database.execute("SELECT 1 FROM mac_app_grants WHERE card_id=?", (card_id,)).fetchone()
        is not None
    )


def granted(database: sqlite3.Connection) -> list[Grant]:
    return [
        Grant(bundle_id, app, granted_at)
        for bundle_id, app, granted_at in database.execute(
            "SELECT bundle_id, app, granted_at FROM mac_app_grants ORDER BY app COLLATE NOCASE"
        )
    ]


def remove(database: sqlite3.Connection, bundle_id: str) -> bool:
    """False when `bundle_id` had no Always allow."""
    with transaction(database):
        removed = database.execute(
            "DELETE FROM mac_app_grants WHERE bundle_id=?", (bundle_id,)
        ).rowcount
    return removed > 0


def in_request(
    database: sqlite3.Connection, task_ids: Collection[str], bundle_id: str
) -> InRequest | None:
    """The latest card for `bundle_id` that `task_ids` raised; None when none did, or nobody
    answered it."""
    row = database.execute(
        "SELECT a.status, a.decided_by, json_extract(a.outcome, '$.always'), a.id"
        " FROM approvals a JOIN action_reviews r ON r.card_id=a.id"
        f" WHERE r.task_id IN ({','.join('?' * len(task_ids))}) AND a.kind=?"
        " AND json_extract(a.payload, '$.bundle_id')=?"
        " ORDER BY a.created_at DESC, a.rowid DESC LIMIT 1",
        (*task_ids, MAC_APP_CARD, bundle_id),
    ).fetchone()
    if row is None:
        return None
    status, decided_by, permanent, card = row
    if status in APPROVALS.group("in_play"):
        return "waiting"
    if status == "sent":
        # A removed permanent grant is not a second, one-request permission.
        if permanent and not granted_by(database, card):
            return "not_allowed"
        return "allowed"
    return "not_allowed" if status == "dismissed" and decided_by is not None else None
