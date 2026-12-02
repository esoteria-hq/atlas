"""Durable spoken counts, single-use challenges and the run that proposed a Compose card."""

import secrets
import sqlite3
from dataclasses import dataclass

from atlas.card_kinds import CardKind
from atlas.store.approvals import Card, LitBy


@dataclass(frozen=True)
class Challenge:
    id: str
    expires_at: float


def counts(database: sqlite3.Connection) -> dict[CardKind, int]:
    """Accepted confirmations per action kind in this profile, saturated at three."""
    return dict(database.execute("SELECT kind, confirmed FROM spoken_approval_counts"))


def drafted_in_latest_run(database: sqlite3.Connection, card: Card) -> bool:
    row = database.execute(
        "SELECT r.id FROM runs r JOIN sessions s ON s.id = r.session_id"
        " WHERE s.id = ? AND s.source = 'compose'"
        " ORDER BY r.started_at DESC, r.rowid DESC LIMIT 1",
        (card.session_id,),
    ).fetchone()
    return bool(row and card.proposed_run_id and row[0] == card.proposed_run_id)


def challenge(
    database: sqlite3.Connection, card: Card, effect: str, lit: LitBy, *, now: float
) -> Challenge:
    """Issue or reuse a live question for this exact review, without extending its deadline.

    The caller owns the transaction and must commit a returned challenge before refusing.
    """
    row = database.execute(
        "SELECT id, expires_at FROM spoken_approval_confirms WHERE card_id = ?"
        " AND content_revision = ? AND effect = ? AND lit = ? AND used_at IS NULL"
        " AND expires_at > ? ORDER BY expires_at, rowid LIMIT 1",
        (card.id, card.content_revision, effect, lit, now),
    ).fetchone()
    if row:
        return Challenge(*row)
    asked = Challenge(secrets.token_urlsafe(32), now + 30)
    database.execute(
        "INSERT INTO spoken_approval_confirms"
        " (id, card_id, content_revision, effect, lit, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
        (asked.id, card.id, card.content_revision, effect, lit, asked.expires_at),
    )
    return asked


def consume(
    database: sqlite3.Connection,
    confirm_id: str,
    card: Card,
    effect: str,
    lit: LitBy,
    *,
    now: float,
) -> bool:
    """Consume an exact live review once, inside its ordinary decision's transaction."""
    return (
        database.execute(
            "UPDATE spoken_approval_confirms SET used_at = ? WHERE id = ? AND card_id = ?"
            " AND content_revision = ? AND effect = ? AND lit = ? AND expires_at > ?"
            " AND used_at IS NULL",
            (now, confirm_id, card.id, card.content_revision, effect, lit, now),
        ).rowcount
        == 1
    )


def accepted(database: sqlite3.Connection, card: Card, lit: LitBy, *, confirmed: bool) -> None:
    """Record provenance and, on a confirmed yes, its count with the card decision."""
    database.execute("UPDATE approvals SET decided_lit = ? WHERE id = ?", (lit, card.id))
    if confirmed:
        database.execute(
            "INSERT INTO spoken_approval_counts (kind, confirmed) VALUES (?, 1)"
            " ON CONFLICT(kind) DO UPDATE SET confirmed = min(3, confirmed + 1)",
            (card.kind,),
        )
