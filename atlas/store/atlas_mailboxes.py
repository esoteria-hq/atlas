"""Atlas mailboxes (Glossary: Atlas mailbox): each order a paid Sales quote made of them
(`atlas_mailbox_orders`, at most one a quote, so a quote never orders twice) and each mailbox it
bought (`atlas_mailboxes`), with its address, domain, order, the months paid for, when they end
and its state: ordered, ready (a sending account that is active, its warm-up running and its
setup done), ending or ended. They are
the Atlas balance's records, not the chat's: deleting the chat the quote was paid in deletes
neither (`202610161200_…`), and an order keeps its quote's lines to be charged within.

An order is `asking` while Atlas asks the supplier, then `placed` (its mailboxes recorded and what
they cost kept with it), `failed` (nothing bought, nothing charged) or `unknown`: its answer was
lost, so nobody knows whether it was placed. An unknown order keeps its quote's hold
(`unsettled`) and is looked for among the supplier's orders (`due`, from `look_at`), each look
that lacks it counted (`absent`), before it is ever asked again (`ask_again`), never ordered
twice. At start, orders the last process was still asking are unknown (`settle_interrupted`), and
so is the order of a quote it paid without beginning one (`recovered`, never asked yet). Only an
order still in flight (asking or unknown) moves to placed, unknown or failed, so a placed one is
never asked or charged again. A placed order's mailboxes are getting ready until each one is
`ready` (`ready`); meanwhile the order's `look_at` says when they are next looked at
(`getting_ready`), and none is kept once every one is ready. Slow to get ready, the rep is told
once (`told_not_ready`).

A placed order is followed to its end by a job of its own (`RENEWAL_JOB`, `job_of`), first due
`RENEW_BEFORE` its mailboxes end. A paid renewal moves their end on (`renewed`). Left unrenewed,
they are `ending` from their end date (`ending`: no longer sending, being ended at the supplier)
and then `ended` (`ended`). Only an ordered or ready mailbox is the rep's to send from (`LIVE`,
`owned`); an ending or ended one never counts as ready."""

import json
import sqlite3
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from typing import cast

from atlas.store import jobs
from atlas.store.db import transaction
from atlas.store.lifecycles import ATLAS_MAILBOX_ORDERS, ATLAS_MAILBOXES, MailboxState
from atlas.store.lifecycles import MailboxOrderState as OrderState

# The states of a mailbox that is still the rep's to send from: bought, getting ready or ready.
LIVE: tuple[MailboxState, ...] = ATLAS_MAILBOXES.group("live")
# The job each placed order has of its own, which follows its mailboxes to their end, first due
# this long before they end (when Atlas offers to renew them), in seconds.
RENEWAL_JOB = "atlas_mailboxes.renewal"
RENEW_BEFORE = 7 * 24 * 3600.0
# How soon a failed run of it is tried again, doubling for each failure in a row.
_RENEWAL_RETRY = 600.0


@dataclass(frozen=True)
class Order:
    id: str
    quote_id: str
    # The Atlas-supplied connection it was ordered in.
    connection_id: str
    domains: tuple[str, ...]
    months: int
    state: OrderState
    attempts: int
    # Unix seconds: when it was first asked, and when an unknown one is next looked for (a placed
    # one's mailboxes, while any is getting ready).
    asked_at: float
    look_at: float | None
    problem: str | None
    # Once placed: what its mailboxes and its domains were charged, in millionths of a dollar.
    mailboxes_charged: int | None
    domains_charged: int | None
    # Its quote's lines as priced (the card's `lines`), which what it bought is charged within,
    # kept with it so the card's chat can go; None for an order begun before they were kept.
    lines: list[dict[str, object]] | None = None
    # Whether the rep was told its mailboxes are slow to get ready (`told_not_ready`).
    told_not_ready: bool = False


@dataclass(frozen=True)
class AtlasMailbox:
    address: str
    domain: str
    order_id: str
    months: int
    # Unix seconds: the end of the months paid for.
    ends_at: float
    state: MailboxState
    # Whether its sending account carries the rep's name.
    named: bool


