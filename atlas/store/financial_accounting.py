"""Append financial allocations, stage progress and signed adjustments without replay credit."""

import hashlib
import json
import sqlite3
from collections.abc import Collection
from decimal import Decimal
from typing import Any, NamedTuple

from atlas.source_refs import read_sources
from atlas.store import financial_timing
from atlas.store.financial_models import Assessment, Realization
from atlas.store.financial_numbers import minor_units_in, numbers_in
from atlas.tool_names import current_name

_STAGE = {"secured": 1, "earned": 2, "received": 3}


def recognize(
    database: sqlite3.Connection, outcome: str, finding: Assessment, now: float, session: str
) -> None:
    """Called in the assessment transaction, after evidence and revision checks. A stage reports
    the cumulative value of one portion; a correction/reversal reports a signed adjustment."""
    limit = finding.amount.aggregate() if finding.amount else None
    for event in finding.realizations:
        if (
            limit is None
            and not event.corrects_event
            and (event.stage not in {"correction", "reversal"} or event.amount_cents > 0)
        ):
            raise ValueError("Recognition needs a supported finite financial allocation.")
        encoded = event.model_dump_json()
        if _already_recognized(database, outcome, event):
            continue
        if event.effective_at is not None and event.effective_at > now:
            raise ValueError("Future financial evidence cannot already be realized.")
        if finding.identity and finding.identity.resource not in " ".join(
            e.quote for e in event.evidence
        ):
            raise ValueError("Recognition evidence must identify the same financial resource.")
        _financial_source_proof(database, session, event)
        _monetary_passage(event)
        if event.event_id.startswith("timing:"):
            raise ValueError("Recognition identifiers starting with timing: are reserved.")
        if event.corrects_event:
            financial_timing.correct(database, outcome, event, now, session)
            continue
        _recurring_portion(database, outcome, finding, event)
        amount = _delta(database, outcome, event)
        total = database.execute(
            "SELECT COALESCE(SUM(amount_cents),0) FROM financial_ledger WHERE outcome_id=?",
            (outcome,),
        ).fetchone()[0]
        if not 0 <= total + amount <= (limit if limit is not None else total):
            raise ValueError(
                "Recognition would exceed the supported benefit or reverse unrecognized money."
            )
        proof = hashlib.sha256(
            json.dumps(
                [
                    sorted(" ".join(e.quote.casefold().split()) for e in event.evidence),
                    event.effective_at,
                    event.amount_cents,
                ]
            ).encode()
        ).hexdigest()
        duplicate = database.execute(
            "SELECT allocation FROM financial_ledger WHERE outcome_id=? AND proof_key=?",
            (outcome, proof),
        ).fetchone()
        if duplicate:
            if duplicate[0] != event.allocation or amount != 0:
                raise ValueError("Cite distinct scoped evidence for separate financial portions.")
            proof = None
        book = finding.category
        currency = finding.amount.currency if finding.amount else ""
        if amount < 0:
            original = database.execute(
                "SELECT book,currency FROM financial_ledger WHERE outcome_id=? AND allocation=?"
                " AND amount_cents>0 ORDER BY rowid DESC LIMIT 1",
                (outcome, event.allocation),
            ).fetchone()
            if original:
                book, currency = original
        database.execute(
            "INSERT INTO financial_ledger(outcome_id,event_id,amount_cents,effective_at,"
            "observed_at,stage,evidence,allocation,finding,book,currency,proof_key,session_id) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                outcome,
                event.event_id,
                amount,
                event.effective_at,
                now,
                event.stage,
                json.dumps([e.model_dump() for e in event.evidence]),
                event.allocation,
                encoded,
                book,
                currency,
                proof,
                session,
            ),
        )


