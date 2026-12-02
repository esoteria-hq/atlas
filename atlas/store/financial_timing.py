"""Correct recognition dates with balanced append-only transfers, never new financial credit."""

import hashlib
import json
import sqlite3

from atlas.store.financial_models import Realization


def correct(
    database: sqlite3.Connection, outcome: str, event: Realization, now: float, session: str
) -> None:
    """Move a previously recognized principal between effective dates, retaining both entries."""
    original = database.execute(
        "SELECT event_id,amount_cents,effective_at,allocation,book,currency,stage FROM "
        "financial_ledger "
        "WHERE outcome_id=? AND event_id=?",
        (outcome, event.corrects_event),
    ).fetchone()
    if (
        not original
        or original[1] <= 0
        or original[6] not in {"secured", "earned", "received"}
        or event.stage != "correction"
    ):
        raise ValueError("A timing correction must identify an original positive recognition.")
    if event.amount_cents != original[1] or event.allocation != original[3]:
        raise ValueError("A timing correction preserves the original amount and portion.")
    current = database.execute(
        "SELECT effective_at FROM financial_timing WHERE outcome_id=? AND event_id=?",
        (outcome, event.corrects_event),
    ).fetchone()
    old_date = current[0] if current else original[2]
    if old_date == event.effective_at:
        raise ValueError("The timing correction must change the supported effective date.")
    inverse = "timing:" + hashlib.sha256(event.event_id.encode()).hexdigest()
    values = [(inverse, -original[1], old_date), (event.event_id, original[1], event.effective_at)]
    for identifier, amount, effective in values:
        database.execute(
            "INSERT INTO financial_ledger(outcome_id,event_id,amount_cents,effective_at,"
            "observed_at,stage,evidence,allocation,finding,book,currency,session_id) "
            "VALUES(?,?,?,?,?,'correction',?,?,?,?,?,?)",
            (
                outcome,
                identifier,
                amount,
                effective,
                now,
                json.dumps([e.model_dump() for e in event.evidence]),
                event.allocation,
                event.model_dump_json(),
                original[4],
                original[5],
                session,
            ),
        )
    database.execute(
        "INSERT INTO financial_timing VALUES(?,?,?) ON CONFLICT(outcome_id,event_id) DO UPDATE SET "
        "effective_at=excluded.effective_at",
        (outcome, event.corrects_event, event.effective_at),
    )