_ORDER = (
    "id, quote_id, connection_id, domains, months, state, attempts, asked_at, look_at, problem,"
    " mailboxes_charged, domains_charged, lines, told_not_ready_at"
)
_MAILBOX = "address, domain, order_id, months, ends_at, state, named"


def begin(
    database: sqlite3.Connection,
    quote_id: str,
    *,
    connection_id: str,
    domains: list[str],
    months: int,
    lines: list[dict[str, object]],
    at: float,
) -> Order | None:
    """The quote's order, asking now, keeping the quote's `lines`; None, adding nothing, when the
    quote has ordered already."""
    with transaction(database):
        added = database.execute(
            "INSERT INTO atlas_mailbox_orders (id, quote_id, connection_id, domains, months, state,"
            " asked_at, lines) VALUES (?, ?, ?, ?, ?, 'asking', ?, ?)"
            " ON CONFLICT (quote_id) DO NOTHING",
            (
                uuid.uuid4().hex,
                quote_id,
                connection_id,
                json.dumps(domains),
                months,
                at,
                json.dumps(lines),
            ),
        ).rowcount
    return order_of(database, quote_id) if added else None


def order_of(database: sqlite3.Connection, quote_id: str) -> Order | None:
    row = database.execute(
        f"SELECT {_ORDER} FROM atlas_mailbox_orders WHERE quote_id = ?", (quote_id,)
    ).fetchone()
    return None if row is None else _order(row)


def placed(
    database: sqlite3.Connection,
    order_id: str,
    mailboxes: list[tuple[str, str]],
    *,
    ends_at: float,
    mailboxes_charged: int,
    domains_charged: int,
    look_at: float,
) -> bool:
    """The order went through: each (address, domain) bought, ordered and not yet sending, for
    the order's months, ending `ends_at`; their readiness is looked at from `look_at`, and their
    end followed by the order's own job from `RENEW_BEFORE` it. False, changing nothing, for an
    order no longer in flight (placed already, or failed), so what it cost is charged once: in
    the caller's transaction, only when this is True."""
    with transaction(database):
        (months,) = database.execute(
            "SELECT months FROM atlas_mailbox_orders WHERE id = ?", (order_id,)
        ).fetchone()
        moved = database.execute(
            "UPDATE atlas_mailbox_orders SET state = 'placed', look_at = ?, problem = NULL,"
            " mailboxes_charged = ?, domains_charged = ? WHERE id = ?"
            f" AND state IN {ATLAS_MAILBOX_ORDERS.sql('in_flight')}",
            (look_at, mailboxes_charged, domains_charged, order_id),
        ).rowcount
        if not moved:
            return False
        database.executemany(
            "INSERT INTO atlas_mailboxes (address, domain, order_id, months, ends_at, state)"
            " VALUES (?, ?, ?, ?, ?, 'ordered') ON CONFLICT (address) DO NOTHING",
            [(address, domain, order_id, months, ends_at) for address, domain in mailboxes],
        )
        jobs.add_job(
            database,
            job_of(order_id),
            RENEWAL_JOB,
            every_seconds=_RENEWAL_RETRY,
            next_run_at=ends_at - RENEW_BEFORE,
        )
    return True


def failed(database: sqlite3.Connection, order_id: str, problem: str) -> None:
    """Nothing was bought; `problem` says why, in the rep's words. An order placed already stays
    placed."""
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailbox_orders SET state = 'failed', look_at = NULL, problem = ?"
            f" WHERE id = ? AND state IN {ATLAS_MAILBOX_ORDERS.sql('in_flight')}",
            (problem, order_id),
        )


def unknown(database: sqlite3.Connection, order_id: str, *, look_at: float) -> bool:
    """The order's answer was lost: it is looked for among the supplier's orders from `look_at`.
    False, changing nothing, for an order no longer in flight (placed or failed)."""
    with transaction(database):
        return bool(
            database.execute(
                "UPDATE atlas_mailbox_orders SET state = 'unknown', look_at = ? WHERE id = ?"
                f" AND state IN {ATLAS_MAILBOX_ORDERS.sql('in_flight')}",
                (look_at, order_id),
            ).rowcount
        )


