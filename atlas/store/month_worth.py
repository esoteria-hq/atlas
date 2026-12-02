"""What a month's work is worth (.scratch/brand-v5/spec.md, Worth): Home's month line, What Atlas
did's doors and each routine's worth on Routines. Only cards that went out count (sent, decided in
the month); each deal counts once, at its latest amount (the worth kept with its newest card that
went out, the rep's own figure where they gave one), summed in each book and in each currency on
its own, never converted or added across currencies. A rep's figure on a card no deal is behind
counts on its own, once. Answers are the rep's own chat and Compose runs that finished in the
month. Months are the rep's calendar months, in the zone the caller gives. No network and no
model."""

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, tzinfo

from atlas.store import card_worth
from atlas.store.auto_review_blocks import RETRIED_IN_ITS_RUN
from atlas.store.card_recipients import KEEPS_WITH_ATLAS
from atlas.store.lifecycles import APPROVALS
from atlas.store.worth import Book, amount_words, book_named

_LABEL = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")
# How many deals a figure names before "and N more".
_NAMED = 3

# The cards a routine's runs proposed (`{runs}` picks the routines): in the session of a run or of
# any task delegated under it, or bound to one of those tasks as an action it reviewed or requested.
_ROUTINE_CARDS = """
WITH RECURSIVE tree(id) AS (
    SELECT task_id FROM routine_runs WHERE {runs} AND task_id IS NOT NULL
    UNION SELECT tasks.id FROM tasks JOIN tree ON tasks.parent_id = tree.id
)
SELECT approvals.id FROM approvals JOIN tasks ON tasks.session_id = approvals.session_id
    WHERE tasks.id IN tree
UNION SELECT card_id FROM action_reviews WHERE task_id IN tree
UNION SELECT action_id FROM requested_actions WHERE task_id IN tree
"""


# An Auto Review card's kind (`tools.auto_review_gate.KIND`).
AUTO_REVIEW = "auto_review.action"
# The decided cards (`a`) What Atlas did lists (`trail_cards.decided_cards`): sent, failed or may
# have gone. An Auto Review card's yes is the card it held, which says what it did; or, for a call
# only Atlas's run makes, that call's own receipt once the run made it (`trail_reviewed`).
DECIDED = (
    f"a.status IN {APPROVALS.sql('send_ended')}"
    " AND NOT (a.kind = ? AND (json_extract(a.payload, '$.holds') IS NOT NULL"
    " OR json_extract(a.payload, '$.tool') IN (SELECT value FROM json_each(?))))"
)
DECIDED_PARAMS = (AUTO_REVIEW, json.dumps(sorted(RETRIED_IN_ITS_RUN)))
# The month's answers: decided cards that went with no Grow or Save figure, the cards whose tag
# reads Answer. A chat reply is none (the user, 2026-11-06: "25 answers" counted every chat turn).
# A card on a financial benefit reads that benefit's figure, as its tag does (`financial.views`,
# FinancialLine's `hasFigure`); only one not yet valued reads the figure kept when it was proposed
# (live 2026-11-06 the Answers door read 3 while its list, by the tags, held none). A card that
# changed only what the user keeps with Atlas (a Rolodex delete) is none: it answered nobody.
ANSWERED = (
    f"a.status = 'sent' AND NOT {KEEPS_WITH_ATLAS}"
    " AND CASE WHEN EXISTS (SELECT 1 FROM financial_cards f"
    " WHERE f.card_key = 'approval:' || a.id AND f.outcome_id IS NOT NULL)"
    " THEN NOT EXISTS (SELECT 1 FROM financial_cards f"
    " JOIN financial_outcomes o ON o.id = f.outcome_id WHERE f.card_key = 'approval:' || a.id"
    " AND f.eligible = 1 AND o.book IN ('grow', 'save') AND o.amount_cents IS NOT NULL"
    " AND o.currency IS NOT NULL)"
    " ELSE NOT EXISTS (SELECT 1 FROM card_worth w WHERE w.card_id = a.id"
    f" AND {card_worth.shown_figure_condition('w')}) END"
)


@dataclass(frozen=True)
class Month:
    """One of the rep's calendar months: its label ("2026-10") and its bounds, start included."""

    label: str
    start: float
    end: float


@dataclass(frozen=True)
class Figure:
    """What went out in one book and one currency is worth: whole cents of `currency` (ISO 4217),
    the deals it rests on in a few words ("Acme pilot and Globex renewal") and how it adds up."""

    book: Book
    currency: str
    amount_cents: int
    basis: str
    how: str