def _delta(database: sqlite3.Connection, outcome: str, event: Realization) -> int:
    rows = database.execute(
        "SELECT amount_cents,stage FROM financial_ledger WHERE outcome_id=? AND "
        "allocation=? ORDER BY rowid",
        (outcome, event.allocation),
    ).fetchall()
    current = sum(row[0] for row in rows)
    if event.stage in {"correction", "reversal"}:
        if not rows or current + event.amount_cents < 0:
            raise ValueError(
                "An adjustment must refer to a previously recognized financial portion."
            )
        return event.amount_cents
    if not rows:
        ambiguous = database.execute(
            "SELECT 1 FROM financial_ledger WHERE outcome_id=? AND allocation!=? "
            "AND amount_cents=? AND stage IN ('secured','earned','received') LIMIT 1",
            (outcome, event.allocation, event.amount_cents),
        ).fetchone()
        canonical = database.execute(
            "SELECT assessment FROM financial_outcomes WHERE id=?", (outcome,)
        ).fetchone()
        finding = Assessment.model_validate_json(canonical[0])
        recurring = bool(finding.amount and finding.amount.cadence != "once")
        if ambiguous and not recurring:
            raise ValueError(
                "Resolve the existing financial portion before changing its allocation or stage."
            )
    latest_stage = max((_STAGE.get(row[1], 0) for row in rows), default=0)
    if _STAGE[event.stage] < latest_stage:
        return 0
    if rows and event.amount_cents != current:
        raise ValueError(
            "Changed portion amounts require an explicit correction, not a stage change."
        )
    return event.amount_cents - current


def _monetary_passage(event: Realization) -> None:
    if event.evidence_divisor == 100 and not minor_units_in(
        (e.quote for e in event.evidence), Decimal(abs(event.amount_cents))
    ):
        raise ValueError("Minor-unit realization needs cited source denomination evidence.")
    values = {v / event.evidence_divisor for v in numbers_in(e.quote for e in event.evidence)}
    if Decimal(abs(event.amount_cents)) / 100 not in values:
        raise ValueError(
            "Realization evidence must support the stated amount of the financial portion."
        )


class InPlay(NamedTuple):
    """A benefit's money still in play, in its book and currency, in minor units."""

    book: str
    currency: str
    cents: int


# The Atlas cards (execution cards) whose own work prepared an approval card carrying finite money
# (`execution_cards.reviews`, walked up from each approval card: its task's ancestors, and the
# card a follow-up task belongs to). A helper's draft it withdrew to report back is not one.
# `up` keeps the approval card each task was walked from, so `_WORK` can name each card's work.
_DRAFTED_WORK = (
    "up(card,id) AS ("
    "SELECT d.card_id,r.task_id FROM financial_cards d JOIN financial_outcomes o ON "
    "o.id=d.outcome_id JOIN action_reviews r ON r.card_id=d.card_id JOIN approvals a ON "
    "a.id=d.card_id JOIN tasks t ON t.id=r.task_id WHERE d.kind='approval' AND d.eligible=1 "
    "AND d.suppressed=0 AND o.aggregate_cents IS NOT NULL AND o.book!='answer' "
    "AND NOT (t.parent_id IS NOT NULL AND a.status='dismissed') "
    "UNION SELECT up.card,t.parent_id FROM tasks t JOIN up ON t.id=up.id "
    "WHERE t.parent_id IS NOT NULL), "
    "drafted(card) AS (SELECT id FROM up UNION "
    "SELECT execution_id FROM execution_followups WHERE task_id IN (SELECT id FROM up))"
)
# The cards set aside: a draft the user dismissed or Atlas withdrew or replaced, a failed one the
# user was done with, and an Atlas card the user dismissed (or Atlas withdrew).
_SET_ASIDE = (
    "set_aside(card) AS (SELECT id FROM approvals WHERE status='dismissed' UNION "
    "SELECT card_id FROM failed_card_dismissals UNION "
    "SELECT task_id FROM execution_attention WHERE declined=1)"
)
# The cards whose benefit counts (`in_play`).
_COUNTING = (
    "counting(card,kind,outcome) AS (SELECT c.card_id,c.kind,c.outcome_id FROM financial_cards c "
    "WHERE c.eligible=1 AND c.suppressed=0 AND c.card_id NOT IN (SELECT card FROM set_aside) "
    "AND (c.kind='approval' OR c.card_id NOT IN (SELECT card FROM drafted)))"
)
# Each counting card's benefit and, for an approval card a piece of work prepared, that work:
# `_DRAFTED_WORK`'s walk to its root task, or the Atlas card a follow-up task belongs to.
_WORK = (
    "SELECT c.outcome,w.work,a.created_at FROM counting c LEFT JOIN approvals a ON a.id=c.card "
    "LEFT JOIN (SELECT up.card,COALESCE(e.execution_id,up.id) AS work FROM up JOIN tasks t ON "
    "t.id=up.id AND t.parent_id IS NULL LEFT JOIN execution_followups e ON e.task_id=up.id) w "
    "ON c.kind='approval' AND w.card=c.card"
)