def recovered(
    database: sqlite3.Connection,
    quote_id: str,
    *,
    connection_id: str,
    domains: list[str],
    months: int,
    lines: list[dict[str, object]],
    at: float,
) -> bool:
    """The paid quote's order, which the last process never began (it stopped between Pay and
    the order): unknown, never asked yet, looked for at once among the supplier's orders before
    it is asked. False, adding nothing, when the quote has ordered already."""
    with transaction(database):
        return bool(
            database.execute(
                "INSERT INTO atlas_mailbox_orders (id, quote_id, connection_id, domains, months,"
                " state, attempts, asked_at, look_at, lines)"
                " VALUES (?, ?, ?, ?, ?, 'unknown', 0, ?, 0, ?) ON CONFLICT (quote_id) DO NOTHING",
                (
                    uuid.uuid4().hex,
                    quote_id,
                    connection_id,
                    json.dumps(domains),
                    months,
                    at,
                    json.dumps(lines),
                ),
            ).rowcount
        )


def absent(database: sqlite3.Connection, order_id: str, *, look_at: float) -> int:
    """A look among the supplier's orders lacked the unknown order: it is looked for again from
    `look_at`. How many looks in a row have lacked it; 0, changing nothing, for an order no longer
    unknown."""
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailbox_orders SET absent_looks = absent_looks + 1, look_at = ?"
            " WHERE id = ? AND state = 'unknown'",
            (look_at, order_id),
        )
        row = database.execute(
            "SELECT absent_looks FROM atlas_mailbox_orders WHERE id = ? AND state = 'unknown'",
            (order_id,),
        ).fetchone()
    return 0 if row is None else int(row[0])


def ask_again(database: sqlite3.Connection, order_id: str) -> Order | None:
    """The unknown order, proven absent among the supplier's orders, is asking again, its looks
    counted afresh; None, changing nothing, when it is no longer unknown."""
    with transaction(database):
        changed = database.execute(
            "UPDATE atlas_mailbox_orders SET state = 'asking', attempts = attempts + 1,"
            " absent_looks = 0, look_at = NULL WHERE id = ? AND state = 'unknown'",
            (order_id,),
        ).rowcount
        row = database.execute(
            f"SELECT {_ORDER} FROM atlas_mailbox_orders WHERE id = ?", (order_id,)
        ).fetchone()
    return _order(row) if changed else None


def due(database: sqlite3.Connection, now: float) -> list[Order]:
    """The unknown orders to look for now, oldest first."""
    rows = database.execute(
        f"SELECT {_ORDER} FROM atlas_mailbox_orders WHERE state = 'unknown' AND look_at <= ?"
        " ORDER BY asked_at, rowid",
        (now,),
    ).fetchall()
    return [_order(row) for row in rows]


def unsettled(database: sqlite3.Connection, quote_id: str) -> bool:
    """Whether the quote's order is still asking, or unknown: its hold stays until it isn't."""
    row = database.execute(
        "SELECT 1 FROM atlas_mailbox_orders WHERE quote_id = ?"
        f" AND state IN {ATLAS_MAILBOX_ORDERS.sql('in_flight')}",
        (quote_id,),
    ).fetchone()
    return row is not None


def settle_interrupted(database: sqlite3.Connection, *, look_at: float) -> None:
    """At start: the orders the last process was still asking are unknown, looked for from
    `look_at`."""
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailbox_orders SET state = 'unknown', look_at = ? WHERE state = 'asking'",
            (look_at,),
        )


def mailboxes(database: sqlite3.Connection, order_id: str | None = None) -> list[AtlasMailbox]:
    """Every Atlas mailbox (or the order's), the soonest to end first."""
    rows = database.execute(
        f"SELECT {_MAILBOX} FROM atlas_mailboxes WHERE ? IS NULL OR order_id = ?"
        " ORDER BY ends_at, address",
        (order_id, order_id),
    ).fetchall()
    return [
        AtlasMailbox(
            row[0], row[1], row[2], row[3], row[4], cast(MailboxState, row[5]), bool(row[6])
        )
        for row in rows
    ]


