"""Renewing and ending a purchase of Atlas mailboxes (Glossary: Atlas mailbox)."""

import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class Renewal:
    order_id: str
    months: int
    mailboxes: int
    domains: int
    mailboxes_charged: int
    domains_charged: int
    ends_at: float


@dataclass(frozen=True)
class Notice:
    id: int
    session_id: str | None
    task_id: str | None
    words: str


@dataclass(frozen=True)
class Offer:
    quote_id: str
    asked: bool


def offered(
    database: sqlite3.Connection,
    quote_id: str,
    order_id: str,
    *,
    renews: float,
    at: float,
    asked: bool = False,
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO atlas_mailbox_renewals (quote_id, order_id, renews, offered_at, asked)"
            " VALUES (?, ?, ?, ?, ?)",
            (quote_id, order_id, renews, at, int(asked)),
        )


def offers_for(database: sqlite3.Connection, order_id: str, renews: float) -> list[Offer]:
    rows = database.execute(
        "SELECT quote_id, asked FROM atlas_mailbox_renewals WHERE order_id = ? AND renews = ?"
        " ORDER BY offered_at DESC, rowid DESC",
        (order_id, renews),
    ).fetchall()
    return [Offer(str(quote_id), bool(asked)) for quote_id, asked in rows]


def quotes_of(database: sqlite3.Connection, order_id: str) -> list[str]:
    rows = database.execute(
        "SELECT quote_id FROM atlas_mailbox_renewals WHERE order_id = ?"
        " ORDER BY offered_at DESC, rowid DESC",
        (order_id,),
    ).fetchall()
    return [str(quote_id) for (quote_id,) in rows]


def paid(database: sqlite3.Connection, quote_id: str, renewal: Renewal, *, at: float) -> None:
    """The caller holds the transaction it is paid in."""
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailbox_renewals SET paid_at = ?, months = ?, mailboxes = ?,"
            " domains = ?, mailboxes_charged = ?, domains_charged = ?, ends_at = ?"
            " WHERE quote_id = ?",
            (
                at,
                renewal.months,
                renewal.mailboxes,
                renewal.domains,
                renewal.mailboxes_charged,
                renewal.domains_charged,
                renewal.ends_at,
                quote_id,
            ),
        )


def renewal(database: sqlite3.Connection, quote_id: str) -> Renewal | None:
    """None for any other quote, or one not paid."""
    row = database.execute(
        "SELECT order_id, months, mailboxes, domains, mailboxes_charged, domains_charged, ends_at"
        " FROM atlas_mailbox_renewals WHERE quote_id = ? AND paid_at IS NOT NULL",
        (quote_id,),
    ).fetchone()
    return None if row is None else Renewal(*row)


def tell(
    database: sqlite3.Connection,
    order_id: str,
    session_id: str | None,
    task_id: str | None,
    words: str,
) -> None:
    """`session_id` None is a chat Atlas starts for the user; kept until that chat is free."""
    with transaction(database):
        database.execute(
            "INSERT INTO atlas_mailbox_notices (order_id, session_id, task_id, words)"
            " VALUES (?, ?, ?, ?)",
            (order_id, session_id, task_id, words),
        )


def untold(database: sqlite3.Connection, order_id: str) -> list[Notice]:
    rows = database.execute(
        "SELECT id, session_id, task_id, words FROM atlas_mailbox_notices"
        " WHERE order_id = ? AND told_at IS NULL ORDER BY id",
        (order_id,),
    ).fetchall()
    return [Notice(*row) for row in rows]


def told(database: sqlite3.Connection, notice_id: int, *, at: float) -> None:
    with transaction(database):
        database.execute(
            "UPDATE atlas_mailbox_notices SET told_at = ? WHERE id = ?", (at, notice_id)
        )
