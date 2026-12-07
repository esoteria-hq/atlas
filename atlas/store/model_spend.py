"""What Atlas spent on Esoteria's model key, which the builder reads as root
(docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md)."""

import sqlite3

from atlas.store import allowances


def spent_since(connection: sqlite3.Connection, since: float) -> float:
    """In dollars: every model call recorded and every picture made (at what it cost or, not yet
    settled, at what it holds); a paid lookup's hold isn't model spend."""
    (spent,) = connection.execute(
        "SELECT (SELECT COALESCE(SUM(cost_usd), 0) FROM usage WHERE created_at >= ?)"
        " + (SELECT COALESCE(SUM(COALESCE(actual_usd, amount)), 0) FROM call_allowances"
        " WHERE kind = ? AND created_at >= ?)",
        (since, allowances.IMAGE, since),
    ).fetchone()
    return float(spent)