def ready(database: sqlite3.Connection, addresses: list[str]) -> None:
    """Each of these mailboxes can send now; an order none of whose mailboxes is getting ready
    any more is looked at no more."""
    with transaction(database):
        database.executemany(
            "UPDATE atlas_mailboxes SET state = 'ready' WHERE address = ? AND state = 'ordered'",
            [(address,) for address in addresses],
        )
        database.execute(
            "UPDATE atlas_mailbox_orders SET look_at = NULL WHERE state = 'placed' AND NOT EXISTS"
            " (SELECT 1 FROM atlas_mailboxes m WHERE m.order_id = atlas_mailbox_orders.id"
            " AND m.state = 'ordered')"
        )


def getting_ready(database: sqlite3.Connection, now: float) -> list[Order]:
    """The placed orders with a mailbox still getting ready whose look is due now, oldest
    first."""
    rows = database.execute(
        f"SELECT {_ORDER} FROM atlas_mailbox_orders o WHERE state = 'placed' AND look_at <= ?"
        " AND EXISTS (SELECT 1 FROM atlas_mailboxes m WHERE m.order_id = o.id"
        " AND m.state = 'ordered') ORDER BY asked_at, rowid",
        (now,),
    ).fetchall()
    return [_order(row) for row in rows]


def look_ready_at(database: sqlite3.Connection, order_id: str, at: float) -> None:
    """The placed order's mailboxes, some still getting ready, are next looked at `at`."""
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailbox_orders SET look_at = ? WHERE id = ? AND state = 'placed'",
            (at, order_id),
        )


def told_not_ready(database: sqlite3.Connection, order_id: str, *, at: float) -> bool:
    """The rep is told now that the order's mailboxes are slow to get ready; False, changing
    nothing, once they were told, so they are told once. The caller holds the transaction they are
    told in."""
    with transaction(database):
        return bool(
            database.execute(
                "UPDATE atlas_mailbox_orders SET told_not_ready_at = ? WHERE id = ?"
                " AND told_not_ready_at IS NULL",
                (at, order_id),
            ).rowcount
        )


@dataclass(frozen=True)
class Readiness:
    """How many of a quote's Atlas mailboxes are ready to send, of how many it bought."""

    ready: int
    of: int

    @property
    def every(self) -> bool:
        return self.of > 0 and self.ready == self.of


def readiness(database: sqlite3.Connection) -> dict[str, Readiness]:
    """For each quote whose order was placed and whose mailboxes haven't ended, how many of them
    are ready (none still getting ready once `every` one is)."""
    rows = database.execute(
        "SELECT o.quote_id, sum(m.state = 'ready'), count(*) FROM atlas_mailbox_orders o"
        " JOIN atlas_mailboxes m ON m.order_id = o.id WHERE o.state = 'placed'"
        f" AND m.state IN {ATLAS_MAILBOXES.sql('live')} GROUP BY o.quote_id"
    ).fetchall()
    return {str(quote_id): Readiness(int(ready), int(of)) for quote_id, ready, of in rows}


def named(database: sqlite3.Connection, address: str) -> None:
    """The mailbox's sending account now carries the rep's name."""
    with transaction(database):
        database.execute("UPDATE atlas_mailboxes SET named = 1 WHERE address = ?", (address,))


def job_of(order_id: str) -> str:
    """The id of the order's own job, which follows its mailboxes to their end."""
    return f"{RENEWAL_JOB}:{order_id}"


def order_in(job_id: str) -> str:
    """The order whose job `job_id` is."""
    return job_id.removeprefix(f"{RENEWAL_JOB}:")


def find_order(database: sqlite3.Connection, order_id: str) -> Order | None:
    row = database.execute(
        f"SELECT {_ORDER} FROM atlas_mailbox_orders WHERE id = ?", (order_id,)
    ).fetchone()
    return None if row is None else _order(row)