def in_play(database: sqlite3.Connection) -> dict[str, InPlay]:
    """The money still in play, by benefit id: every total and every card's in-play figure reads
    it, so Home's waiting line and its money line never count one deal differently. A benefit is
    counted once while any card of it counts: an approval card while it may still go or has gone
    (waiting, sending, sent, unknown, or failed with Try again); the Atlas card of a piece of work
    only when the work prepared no approval card carrying finite money, because the result it
    reports is what those approval cards bring about, already counted under them
    (`2026-10-25-a-draft-and-the-work-that-prepared-it-count-once.md`). A card set aside counts
    no more: a draft the user dismissed or Atlas withdrew or replaced, a failed one the user was
    done with, an Atlas card the user dismissed; and a dismissed draft still marks its work as
    having prepared one, so the work's own figure doesn't count in its place. Approval cards one
    piece of work prepared, on benefits with the same book, currency and amount in play, count
    once: the benefit of the earliest card stands for them, and a benefit with a counting card
    from anywhere else stays counted on its own. A finished goal, an answer and an unknown amount
    put nothing in play."""
    # The benefits with a card counting are found in one pass over the cards: financial_cards has
    # no index by benefit, and a look per benefit took a second on 1,740 (live 2026-11-11).
    common = f"WITH RECURSIVE {_DRAFTED_WORK}, {_SET_ASIDE}, {_COUNTING} "
    # Only the finding's goal_status, read where it is kept (absent, the model's default: active):
    # parsing every finding for it was most of each look's 20 ms on 400 (ESO-185).
    rows = database.execute(
        f"{common}SELECT o.id,o.book,o.currency,o.aggregate_cents,"
        "COALESCE((SELECT SUM(l.amount_cents) FROM financial_ledger l WHERE l.outcome_id=o.id),0),"
        "COALESCE(json_extract(o.assessment,'$.goal_status'),'active') "
        "FROM financial_outcomes o WHERE o.aggregate_cents IS NOT NULL AND "
        "o.book!='answer' AND o.id IN (SELECT outcome FROM counting)"
    ).fetchall()
    found: dict[str, InPlay] = {}
    for outcome, book, currency, amount, realized, goal_status in rows:
        remaining = max(0, amount - realized) if goal_status == "active" else 0
        if remaining:
            found[outcome] = InPlay(book, currency, remaining)
    return _once_per_work(found, database.execute(f"{common}{_WORK}").fetchall())


def _once_per_work(
    found: dict[str, InPlay], cards: list[tuple[str, str | None, float | None]]
) -> dict[str, InPlay]:
    """`found` with the benefits one piece of work's approval cards put equally in play counted
    once (live 2026-11-18: a reply and a Linear comment on one $70,000 pilot made it $140,000)."""
    works: dict[str, dict[str | None, float]] = {}
    for outcome, work, created in cards:
        if outcome in found:
            held = works.setdefault(outcome, {})
            held[work] = min(held.get(work, float("inf")), created or 0.0)
    alike: dict[tuple[str, InPlay], list[tuple[float, str]]] = {}
    for outcome, held in works.items():
        for work, created in held.items():
            if work is not None:
                alike.setdefault((work, found[outcome]), []).append((created, outcome))
    for benefits in alike.values():
        kept = min(benefits)[1]
        for _, outcome in benefits:
            if outcome != kept and len(works[outcome]) == 1:
                del found[outcome]
    return found


