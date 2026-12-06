"""Each lookup or search page Atlas asks inside an accepted Sales quote (`sales_quote_lookups`)."""

import sqlite3
from dataclasses import dataclass
from typing import Any, cast

from atlas.store import atlas_balance, stackless_campaigns, tasks
from atlas.store.approvals import find_card
from atlas.store.db import transaction


@dataclass(frozen=True)
class Tally:
    looked_up: int = 0
    found: int = 0
    records: int = 0
    asking: int = 0


def begin_asking(
    database: sqlite3.Connection, quote_id: str, step: str, *, asked: int, at: float
) -> int:
    """Claim `asked` of the step's room for a lookup about to be asked; its id."""
    with transaction(database):
        cursor = database.execute(
            "INSERT INTO sales_quote_lookups (quote_id, step, found, records, at, outcome, asked)"
            " VALUES (?, ?, 0, 0, ?, 'asking', ?)",
            (quote_id, step, at, asked),
        )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def answered(
    database: sqlite3.Connection, lookup_id: int, *, found: int, records: int, at: float
) -> None:
    with transaction(database):
        database.execute(
            "UPDATE sales_quote_lookups SET outcome = 'answered', found = ?, records = ?,"
            " supplier_records = ?, at = ?"
            " WHERE id = ? AND outcome = 'asking'",
            (found, records, records, at, lookup_id),
        )


def uncharged(database: sqlite3.Connection, lookup_id: int, *, supplier_records: int = 0) -> None:
    """End the lookup still asking uncharged; `supplier_records` reserves its known or maximum
    possible supplier usage without charging it."""
    with transaction(database):
        database.execute(
            "UPDATE sales_quote_lookups SET outcome = 'uncharged', supplier_records = ?"
            " WHERE id = ? AND outcome = 'asking'",
            (supplier_records, lookup_id),
        )


def tallies(database: sqlite3.Connection, quote_id: str) -> dict[str, Tally]:
    rows = database.execute(
        "SELECT step, SUM(outcome = 'answered'),"
        " SUM(CASE WHEN outcome = 'answered' THEN found ELSE 0 END),"
        " SUM(CASE WHEN outcome = 'answered' THEN records ELSE 0 END),"
        " SUM(CASE WHEN outcome = 'asking' THEN asked ELSE 0 END)"
        " FROM sales_quote_lookups WHERE quote_id = ? GROUP BY step",
        (quote_id,),
    ).fetchall()
    return {step: Tally(*counts) for step, *counts in rows}


def records_since(database: sqlite3.Connection, since: float) -> int:
    """Known supplier records and uncertain attempts' maxima since `since`, every quote's."""
    row = database.execute(
        "SELECT COALESCE(SUM(supplier_records), 0) FROM sales_quote_lookups WHERE at >= ?",
        (since,),
    ).fetchone()
    return int(row[0])


def asking_now(database: sqlite3.Connection) -> int:
    """The room every lookup still waiting for its answer has claimed, every quote's."""
    row = database.execute(
        "SELECT COALESCE(SUM(asked), 0) FROM sales_quote_lookups WHERE outcome = 'asking'"
    ).fetchone()
    return int(row[0])


def still_asking(database: sqlite3.Connection, quote_id: str) -> bool:
    row = database.execute(
        "SELECT 1 FROM sales_quote_lookups WHERE quote_id = ? AND outcome = 'asking' LIMIT 1",
        (quote_id,),
    ).fetchone()
    return row is not None


def settle_interrupted(database: sqlite3.Connection) -> None:
    """At start: the lookups the last process was still asking end uncharged."""
    with transaction(database):
        database.execute(
            "UPDATE sales_quote_lookups SET outcome = 'uncharged', supplier_records = asked"
            " WHERE outcome = 'asking'"
        )


SEARCHES = frozenset({"companies", "people", "jobs"})
LOOKUPS = SEARCHES | {"work_emails", "phones", "enrichment"}


@dataclass(frozen=True)
class CoveredLookup:
    step: str
    most: int
    left: int


@dataclass(frozen=True)
class Accepted:
    quote_id: str
    who: str
    covers: tuple[CoveredLookup, ...]


def accepted(database: sqlite3.Connection, task: tasks.Task) -> list[Accepted]:
    """The paid, unsettled Sales quotes of `task`'s family (its root and their Subagents) whose
    campaign hasn't launched, oldest first."""
    family = [t.id for t in tasks.with_subagents(database, tasks.root(database, task).id)]
    marks = ",".join("?" for _ in family)
    rows = database.execute(
        "SELECT a.id FROM approvals a JOIN action_reviews r ON r.card_id = a.id"
        f" WHERE a.kind = 'sales.quote' AND a.status = 'sent' AND r.task_id IN ({marks})"
        " ORDER BY a.created_at, a.rowid",
        family,
    ).fetchall()
    held = set(atlas_balance.open_holds(database))
    found: list[Accepted] = []
    for (quote_id,) in rows:
        card = find_card(database, quote_id)
        if card is None or quote_id not in held or stackless_campaigns.launched(database, quote_id):
            continue
        counted = tallies(database, quote_id)
        covers: list[CoveredLookup] = []
        for line in cast(list[dict[str, Any]], card.payload.get("lines", [])):
            step, most = str(line["step"]), int(line["most"])
            if step not in LOOKUPS:
                continue
            tally = counted.get(step, Tally())
            used = tally.found if step in SEARCHES else tally.looked_up
            covers.append(CoveredLookup(step, most, max(most - used - tally.asking, 0)))
        if covers:
            found.append(Accepted(quote_id, str(card.payload.get("who", "")), tuple(covers)))
    return found
