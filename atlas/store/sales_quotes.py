"""Each lookup or search page Atlas asks inside an accepted Sales quote (`sales_quote_lookups`):
which of the quote's steps it serves, the room it claimed on that line before Atlas asked (a lookup
one, a search page its size), and how it ended: answered, with how many it found (a lookup one or
none, a search each result) and the records the supplier counted, which are what the rep was
charged; or uncharged, its answer lost or too late to take, which Esoteria absorbs. While asking,
its claim counts against the line, so lookups at once never pass it. A quote's tally per step is
read from them for its receipt; a miss or an empty search counts nothing and costs nothing. Across
every quote, known supplier records, uncertain attempts' maxima (`supplier_records`), and the
room still claimed are what the Profile's
Blitz share counts (`approvals.blitz_share`), a deleted chat's quotes' among them: lookups outlive
the chat their quote was paid in (`202610161200_…`). The quotes a task's family paid that still
cover lookups, with what is left of each step, are `accepted`, which a Subagent's assignment
names."""

import sqlite3
from dataclasses import dataclass
from typing import Any, cast

from atlas.store import atlas_balance, stackless_campaigns, tasks
from atlas.store.approvals import find_card
from atlas.store.db import transaction


@dataclass(frozen=True)
class Tally:
    """A step's answered lookups so far: how many, what they found, and the records counted; and
    the room the lookups still asking have claimed."""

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
    """The lookup still asking was answered: what it found and the records counted."""
    with transaction(database):
        database.execute(
            "UPDATE sales_quote_lookups SET outcome = 'answered', found = ?, records = ?,"
            " supplier_records = ?, at = ?"
            " WHERE id = ? AND outcome = 'asking'",
            (found, records, records, at, lookup_id),
        )


def uncharged(database: sqlite3.Connection, lookup_id: int, *, supplier_records: int = 0) -> None:
    """The lookup still asking ends uncharged: its answer was lost, or came too late to take;
    `supplier_records` reserves its known or maximum possible supplier usage without charging it."""
    with transaction(database):
        database.execute(
            "UPDATE sales_quote_lookups SET outcome = 'uncharged', supplier_records = ?"
            " WHERE id = ? AND outcome = 'asking'",
            (supplier_records, lookup_id),
        )


def tallies(database: sqlite3.Connection, quote_id: str) -> dict[str, Tally]:
    """The quote's lookups so far, by step."""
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
    """Whether a lookup inside the quote is still waiting for its answer."""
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


# A search's line counts what it found; every other lookup's counts each person looked up
# (`approvals.sales_quotes.STEPS`, which a test keeps these in step with). Only these steps look
# anything up; the rest of a quote is free work or bought at once.
SEARCHES = frozenset({"companies", "people", "jobs"})
LOOKUPS = SEARCHES | {"work_emails", "phones", "enrichment"}


@dataclass(frozen=True)
class CoveredLookup:
    """One step an accepted quote covers: its most, and what is left of it now (less what was
    used and what lookups still asking have claimed)."""

    step: str
    most: int
    left: int


@dataclass(frozen=True)
class Accepted:
    """A Sales quote the user paid for a task that still covers lookups: who it's for and each
    step it covers."""

    quote_id: str
    who: str
    covers: tuple[CoveredLookup, ...]


def accepted(database: sqlite3.Connection, task: tasks.Task) -> list[Accepted]:
    """The paid, unsettled Sales quotes of `task`'s family (its root and their Subagents) whose
    campaign hasn't launched, oldest first, read from the server's records: the quotes
    `approvals.sales_quotes.covering` checks each lookup against. [] when there is none."""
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
