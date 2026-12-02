"""The Atlas balance ledger (the spec's allowed extra seam, for what no chat reaches yet or can't
schedule deterministically): a Sales quote's hold, its exact charges within its maximum and its
settlement, in whole cents on the balance, and the interleavings of two connections at once."""

import sqlite3
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from atlas.store import atlas_balance
from atlas.store.db import connect

GRANT = 1_000_000_000  # the $1,000.00 testing grant, in millionths of a dollar
AT = 1_791_558_000.0


def test_a_settled_quote_is_charged_its_rounded_sum_and_the_rest_comes_back(
    database: sqlite3.Connection,
) -> None:
    # The spec's example: up to $106.20; $60 of mailboxes, $45 of domains and 1,085 data results.
    atlas_balance.hold(database, "quote-1", 106_200_000, at=AT)
    held = atlas_balance.read(database)
    assert (held.available, held.held) == (893_800_000, 106_200_000)

    atlas_balance.charge(
        database, "quote-1", 60_000_000, provider="instantly", reference="order-7", at=AT + 1
    )
    atlas_balance.charge(
        database, "quote-1", 45_000_000, provider="instantly", reference="order-8", at=AT + 2
    )
    for records, request in [(500, "r-1"), (412, "r-2"), (173, "r-3")]:
        atlas_balance.charge(
            database, "quote-1", records * 1_000, provider="blitz", reference=request, at=AT + 3
        )
    running = atlas_balance.read(database)
    # Charges sit inside the hold: the balance moves only when the quote settles.
    assert (running.available, running.held) == (893_800_000, 106_200_000)
    assert running.entries[0].provider == "blitz"
    assert running.entries[0].provider_reference == "r-3"

    release = atlas_balance.settle(database, "quote-1", at=AT + 10)
    # $106.085 charged rounds once, half up, to $106.09: $0.11 comes back.
    assert (release.kind, release.amount, release.quote_id) == ("release", 110_000, "quote-1")
    settled = atlas_balance.read(database)
    assert (settled.available, settled.held) == (GRANT - 106_090_000, 0)
    assert [entry.kind for entry in settled.entries] == ["release"] + ["charge"] * 5 + [
        "hold",
        "grant",
    ]


def test_holds_round_up_to_the_cent_and_a_half_cent_charge_rounds_up(
    database: sqlite3.Connection,
) -> None:
    atlas_balance.hold(database, "quote-2", 412_500, at=AT)
    assert atlas_balance.read(database).held == 420_000
    atlas_balance.charge(database, "quote-2", 5_000, provider="blitz", reference="r-9", at=AT + 1)
    assert atlas_balance.settle(database, "quote-2", at=AT + 2).amount == 410_000
    assert atlas_balance.read(database).available == GRANT - 10_000


def test_a_hold_the_balance_does_not_cover_sets_nothing_aside(
    database: sqlite3.Connection,
) -> None:
    atlas_balance.hold(database, "quote-3", 999_000_000, at=AT)
    with pytest.raises(atlas_balance.BalanceShort):
        # $1.000001 rounds up to $1.01, a cent more than is left.
        atlas_balance.hold(database, "quote-4", 1_000_001, at=AT + 1)
    after = atlas_balance.read(database)
    assert (after.available, after.held) == (1_000_000, 999_000_000)
    assert [entry.quote_id for entry in after.entries] == ["quote-3", None]


def test_a_charge_is_refused_past_its_hold_without_one_or_once_settled(
    database: sqlite3.Connection,
) -> None:
    atlas_balance.hold(database, "quote-5", 10_000, at=AT)
    with pytest.raises(atlas_balance.NotCovered):
        atlas_balance.charge(database, "quote-5", 10_001, provider="blitz", reference="a", at=AT)
    with pytest.raises(atlas_balance.NotCovered):
        atlas_balance.charge(database, "quote-6", 1_000, provider="blitz", reference="b", at=AT)
    atlas_balance.charge(database, "quote-5", 10_000, provider="blitz", reference="c", at=AT)
    assert atlas_balance.settle(database, "quote-5", at=AT + 1).amount == 0
    with pytest.raises(atlas_balance.NotCovered):
        atlas_balance.charge(database, "quote-5", 1, provider="blitz", reference="d", at=AT + 2)
    with pytest.raises(atlas_balance.NotCovered):
        atlas_balance.settle(database, "quote-5", at=AT + 3)
    assert atlas_balance.read(database).available == GRANT - 10_000


