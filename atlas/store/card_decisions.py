"""Accepted card decisions, committed with admission and recoverable by client identity."""

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Decision:
    card_id: str
    request: str
    problem: str | None


def find(database: sqlite3.Connection, decision_id: str) -> Decision | None:
    row = database.execute(
        "SELECT card_id,request,problem FROM approval_decisions WHERE id=?", (decision_id,)
    ).fetchone()
    return Decision(*row) if row else None


def on_card(database: sqlite3.Connection, card_id: str) -> list[Decision]:
    """Every decision accepted on the card, under whichever identity."""
    rows = database.execute(
        "SELECT card_id,request,problem FROM approval_decisions WHERE card_id=?", (card_id,)
    ).fetchall()
    return [Decision(*row) for row in rows]


def record(
    database: sqlite3.Connection, decision_id: str, card_id: str, request: str, *, now: float
) -> None:
    """Record inside the admission transaction, so a rollback leaves no receipt."""
    database.execute(
        "INSERT INTO approval_decisions(id,card_id,request,accepted_at) VALUES(?,?,?,?)",
        (decision_id, card_id, request, now),
    )


def refuse(database: sqlite3.Connection, decision_id: str, problem: str) -> None:
    """Retain a handover failure as the outcome of its accepted operation identity."""
    database.execute("UPDATE approval_decisions SET problem=? WHERE id=?", (problem, decision_id))