def figures(
    database: sqlite3.Connection,
    start: float,
    end: float,
    counted: dict[str, InPlay] | None = None,
    among: Collection[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """What is in play across all periods (`in_play`, or `counted` when the reader has it), and
    net realization in the user's month; with `among`, realization of those benefits only."""
    potential: dict[tuple[str, str], int] = {}
    for book, currency, remaining in (in_play(database) if counted is None else counted).values():
        potential[(book, currency)] = potential.get((book, currency), 0) + remaining
    only = "" if among is None else f"AND l.outcome_id IN ({','.join('?' * len(among))}) "
    realized = database.execute(
        "SELECT l.book,l.currency,SUM(l.amount_cents) FROM financial_ledger l "
        "WHERE l.effective_at>=? AND "
        f"l.effective_at<? {only}"
        "GROUP BY l.book,l.currency HAVING SUM(l.amount_cents)!=0 ORDER BY l.book,l.currency",
        (start, end, *(among or ())),
    ).fetchall()
    return (
        [dict(book=b, currency=c, amount_cents=a) for (b, c), a in sorted(potential.items())],
        [dict(book=b, currency=c, amount_cents=a) for b, c, a in realized],
    )


def _financial_source_proof(database: sqlite3.Connection, session: str, event: Realization) -> None:
    for evidence in event.evidence:
        raw = database.execute(
            "SELECT refs FROM financial_evidence WHERE session_id=? AND call_id=?",
            (session, evidence.source),
        ).fetchone()
        refs = read_sources(raw[0]) if raw else ()
        if evidence.source in {"card", "context", "user", "profile"} or not any(
            r.tool
            # A source kept before its tool was renamed counts as the tool's now.
            and current_name(r.tool)
            not in {
                "SearchFinancialFindings",
                "SearchPastChats",
                "ReadTranscript",
                "GetDynamicTools",
                "WebSearch",
            }
            and (r.resource or (r.kind == "financial account" and r.connection_id))
            for r in refs
        ):
            raise ValueError("Realization needs independently retrieved financial source proof.")


def _recurring_portion(
    database: sqlite3.Connection, outcome: str, finding: Assessment, event: Realization
) -> None:
    amount = finding.amount
    if not amount or amount.cadence == "once" or event.stage in {"correction", "reversal"}:
        return
    start, end = event.coverage_start, event.coverage_end
    if start is None or end is None or end <= start:
        raise ValueError("A recurring financial portion needs explicit coverage dates.")
    if (
        amount.period_start is None
        or amount.period_end is None
        or start < amount.period_start
        or end > amount.period_end
    ):
        raise ValueError("The portion must lie within supported finite financial coverage.")
    rows = database.execute(
        "SELECT allocation,finding FROM financial_ledger WHERE outcome_id=? AND amount_cents>0 "
        "AND stage IN ('secured','earned','received')",
        (outcome,),
    ).fetchall()
    for allocation, encoded in rows:
        prior = Realization.model_validate_json(encoded)
        if allocation == event.allocation:
            if (prior.coverage_start, prior.coverage_end) != (start, end):
                raise ValueError("A stage change must preserve its financial portion's coverage.")
        elif (
            prior.coverage_start is None
            or prior.coverage_end is None
            or (start < prior.coverage_end and end > prior.coverage_start)
        ):
            raise ValueError("Overlapping recurring periods must reuse the same financial portion.")


def _already_recognized(database: sqlite3.Connection, outcome: str, event: Realization) -> bool:
    prior = database.execute(
        "SELECT finding FROM financial_ledger WHERE outcome_id=? AND event_id=?",
        (outcome, event.event_id),
    ).fetchone()
    if not prior:
        return False
    previous = Realization.model_validate_json(prior[0])
    if previous.model_dump(exclude={"evidence", "evidence_divisor"}) != event.model_dump(
        exclude={"evidence", "evidence_divisor"}
    ):
        raise ValueError("A recognized event is immutable; submit an evidenced adjustment.")
    return True
