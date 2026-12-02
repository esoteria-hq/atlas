"""What Atlas spent on Esoteria's model key: an invited guest's spend against their Free week's
Model allowance, which the builder reads as root
(docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md)."""

import sqlite3

from atlas.store import allowances


def spent_since(connection: sqlite3.Connection, since: float) -> float:
    """What Atlas spent on Esoteria's key from `since` on, in dollars: every model call recorded
    (`usage`), and every picture made (its hold, `allowances.IMAGE`, at what it cost or, not yet
    settled, at what it holds). A paid lookup's hold (`paid_tool`) isn't model spend, and the
    Atlas balance's lookups are its own ledger's (`atlas_balance`), which limits them."""
    (spent,) = connection.execute(
        "SELECT (SELECT COALESCE(SUM(cost_usd), 0) FROM usage WHERE created_at >= ?)"
        " + (SELECT COALESCE(SUM(COALESCE(actual_usd, amount)), 0) FROM call_allowances"
        " WHERE kind = ? AND created_at >= ?)",
        (since, allowances.IMAGE, since),
    ).fetchone()
    return float(spent)
