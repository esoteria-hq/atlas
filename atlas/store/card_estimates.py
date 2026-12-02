"""Atlas's own estimate of what an Atlas card's work is worth when no open deal is behind it, read
as a deal's figure is: "$40,000 Grow · Wingtip's 40-seat plan · Atlas's estimate", How? opening its
arithmetic and where the numbers came from (GLOSSARY: Worth). It is kept apart from `card_worth`,
so it never counts toward the Month line or What Atlas did's totals."""

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Estimate:
    # Whole cents (or the currency's minor unit) and its ISO 4217 code, such as USD.
    amount_cents: int
    currency: str
    # What the figure is for, in a few words: "Wingtip's 40-seat plan".
    basis: str
    # How it was worked out, in plain arithmetic: "40 seats × $1,000 a year".
    how: str
    # Where the numbers came from: "Wingtip's careers page, 40 sales roles posted this week".
    source: str


def keep(database: sqlite3.Connection, task_id: str, estimate: Estimate | None) -> None:
    """The card's estimate is `estimate` from now on; None takes Atlas's estimate off it. `reason`
    keeps the arithmetic too, for an older release that reads only it."""
    if estimate is None:
        database.execute("DELETE FROM card_estimates WHERE task_id=?", (task_id,))
        return
    database.execute(
        "INSERT INTO card_estimates(task_id,amount_cents,currency,reason,basis,how,source) "
        "VALUES(?,?,?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET "
        "amount_cents=excluded.amount_cents,currency=excluded.currency,reason=excluded.reason,"
        "basis=excluded.basis,how=excluded.how,source=excluded.source",
        (
            task_id,
            estimate.amount_cents,
            estimate.currency,
            estimate.how,
            estimate.basis,
            estimate.how,
            estimate.source,
        ),
    )


def find(database: sqlite3.Connection, task_id: str) -> Estimate | None:
    row = database.execute(
        "SELECT amount_cents,currency,basis,how,source FROM card_estimates WHERE task_id=?",
        (task_id,),
    ).fetchone()
    return (
        Estimate(int(row[0]), str(row[1]), str(row[2]), str(row[3]), str(row[4])) if row else None
    )