def test_a_quote_s_charges_never_pass_its_maximum_though_its_hold_rounds_up_to_the_cent(
    database: sqlite3.Connection,
) -> None:
    # Up to $0.025: $0.03 is set aside, but only $0.025 of it may be charged.
    atlas_balance.hold(database, "quote-7", 25_000, at=AT)
    atlas_balance.charge(database, "quote-7", 25_000, provider="blitz", reference="a", at=AT)
    with pytest.raises(atlas_balance.NotCovered):
        atlas_balance.charge(database, "quote-7", 1_000, provider="blitz", reference="b", at=AT)
    assert atlas_balance.settle(database, "quote-7", at=AT + 1).amount == 0
    assert atlas_balance.read(database).available == GRANT - 30_000


_REFUSALS = (atlas_balance.BalanceShort, atlas_balance.NotCovered)


def _at_once[T](
    *work: Callable[[sqlite3.Connection], T],
) -> list[T | atlas_balance.BalanceShort | atlas_balance.NotCovered]:
    """Each piece of `work` on its own connection and thread, all let go together: what each gave
    back, or the ledger's refusal it raised."""
    start = threading.Barrier(len(work))

    def run(
        each: Callable[[sqlite3.Connection], T],
    ) -> T | atlas_balance.BalanceShort | atlas_balance.NotCovered:
        with closing(connect()) as connection:
            start.wait()
            try:
                return each(connection)
            except _REFUSALS as refused:
                return refused

    with ThreadPoolExecutor(len(work)) as pool:
        return list(pool.map(run, work))


def test_two_quotes_paid_at_once_never_set_aside_more_than_the_balance(
    database: sqlite3.Connection,
) -> None:
    def pay(quote_id: str) -> Callable[[sqlite3.Connection], atlas_balance.Entry]:
        return lambda connection: atlas_balance.hold(connection, quote_id, 600_000_000, at=AT)

    paid = _at_once(pay("quote-8"), pay("quote-9"))

    assert sorted(type(each).__name__ for each in paid) == ["BalanceShort", "Entry"]
    balance = atlas_balance.read(database)
    assert (balance.available, balance.held) == (400_000_000, 600_000_000)


def test_two_quotes_charged_at_once_each_spend_only_within_their_own_hold(
    database: sqlite3.Connection,
) -> None:
    atlas_balance.hold(database, "quote-10", 20_000, at=AT)
    atlas_balance.hold(database, "quote-11", 50_000, at=AT)

    def spend(quote_id: str) -> Callable[[sqlite3.Connection], int]:
        def charges(connection: sqlite3.Connection) -> int:
            landed = 0
            for n in range(40):
                try:
                    atlas_balance.charge(
                        connection, quote_id, 1_000, provider="blitz", reference=f"r-{n}", at=AT
                    )
                except atlas_balance.NotCovered:
                    continue
                landed += 1
            return landed

        return charges

    assert _at_once(spend("quote-10"), spend("quote-11")) == [20, 40]
    for quote_id in ("quote-10", "quote-11"):
        atlas_balance.settle(database, quote_id, at=AT + 1)
    assert atlas_balance.read(database).available == GRANT - 60_000


def test_charges_racing_settlement_are_each_settled_once_or_refused(
    database: sqlite3.Connection,
) -> None:
    atlas_balance.hold(database, "quote-12", 500_000, at=AT)

    def charges(connection: sqlite3.Connection) -> int:
        landed = 0
        for n in range(200):
            try:
                atlas_balance.charge(
                    connection, "quote-12", 1_000, provider="blitz", reference=f"r-{n}", at=AT
                )
            except atlas_balance.NotCovered:
                break
            landed += 1
        return landed

    def settles(connection: sqlite3.Connection) -> int:
        return atlas_balance.settle(connection, "quote-12", at=AT + 1).amount

    landed, released = _at_once(charges, settles)

    assert isinstance(landed, int) and isinstance(released, int)
    charged = atlas_balance.to_the_nearest_cent(landed * 1_000)
    assert released == 500_000 - charged
    balance = atlas_balance.read(database)
    assert (balance.available, balance.held) == (GRANT - charged, 0)
    assert sum(e.kind == "charge" for e in balance.entries) == landed
