"""What source readers saw and deliberately did not keep as an Observation, and why (GLOSSARY:
Passed over): Promotions, spam, the bin, junk, a draft, an Echo of Atlas's own send, a shared
drive's own change, a webhook delivery to a routine not switched on, a reader's first read, an
email Atlas couldn't record, set aside so the mail after it still comes.
Written in the transaction that moves the reader past it where the reader has one, so the record
and the reader never disagree; never an item's body; kept 90 days, gone with its connection and
by Forget everything."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step

KEEP_DAYS = 90

type Reason = Literal[
    "promotion",
    "spam",
    "trash",
    "junk",
    "draft",
    "echo",
    "baseline",
    "shared_drive",
    "disarmed",
    "unrecordable",
]

# How each reason reads to an Admin.
SAID: dict[str, str] = {
    "promotion": "Gmail filed it under Promotions",
    "spam": "in spam",
    "trash": "in the bin",
    "junk": "in junk mail",
    "draft": "a draft",
    "echo": "Atlas's own send",
    "baseline": "its first read, which takes what is there as already known",
    "shared_drive": "a shared drive's own change, which names no file",
    "disarmed": "its routine wasn't switched on, so the delivery started nothing",
    "unrecordable": "Atlas couldn't record it, so it set it aside and read the rest",
}


@dataclass(frozen=True)
class PassedOver:
    # None for a source of no connection (a custom webhook's routine).
    connection_id: str | None
    provider: str
    source: str
    item_id: str
    happened_at: float
    reason: Reason
    container: str = ""
    author: str = ""
    title: str = ""


@dataclass(frozen=True)
class Recorded:
    """One record as kept, with when it was."""

    item: PassedOver
    recorded_at: float


def record(database: sqlite3.Connection, items: list[PassedOver], *, now: float) -> None:
    """Keep each, once; inside the reader's own transaction when it is in one."""
    with transaction(database):
        database.executemany(
            "INSERT OR IGNORE INTO passed_over (connection_id, provider, source, item_id,"
            " container, author, title, happened_at, reason, recorded_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    item.connection_id,
                    item.provider,
                    item.source,
                    item.item_id,
                    item.container,
                    item.author,
                    item.title[:300],
                    item.happened_at,
                    item.reason,
                    now,
                )
                for item in items
            ],
        )


def matching(
    database: sqlite3.Connection,
    *,
    author: str | None = None,
    title: str | None = None,
    item_id: str | None = None,
    source: str | None = None,
    since: float | None = None,
) -> list[Recorded]:
    """Those whose author or title holds the words given (any case), newest first."""
    clauses = ["1"]
    args: list[object] = []
    for column, value in (("author", author), ("title", title)):
        if value:
            clauses.append(f"lower({column}) LIKE ?")
            args.append(f"%{value.lower()}%")
    if item_id:
        clauses.append("item_id = ?")
        args.append(item_id)
    if source:
        clauses.append("source = ?")
        args.append(source)
    if since is not None:
        clauses.append("happened_at >= ?")
        args.append(since)
    rows = database.execute(
        "SELECT connection_id, provider, source, item_id, happened_at, reason, container, author,"
        f" title, recorded_at FROM passed_over WHERE {' AND '.join(clauses)}"
        " ORDER BY happened_at DESC LIMIT 200",
        args,
    ).fetchall()
    return [Recorded(PassedOver(*row[:9]), row[9]) for row in rows]


def first_read(
    database: sqlite3.Connection,
    connection_id: str,
    provider: str,
    source: str,
    container: str,
    *,
    now: float,
) -> None:
    """The reader's first read of `container` took what was there as already known: said once."""
    record(
        database,
        [PassedOver(connection_id, provider, source, container, now, "baseline", container)],
        now=now,
    )


def prune(database: sqlite3.Connection, *, now: float) -> None:
    """Drop records past their 90 days."""
    with transaction(database):
        database.execute(
            "DELETE FROM passed_over WHERE recorded_at < ?", (now - KEEP_DAYS * 86400,)
        )


def forget_all(database: sqlite3.Connection) -> None:
    """Forget everything: every record goes."""
    with transaction(database):
        database.execute("DELETE FROM passed_over")


FORGETTING = (
    Step(
        "passed over", Phase.AFTER_THE_SESSIONS, lambda forgetting: forget_all(forgetting.database)
    ),
)