def month_of(label: str | None, *, now: float, zone: tzinfo) -> Month:
    """The month `label` names ("2026-10"), or the one `now` falls in, as the rep's clock in
    `zone` keeps it; ValueError when `label` names no month."""
    if label is None:
        today = datetime.fromtimestamp(now, zone)
        year, month = today.year, today.month
    else:
        named = _LABEL.fullmatch(label)
        if named is None:
            raise ValueError(f"{label!r} isn't a month such as '2026-10'.")
        year, month = int(named[1]), int(named[2])
    following = (year + 1, 1) if month == 12 else (year, month + 1)
    return Month(
        label=f"{year:04d}-{month:02d}",
        start=datetime(year, month, 1, tzinfo=zone).timestamp(),
        end=datetime(*following, 1, tzinfo=zone).timestamp(),
    )


def went_out(
    database: sqlite3.Connection,
    month: Month,
    *,
    routine_id: str | None = None,
    every_routine: bool = False,
) -> list[Figure]:
    """What the cards that went out in `month` are worth (only those `routine_id`'s runs proposed,
    when given; with `every_routine`, those any routine's runs proposed, switched off or deleted
    since): one figure per book and currency, dollars first, Grow before Save. A deal counts once,
    in the book and at the amount kept with its newest card that went out."""
    only = ""
    if routine_id is not None:
        only = "AND a.id IN (" + _ROUTINE_CARDS.format(runs="routine_id = ?") + ")"
    elif every_routine:
        only = "AND a.id IN (" + _ROUTINE_CARDS.format(runs="1") + ")"
    # A rep's figure on a card with a deal is that deal's amount; on one without, its own.
    rows = database.execute(
        "SELECT COALESCE(w.deal_id, 'card:' || w.card_id), w.amount_cents, w.currency, w.book,"
        " w.basis FROM approvals a JOIN card_worth w ON w.card_id = a.id"
        f" WHERE {card_worth.shown_figure_condition('w')}"
        f" AND a.status = 'sent' AND a.decided_at >= ? AND a.decided_at < ? {only}"
        " ORDER BY a.decided_at DESC, a.created_at DESC, a.rowid DESC",
        (month.start, month.end, *([routine_id] if routine_id is not None else [])),
    ).fetchall()
    latest: dict[str, tuple[int, str, Book, str]] = {}
    cards: dict[tuple[Book, str], int] = {}
    for deal_id, cents, currency, book, basis in rows:
        if deal_id not in latest:
            latest[deal_id] = (int(cents), str(currency), book_named(book) or "grow", str(basis))
        kept = latest[deal_id]
        cards[(kept[2], kept[1])] = cards.get((kept[2], kept[1]), 0) + 1
    books: dict[tuple[Book, str], list[tuple[int, str]]] = {}
    for cents, currency, book, basis in latest.values():
        books.setdefault((book, currency), []).append((cents, basis))
    return [
        _figure(book, currency, sorted(deals, key=lambda deal: -deal[0]), cards[(book, currency)])
        for (book, currency), deals in sorted(books.items(), key=lambda item: _order(*item[0]))
    ]


def answers(database: sqlite3.Connection, month: Month) -> int:
    """How many cards went in `month` with no money to point to: its answers, the same cards What
    Atlas did's Answers door lists."""
    (count,) = database.execute(
        "SELECT COUNT(*) FROM approvals a JOIN sessions s ON s.id = a.session_id"
        f" WHERE {DECIDED} AND {ANSWERED}"
        " AND COALESCE(a.decided_at, a.created_at) >= ?"
        " AND COALESCE(a.decided_at, a.created_at) < ?",
        (*DECIDED_PARAMS, month.start, month.end),
    ).fetchone()
    return int(count)


def _figure(book: Book, currency: str, deals: list[tuple[int, str]], cards: int) -> Figure:
    names = [basis for _, basis in deals]
    shown = names if len(names) <= _NAMED + 1 else [*names[:_NAMED], f"{len(names) - _NAMED} more"]
    priced = " and ".join(
        ", ".join(each)
        for each in _last_two([f"{b} {amount_words(c, currency)}" for c, b in deals])
    )
    drafts = "1 draft" if cards == 1 else f"{cards} drafts"
    return Figure(
        book=book,
        currency=currency,
        amount_cents=sum(cents for cents, _ in deals),
        basis=" and ".join(", ".join(each) for each in _last_two(shown)),
        how=f"{priced}, from {drafts} that went out; each deal counted once, at its latest amount",
    )


def _last_two(words: list[str]) -> list[list[str]]:
    """["a", "b", "c"] as [["a", "b"], ["c"]]: what joins with a comma, then what with "and"."""
    return [words[:-1], words[-1:]] if len(words) > 1 else [words]


def _order(book: Book, currency: str) -> tuple[bool, str, bool]:
    return (currency != "USD", currency, book != "grow")
