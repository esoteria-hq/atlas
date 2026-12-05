"""Atlas mailboxes (Glossary: Atlas mailbox): each order a paid Sales quote made of them and each
mailbox it bought."""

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

LIVE: tuple[MailboxState, ...] = ATLAS_MAILBOXES.group("live")
RENEWAL_JOB = "atlas_mailboxes.renewal"
RENEW_BEFORE = 7 * 24 * 3600.0
_RENEWAL_RETRY = 600.0


@dataclass(frozen=True)
class Order:
    id: str
    quote_id: str
    connection_id: str
    domains: tuple[str, ...]
    months: int
    state: OrderState
    attempts: int
    asked_at: float
    look_at: float | None
    problem: str | None
    mailboxes_charged: int | None
    domains_charged: int | None
    # The quote's priced lines it is charged within; None for an order begun before they were kept.
    lines: list[dict[str, object]] | None = None
    told_not_ready: bool = False


@dataclass(frozen=True)
class AtlasMailbox:
    address: str
    domain: str
    order_id: str
    months: int
    ends_at: float
    state: MailboxState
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
    """None, adding nothing, when the quote has ordered already."""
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
    """False, changing nothing, for an order no longer in flight, so what it cost is charged
    once: in the caller's transaction, only when this is True."""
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
    """An order placed already stays placed."""
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailbox_orders SET state = 'failed', look_at = NULL, problem = ?"
            f" WHERE id = ? AND state IN {ATLAS_MAILBOX_ORDERS.sql('in_flight')}",
            (problem, order_id),
        )


def unknown(database: sqlite3.Connection, order_id: str, *, look_at: float) -> bool:
    """False, changing nothing, for an order no longer in flight (placed or failed)."""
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
    """For a paid quote whose order the last process never began: unknown, never asked yet.
    False, adding nothing, when the quote has ordered already."""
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
    """How many looks in a row have lacked it; 0, changing nothing, for an order no longer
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
    """None, changing nothing, when it is no longer unknown."""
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
    rows = database.execute(
        f"SELECT {_ORDER} FROM atlas_mailbox_orders WHERE state = 'unknown' AND look_at <= ?"
        " ORDER BY asked_at, rowid",
        (now,),
    ).fetchall()
    return [_order(row) for row in rows]


def unsettled(database: sqlite3.Connection, quote_id: str) -> bool:
    """The quote's hold stays while this is True."""
    row = database.execute(
        "SELECT 1 FROM atlas_mailbox_orders WHERE quote_id = ?"
        f" AND state IN {ATLAS_MAILBOX_ORDERS.sql('in_flight')}",
        (quote_id,),
    ).fetchone()
    return row is not None


def settle_interrupted(database: sqlite3.Connection, *, look_at: float) -> None:
    """At start: orders the last process was still asking become unknown."""
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailbox_orders SET state = 'unknown', look_at = ? WHERE state = 'asking'",
            (look_at,),
        )


def mailboxes(database: sqlite3.Connection, order_id: str | None = None) -> list[AtlasMailbox]:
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
    """An order with no mailbox still getting ready is looked at no more."""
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
    rows = database.execute(
        f"SELECT {_ORDER} FROM atlas_mailbox_orders o WHERE state = 'placed' AND look_at <= ?"
        " AND EXISTS (SELECT 1 FROM atlas_mailboxes m WHERE m.order_id = o.id"
        " AND m.state = 'ordered') ORDER BY asked_at, rowid",
        (now,),
    ).fetchall()
    return [_order(row) for row in rows]


def look_ready_at(database: sqlite3.Connection, order_id: str, at: float) -> None:
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailbox_orders SET look_at = ? WHERE id = ? AND state = 'placed'",
            (at, order_id),
        )


def told_not_ready(database: sqlite3.Connection, order_id: str, *, at: float) -> bool:
    """False, changing nothing, once told, so the user is told once. The caller holds the
    transaction they are told in."""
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
    ready: int
    of: int

    @property
    def every(self) -> bool:
        return self.of > 0 and self.ready == self.of


def readiness(database: sqlite3.Connection) -> dict[str, Readiness]:
    """Only quotes whose order was placed and whose mailboxes haven't ended."""
    rows = database.execute(
        "SELECT o.quote_id, sum(m.state = 'ready'), count(*) FROM atlas_mailbox_orders o"
        " JOIN atlas_mailboxes m ON m.order_id = o.id WHERE o.state = 'placed'"
        f" AND m.state IN {ATLAS_MAILBOXES.sql('live')} GROUP BY o.quote_id"
    ).fetchall()
    return {str(quote_id): Readiness(int(ready), int(of)) for quote_id, ready, of in rows}


def named(database: sqlite3.Connection, address: str) -> None:
    with transaction(database):
        database.execute("UPDATE atlas_mailboxes SET named = 1 WHERE address = ?", (address,))


def job_of(order_id: str) -> str:
    return f"{RENEWAL_JOB}:{order_id}"


def order_in(job_id: str) -> str:
    return job_id.removeprefix(f"{RENEWAL_JOB}:")


def find_order(database: sqlite3.Connection, order_id: str) -> Order | None:
    row = database.execute(
        f"SELECT {_ORDER} FROM atlas_mailbox_orders WHERE id = ?", (order_id,)
    ).fetchone()
    return None if row is None else _order(row)


def of_addresses(database: sqlite3.Connection, addresses: Collection[str]) -> list[AtlasMailbox]:
    wanted = {address.casefold() for address in addresses}
    return [mailbox for mailbox in mailboxes(database) if mailbox.address.casefold() in wanted]


def owned(database: sqlite3.Connection, connection_id: str) -> list[AtlasMailbox]:
    """Only those still the user's to send from (ordered or ready), the soonest to end first."""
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
    """The mailboxes there that haven't ended, the soonest to end first, and how many orders are
    still asking or unknown."""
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
    """The caller holds the transaction it is paid in."""
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailboxes SET months = ?, ends_at = ? WHERE order_id = ?"
            f" AND state IN {ATLAS_MAILBOXES.sql('live')}",
            (months, ends_at, order_id),
        )
        jobs.run_at(database, job_of(order_id), ends_at - RENEW_BEFORE)


def ending(database: sqlite3.Connection, order_id: str) -> list[str]:
    """From now they never send until the supplier has ended them. Returns their addresses."""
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