def of_addresses(database: sqlite3.Connection, addresses: Collection[str]) -> list[AtlasMailbox]:
    """Those of `addresses` that are Atlas mailboxes, the soonest to end first."""
    wanted = {address.casefold() for address in addresses}
    return [mailbox for mailbox in mailboxes(database) if mailbox.address.casefold() in wanted]


def owned(database: sqlite3.Connection, connection_id: str) -> list[AtlasMailbox]:
    """The rep's Atlas mailboxes bought in the Atlas-supplied workspace `connection_id` that are
    still theirs to send from (ordered or ready), the soonest to end first."""
    orders = {
        str(order_id)
        for (order_id,) in database.execute(
            "SELECT id FROM atlas_mailbox_orders WHERE connection_id = ? AND state = 'placed'",
            (connection_id,),
        )
    }
    return [m for m in mailboxes(database) if m.order_id in orders and m.state in LIVE]


def not_ended_in(
    database: sqlite3.Connection, connection_id: str
) -> tuple[list[AtlasMailbox], int]:
    """What Atlas still holds in the Atlas-supplied workspace `connection_id`: the mailboxes bought
    there that haven't ended (ordered, ready or ending), the soonest to end first, and how many
    orders there are still asking or unknown."""
    orders = {
        str(order_id): str(state)
        for order_id, state in database.execute(
            "SELECT id, state FROM atlas_mailbox_orders WHERE connection_id = ?", (connection_id,)
        )
    }
    held = [
        mailbox
        for mailbox in mailboxes(database)
        if orders.get(mailbox.order_id) == "placed" and mailbox.state != "ended"
    ]
    return held, sum(state in ATLAS_MAILBOX_ORDERS.group("in_flight") for state in orders.values())


def renewed(database: sqlite3.Connection, order_id: str, *, months: int, ends_at: float) -> None:
    """The order's mailboxes still the rep's are paid for `months` in all, ending `ends_at`, and
    its job follows them to that end. The caller holds the transaction it is paid in."""
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailboxes SET months = ?, ends_at = ? WHERE order_id = ?"
            f" AND state IN {ATLAS_MAILBOXES.sql('live')}",
            (months, ends_at, order_id),
        )
        jobs.run_at(database, job_of(order_id), ends_at - RENEW_BEFORE)


def ending(database: sqlite3.Connection, order_id: str) -> list[str]:
    """The order's mailboxes still the rep's have reached their end unrenewed: from now they are
    ending, never sending, until the supplier has ended them. Their addresses."""
    with transaction(database):
        rows = database.execute(
            "SELECT address FROM atlas_mailboxes WHERE order_id = ?"
            f" AND state IN {ATLAS_MAILBOXES.sql('live')} ORDER BY address",
            (order_id,),
        ).fetchall()
        database.execute(
            "UPDATE atlas_mailboxes SET state = 'ending' WHERE order_id = ?"
            f" AND state IN {ATLAS_MAILBOXES.sql('live')}",
            (order_id,),
        )
    return [str(address) for (address,) in rows]


def ended(database: sqlite3.Connection, addresses: Collection[str]) -> None:
    """The supplier has ended these ending mailboxes."""
    with transaction(database):
        database.executemany(
            "UPDATE atlas_mailboxes SET state = 'ended' WHERE address = ? AND state = 'ending'",
            [(address,) for address in addresses],
        )


def _order(row: tuple[object, ...]) -> Order:
    return Order(
        id=str(row[0]),
        quote_id=str(row[1]),
        connection_id=str(row[2]),
        domains=tuple(cast(list[str], json.loads(str(row[3])))),
        months=int(cast(int, row[4])),
        state=cast(OrderState, row[5]),
        attempts=int(cast(int, row[6])),
        asked_at=float(cast(float, row[7])),
        look_at=None if row[8] is None else float(cast(float, row[8])),
        problem=None if row[9] is None else str(row[9]),
        mailboxes_charged=None if row[10] is None else int(cast(int, row[10])),
        domains_charged=None if row[11] is None else int(cast(int, row[11])),
        lines=None if row[12] is None else cast(list[dict[str, object]], json.loads(str(row[12]))),
        told_not_ready=row[13] is not None,
    )
