"""The rep's Atlas balance: a per-Profile ledger of dated entries in exact integer millionths of a
dollar (docs/adr/2026-10-15-stackless-work-is-paid-from-an-atlas-balance-at-supplier-cost.md).

A grant adds to the balance (every Profile starts with the $1,000.00 testing grant). A hold sets a
Sales quote's maximum aside, rounded up to the cent. A charge is what one provider call cost,
exactly, inside its quote's maximum, naming the provider and the provider's own reference. Settling
the quote rounds its charges' sum once to the nearest cent, half up, and releases the rest of the
hold. So the balance only ever moves in whole cents: available = grants − charges − open holds,
which is grants − holds + releases. Atlas's own cost records (`call_allowances`,
`research_charges`) are separate and never move it."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store.db import transaction

type EntryKind = Literal["grant", "hold", "charge", "release"]

# Millionths of a dollar in a cent.
CENT = 10_000


class BalanceShort(Exception):
    """The available balance doesn't cover the hold; nothing was set aside."""


class NotCovered(Exception):
    """The quote has no open hold (none, or already settled), or the charge would pass its
    maximum."""


@dataclass(frozen=True)
class Entry:
    id: str
    kind: EntryKind
    # Millionths of a dollar, never negative: the kind says which way it moves the balance.
    amount: int
    # Unix seconds, on the engine's clock (the testing grant: when its migration ran).
    at: float
    # The Sales quote it belongs to; None only for a grant.
    quote_id: str | None
    # A charge's provider and the provider's own reference; None for every other kind.
    provider: str | None
    provider_reference: str | None


@dataclass(frozen=True)
class Balance:
    """What is available to spend, what open holds set aside, and every entry, the newest
    written first."""

    available: int
    held: int
    entries: list[Entry]


def read(database: sqlite3.Connection) -> Balance:
    """The balance as it stands, in one consistent read."""
    rows = database.execute(
        "SELECT id,kind,amount_micro_usd,at,quote_id,provider,provider_reference "
        "FROM atlas_balance_entries ORDER BY rowid DESC"
    ).fetchall()
    entries = [
        Entry(
            id=row[0],
            kind=cast(EntryKind, row[1]),
            amount=row[2],
            at=row[3],
            quote_id=row[4],
            provider=row[5],
            provider_reference=row[6],
        )
        for row in rows
    ]
    return Balance(available=_available(entries), held=_held(entries), entries=entries)


def hold(database: sqlite3.Connection, quote_id: str, maximum: int, *, at: float) -> Entry:
    """Set the quote's `maximum` aside, rounded up to the cent, if the available balance covers
    it, in one write; else BalanceShort. A quote holds once (ValueError on a second). Its charges
    may come to the exact `maximum`, never the cent it was rounded up by."""
    amount = up_to_the_cent(maximum)
    with transaction(database):
        balance = read(database)
        if any(e.kind == "hold" and e.quote_id == quote_id for e in balance.entries):
            raise ValueError(f"Sales quote {quote_id} is already held.")
        if amount > balance.available:
            raise BalanceShort(f"The Atlas balance doesn't cover {amount} millionths of a dollar.")
        entry = _write(database, "hold", amount, at, quote_id)
        database.execute(
            "UPDATE atlas_balance_entries SET maximum_micro_usd=? WHERE id=?", (maximum, entry.id)
        )
        return entry


def charge(
    database: sqlite3.Connection,
    quote_id: str,
    amount: int,
    *,
    provider: str,
    reference: str | None,
    at: float,
) -> Entry:
    """Record what one provider call cost, exactly, inside the quote's open hold; NotCovered if
    the quote has none or its charges would pass its maximum. The balance moves only when it
    settles."""
    if amount < 0:
        raise ValueError("A charge is never negative.")
    with transaction(database):
        _, charged = _open_hold(database, quote_id)
        if charged + amount > _maximum(database, quote_id):
            raise NotCovered(f"Sales quote {quote_id}'s maximum doesn't cover this charge.")
        return _write(database, "charge", amount, at, quote_id, provider, reference)


def settle(database: sqlite3.Connection, quote_id: str, *, at: float) -> Entry:
    """Close the quote's open hold: its charges' exact sum, rounded once to the nearest cent
    (half up), is what it cost, and the rest of the hold is released. Returns the release;
    NotCovered if the quote has no open hold."""
    with transaction(database):
        held, charged = _open_hold(database, quote_id)
        return _write(database, "release", held - to_the_nearest_cent(charged), at, quote_id)


def open_holds(database: sqlite3.Connection) -> list[str]:
    """The Sales quotes whose hold is open (paid and not yet settled), oldest first."""
    rows = database.execute(
        "SELECT quote_id FROM atlas_balance_entries h WHERE kind='hold' AND NOT EXISTS ("
        "SELECT 1 FROM atlas_balance_entries r WHERE r.kind='release' AND r.quote_id=h.quote_id)"
        " ORDER BY rowid"
    ).fetchall()
    return [quote_id for (quote_id,) in rows]


def up_to_the_cent(amount: int) -> int:
    """`amount` rounded up to a whole cent: 412500 (41.25¢) is 420000."""
    return -(-amount // CENT) * CENT


def to_the_nearest_cent(amount: int) -> int:
    """`amount` rounded to the nearest whole cent, half up: 5000 (half a cent) is 10000."""
    return (amount + CENT // 2) // CENT * CENT


def _open_hold(database: sqlite3.Connection, quote_id: str) -> tuple[int, int]:
    """The quote's open hold and what was charged inside it so far."""
    sums = dict(
        database.execute(
            "SELECT kind, SUM(amount_micro_usd) FROM atlas_balance_entries "
            "WHERE quote_id=? GROUP BY kind",
            (quote_id,),
        ).fetchall()
    )
    if "hold" not in sums or "release" in sums:
        raise NotCovered(f"Sales quote {quote_id} has no open hold.")
    return sums["hold"], sums.get("charge", 0)


def _maximum(database: sqlite3.Connection, quote_id: str) -> int:
    """What the quote's charges may come to: its exact maximum, or for a hold made before holds
    kept one, the whole hold."""
    (maximum,) = database.execute(
        "SELECT COALESCE(maximum_micro_usd, amount_micro_usd) FROM atlas_balance_entries"
        " WHERE quote_id=? AND kind='hold'",
        (quote_id,),
    ).fetchone()
    return int(maximum)


def _write(
    database: sqlite3.Connection,
    kind: EntryKind,
    amount: int,
    at: float,
    quote_id: str,
    provider: str | None = None,
    reference: str | None = None,
) -> Entry:
    entry = Entry(uuid.uuid4().hex, kind, amount, at, quote_id, provider, reference)
    database.execute(
        "INSERT INTO atlas_balance_entries(id,kind,amount_micro_usd,at,quote_id,provider,"
        "provider_reference) VALUES(?,?,?,?,?,?,?)",
        (entry.id, kind, amount, at, quote_id, provider, reference),
    )
    return entry


def _available(entries: list[Entry]) -> int:
    moves = {"grant": 1, "hold": -1, "release": 1, "charge": 0}
    return sum(moves[entry.kind] * entry.amount for entry in entries)


def _held(entries: list[Entry]) -> int:
    settled = {entry.quote_id for entry in entries if entry.kind == "release"}
    return sum(
        entry.amount for entry in entries if entry.kind == "hold" and entry.quote_id not in settled
    )
