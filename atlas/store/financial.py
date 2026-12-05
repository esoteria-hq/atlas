"""Durable prepared-card research requests and canonical, deduplicated financial benefits.

No model or network calls live here. Authored revisions enter through database triggers; checked
findings replace only the revision they researched. Money remains in integer minor units.
"""

import json
import sqlite3
from typing import Any, get_args

from atlas.source_refs import SourceRef
from atlas.store import (
    chat_areas,
    financial_accounting,
    financial_corrections,
    financial_evidence,
    financial_sources,
    payment_tags,
    review_visibility,
)
from atlas.store.db import transaction
from atlas.store.financial_models import FORGOTTEN_QUOTE, AmountInputs, Assessment
from atlas.store.financial_refresh import FOLLOWED
from atlas.store.financial_words import said_to_you, worked_out
from atlas.store.money_lifecycles import FINANCIAL_CARDS
from atlas.store.month_worth import Month
from atlas.work_areas import WorkArea


def request(database: sqlite3.Connection, key: str) -> dict[str, Any] | None:
    cursor = database.execute("SELECT * FROM financial_cards WHERE card_key=?", (key,))
    row = cursor.fetchone()
    return dict(zip([c[0] for c in cursor.description], row, strict=True)) if row else None


def due(database: sqlite3.Connection, now: float) -> list[dict[str, Any]]:
    """Up to four requests whose research can start now. A card still being prepared holds no
    slot and is due on the first look after its preparation ends, whatever the clock says."""
    rows = database.execute(
        "SELECT card_key,kind,card_id FROM financial_cards "
        f"WHERE state IN {FINANCIAL_CARDS.sql('due')} AND retry_at<=? ORDER BY updated_at,card_key",
        (now,),
    ).fetchall()
    ready = [
        key
        for key, kind, card_id in rows
        if not _preparing(database, kind, card_id)
        and not _waits_for_coordinator(database, kind, card_id)
    ]
    return [found for key in ready[:4] if (found := request(database, key))]


def _waits_for_coordinator(database: sqlite3.Connection, kind: str, card_id: str) -> bool:
    """A card of background work the Coordinator hasn't shown: valued only once it is, never
    when it drops it (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md)."""
    from atlas.store import coordinator_reports

    if kind == "approval":
        return review_visibility.held(database, card_id)
    return kind == "execution" and coordinator_reports.holds(database, card_id)


def _preparing(database: sqlite3.Connection, kind: str, card_id: str) -> bool:
    """An approval card whose preparing step is still running, a requested receipt not; or an
    Atlas card not yet shown, whose money is worked out only once the user sees it
    (.scratch/proactivity/spec.md, the money label)."""
    if kind == "execution":
        shown = database.execute(
            "SELECT visible FROM execution_cards WHERE task_id=?", (card_id,)
        ).fetchone()
        return not (shown and shown[0])
    return (
        kind == "approval"
        and review_visibility.internal(database, card_id)
        and database.execute(
            "SELECT 1 FROM requested_actions WHERE action_id=?", (card_id,)
        ).fetchone()
        is None
    )


def start(database: sqlite3.Connection, key: str, revision: int, session: str, now: float) -> bool:
    """Atomically claim a current pending revision; stopped/internal work cannot be claimed, but a
    requested action Home has shown as a Result can (`results_shown`)."""
    with transaction(database):
        found = request(database, key)
        if (
            found
            and found["kind"] == "approval"
            and review_visibility.internal(database, found["card_id"])
        ):
            receipt = database.execute(
                "SELECT shown_at FROM requested_actions WHERE action_id=?", (found["card_id"],)
            ).fetchone()
            if receipt is None:
                # A card still being prepared stays pending, due again once its preparation ends.
                return False
            if receipt[0] is None:
                database.execute(
                    "UPDATE financial_cards SET state='ignored',eligible=0 WHERE card_key=?", (key,)
                )
                return False
        if found and financial_evidence.stopped(database, found["kind"], found["card_id"]):
            database.execute("UPDATE financial_cards SET state='stopped' WHERE card_key=?", (key,))
            return False
        return (
            database.execute(
                "UPDATE financial_cards SET state='researching',session_id=?,attempts=attempts+1,"
                "updated_at=?,observation_cursor=(SELECT COALESCE(MAX(rowid),0) "
                "FROM proactive_observations),"
                "basis_versions=(SELECT json_group_object(id,revision) FROM financial_outcomes) "
                f"WHERE card_key=? AND revision=? AND state IN {FINANCIAL_CARDS.sql('due')}",
                (session, now, key, revision),
            ).rowcount
            == 1
        )


def never_shown(database: sqlite3.Connection, card_id: str) -> None:
    """An approval card no list will ever show (the record of a skill the review saved itself):
    its money check, queued as it was made, is set aside as an unshown requested action's is."""
    with transaction(database):
        database.execute(
            "UPDATE financial_cards SET state='ignored',eligible=0"
            " WHERE card_key=? AND state IN ('pending','retry')",
            ("approval:" + card_id,),
        )


def results_shown(database: sqlite3.Connection, card_ids: list[str], now: float) -> None:
    """Home showed these requested actions as Results: each one's money research is due like a
    shown card's, through the same queue (`due`), once; showing one again changes nothing
    (docs/adr/2026-11-01-the-money-label-runs-only-on-shown-cards.md, amended)."""
    if not card_ids:
        return
    with transaction(database):
        database.execute(
            f"UPDATE requested_actions SET shown_at=? WHERE shown_at IS NULL "
            f"AND action_id IN ({_marks(card_ids)})",
            (now, *card_ids),
        )
        # Set aside while nobody saw it; the queue picks it up from here.
        database.execute(
            f"UPDATE financial_cards SET state='pending',eligible=1,retry_at=0,updated_at=? "
            f"WHERE kind='approval' AND state='ignored' AND card_id IN ({_marks(card_ids)})",
            (now, *card_ids),
        )


def fail(database: sqlite3.Connection, session: str, reason: str, now: float) -> None:
    """Retain previous findings and back off the active attempt; block after six failures."""
    with transaction(database):
        found = database.execute(
            "SELECT kind,card_id FROM financial_cards WHERE session_id=? AND state='researching'",
            (session,),
        ).fetchone()
        if found and financial_evidence.stopped(database, found[0], found[1]):
            database.execute(
                "UPDATE financial_cards SET state='stopped',error=? WHERE session_id=?",
                ("The original work was stopped.", session),
            )
            return
        database.execute(
            "UPDATE financial_cards SET state=CASE WHEN attempts>=6 THEN 'blocked' ELSE "
            "'retry' END,"
            "error=?,retry_at=?+MIN(3600,30*(1<<attempts)) WHERE session_id=? AND "
            "state='researching'",
            (reason[:2000], now, session),
        )


def submit(database: sqlite3.Connection, session: str, assessment: Assessment, now: float) -> None:
    """Commit checked evidence, canonical valuation and append-only credit atomically or raise."""
    with transaction(database):
        row = database.execute(
            "SELECT card_key,revision,eligible,outcome_id FROM financial_cards WHERE session_id=? "
            "AND state='researching'",
            (session,),
        ).fetchone()
        if row is None:
            raise ValueError("This assessment is stale or has no active prepared-card request.")
        key, revision, eligible, before = row
        financial_evidence.fence(database, session)
        financial_evidence.check(database, session, assessment)
        if refused := _refused_on_its_card(database, key, assessment):
            raise ValueError(refused)
        if stale := financial_evidence.waiting_to_reconnect(database, session):
            assessment = _out_of_date(assessment, stale)
        outcome, identity = financial_evidence.identity(database, key, session, assessment)
        prior = database.execute(
            "SELECT book,currency,revision,closed,assessment FROM financial_outcomes WHERE id=?",
            (outcome,),
        ).fetchone()
        basis = request(database, key)
        versions: dict[str, int] = json.loads(basis["basis_versions"]) if basis else {}
        if prior and versions.get(outcome) != prior[2]:
            raise ValueError(
                "A newer finding changed this financial benefit; research the current version."
            )
        # The user's figure goes with the card to the benefit research finds it is part of.
        financial_corrections.carry(database, key, before, outcome, identity)
        assessment = financial_corrections.preserve(database, outcome, assessment)
        if prior and assessment.amount and prior[1] not in (None, assessment.amount.currency):
            raise ValueError("An existing benefit cannot change currency without reconciliation.")
        if prior and prior[0] != assessment.category:
            _reassessing_its_own(basis, outcome, revision)
        shared = _shared_figure(database, key, outcome, assessment.category)
        if shared and (assessment.amount is None or not eligible):
            assessment = assessment.model_copy(update={"amount": shared})
        amount = assessment.amount if eligible or shared else None
        if (
            prior
            and prior[3]
            and assessment.goal_status == "active"
            and not assessment.reopen_evidence
        ):
            previous = Assessment.model_validate_json(prior[4])
            assessment = assessment.model_copy(update={"goal_status": previous.goal_status})
        database.execute(
            "INSERT INTO financial_outcomes(id,identity,assessment,amount_cents,"
            "aggregate_cents,currency,book,updated_at,source_session) "
            "VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "assessment=excluded.assessment,"
            "amount_cents=excluded.amount_cents,aggregate_cents=excluded.aggregate_cents,"
            "currency=COALESCE(excluded.currency,financial_outcomes.currency),book=excluded.book,"
            "revision=revision+1,updated_at=excluded.updated_at,source_session=excluded.source_session",
            (
                outcome,
                identity,
                assessment.model_dump_json(),
                amount.cents() if amount else None,
                amount.aggregate() if amount else None,
                amount.currency if amount else None,
                assessment.category,
                now,
                session,
            ),
        )
        if eligible:
            financial_accounting.recognize(database, outcome, assessment, now, session)
        assessment = _achieved(database, outcome, assessment, amount)
        encoded = assessment.model_dump_json()
        database.execute(
            "UPDATE financial_outcomes SET closed=?,assessment=? WHERE id=?",
            (assessment.goal_status != "active", encoded, outcome),
        )
        database.execute(
            "INSERT INTO "
            "financial_assessments(card_key,revision,assessment,created_at,session_id,outcome_id)"
            " VALUES(?,?,?,?,?,?)",
            (key, revision, encoded, now, session, outcome),
        )
        database.execute(
            "UPDATE financial_cards SET "
            "state='assessed',assessment=?,assessed_revision=?,outcome_id=?,"
            "error=NULL,updated_at=? WHERE card_key=? AND revision=?",
            (encoded, revision, outcome, now, key, revision),
        )


def _refused_on_its_card(
    database: sqlite3.Connection, key: str, assessment: Assessment
) -> str | None:
    """Why `assessment` can't stand on the approval card `key` names (a payment's tag,
    `payment_tags.refusal`); None when it can, and for an Atlas card."""
    found = database.execute(
        "SELECT a.kind,a.payload FROM financial_cards f JOIN approvals a ON a.id=f.card_id "
        "WHERE f.card_key=? AND f.kind='approval'",
        (key,),
    ).fetchone()
    return payment_tags.refusal(found[0], json.loads(found[1]), assessment) if found else None


def submitted(database: sqlite3.Connection, session: str) -> bool:
    """Whether this research session's findings were recorded (`submit` committed)."""
    return (
        database.execute(
            "SELECT 1 FROM financial_assessments WHERE session_id=? LIMIT 1", (session,)
        ).fetchone()
        is not None
    )


def _reassessing_its_own(card: dict[str, Any] | None, outcome: str, revision: int) -> None:
    """A benefit changes category only when its own card's goal was reassessed."""
    if not (
        card
        and card["outcome_id"] == outcome
        and card["assessed_revision"] is not None
        and revision > card["assessed_revision"]
    ):
        raise ValueError(
            "Conflicting category for the same financial benefit needs current-goal reassessment."
        )


def _shared_figure(
    database: sqlite3.Connection, key: str, outcome: str, category: str
) -> AmountInputs | None:
    """The figure another card's research found for this benefit: a finding with no figure of its
    own adds no money and erases none (live 2026-11-06 one email's "no additional amount" wiped
    the Acme pilot's $40,000 from every Acme card)."""
    found = database.execute(
        "SELECT o.assessment FROM financial_outcomes o WHERE o.id=? AND o.book=? AND "
        "o.amount_cents IS NOT NULL AND EXISTS (SELECT 1 FROM financial_cards c WHERE "
        "c.outcome_id=o.id AND c.card_key!=?)",
        (outcome, category, key),
    ).fetchone()
    return Assessment.model_validate_json(found[0]).amount if found else None


def _achieved(
    database: sqlite3.Connection, outcome: str, assessment: Assessment, amount: AmountInputs | None
) -> Assessment:
    """The finding, achieved once the money recognized for it covers its whole amount."""
    aggregate = amount.aggregate() if amount else None
    credited = database.execute(
        "SELECT COALESCE(SUM(amount_cents),0) FROM financial_ledger WHERE outcome_id=?",
        (outcome,),
    ).fetchone()[0]
    if aggregate is not None and aggregate < credited:
        raise ValueError("A lower benefit needs an evidenced adjustment to recognized money.")
    if aggregate and credited >= aggregate and assessment.goal_status == "active":
        return assessment.model_copy(update={"goal_status": "achieved"})
    return assessment


def remember(
    database: sqlite3.Connection,
    session: str,
    call: str,
    content: str,
    now: float,
    references: tuple[SourceRef, ...] = (),
) -> None:
    with transaction(database):
        financial_evidence.remember(database, session, call, content, now, references)


def views(
    database: sqlite3.Connection,
    keys: list[str],
    in_play: dict[str, financial_accounting.InPlay] | None = None,
) -> dict[str, dict[str, Any]]:
    """Each of these cards' financial view by card key, read together: a list of cards costs the
    same few queries however many rows it has. `in_play`: `financial_accounting.in_play`, when the
    reader already has it."""
    if not keys:
        return {}
    cursor = database.execute(
        f"SELECT * FROM financial_cards WHERE card_key IN ({_marks(keys)})", keys
    )
    columns = [c[0] for c in cursor.description]
    found = [dict(zip(columns, row, strict=True)) for row in cursor]
    outcomes = sorted({row["outcome_id"] for row in found if row["outcome_id"]})
    canonical = {
        row[0]: (row[1], row[2])
        for row in database.execute(
            f"SELECT id,assessment,source_session FROM financial_outcomes "
            f"WHERE id IN ({_marks(outcomes)})",
            outcomes,
        )
    }
    # The money is the benefit's, which every card on it shares; the reasoning is the card's own,
    # so each receipt explains its own work (live 2026-11-06 every Acme email showed the reasoning
    # of the card researched last).
    read: list[tuple[dict[str, Any], Assessment | None, Assessment | None, str | None]] = []
    for row in found:
        encoded, session = canonical.get(row["outcome_id"], (row["assessment"], row["session_id"]))
        money = Assessment.model_validate_json(encoded) if encoded else None
        own = Assessment.model_validate_json(row["assessment"]) if row["assessment"] else None
        read.append((row, money, own or money, row["session_id"] if own else session))
    counted = financial_accounting.in_play(database) if in_play is None else in_play
    ledgers = histories(database, outcomes)
    reasoned = [(row, reasons, session) for row, _, reasons, session in read if reasons]
    # A card's own reasoning cites the card it researched; a benefit's, the card its session did.
    sources = dict(
        zip(
            [row["card_key"] for row, _, _ in reasoned],
            financial_sources.named(
                database,
                [
                    (session, reasons, row["seed"] if row["assessment"] else None)
                    for row, reasons, session in reasoned
                ],
            ),
            strict=True,
        )
    )
    viewed: dict[str, dict[str, Any]] = {}
    for row, assessment, reasons, _ in read:
        amount = assessment.amount if assessment and row["eligible"] else None
        aggregate = amount.aggregate() if amount else None
        # What the card puts in play is its benefit's share of the one count Home's totals add.
        share = counted.get(row["outcome_id"])
        remaining = None if aggregate is None else share.cents if share else 0
        viewed[row["card_key"]] = dict(
            status=row["state"],
            revision=row["revision"],
            assessed_revision=row["assessed_revision"],
            eligible=bool(row["eligible"]),
            category=assessment.category if assessment else None,
            amount_cents=amount.cents() if amount else None,
            currency=amount.currency if amount else None,
            cadence=amount.cadence if amount else None,
            aggregate_cents=aggregate,
            remaining_cents=remaining,
            outcome_id=row["outcome_id"],
            assessment=explanation(reasons, sources[row["card_key"]], assessment)
            if reasons
            else None,
            error=row["error"],
            history=ledgers.get(row["outcome_id"], []),
        )
    return viewed


def summary(
    database: sqlite3.Connection, month: Month, area: WorkArea | None = None
) -> dict[str, Any]:
    """The month's money; with `area`, only the benefits of that work area's cards
    (`outcomes_in`)."""
    counted = financial_accounting.in_play(database)
    among = None if area is None else outcomes_in(database, area)
    if among is not None:
        counted = {outcome: money for outcome, money in counted.items() if outcome in among}
    potential, realized = financial_accounting.figures(
        database, month.start, month.end, counted, among
    )
    outcomes = breakdown(database, month, counted)
    if among is not None:
        outcomes = [outcome for outcome in outcomes if outcome["id"] in among]
    return dict(
        month=month.label,
        in_play=potential,
        realized=realized,
        outcomes=outcomes,
        unknown_aggregates=sum(
            o["category"] != "answer" and o["aggregate_cents"] is None for o in outcomes
        ),
    )


# Each benefit with the area and session of each card it is behind: an approval card's own area
# and session, Atlas's work's task's session.
_BENEFIT_SESSIONS = (
    "SELECT f.outcome_id, a.area, COALESCE(a.session_id, t.session_id) FROM financial_cards f"
    " LEFT JOIN approvals a ON f.card_key = 'approval:' || a.id"
    " LEFT JOIN tasks t ON f.card_key = 'execution:' || t.id"
    " WHERE f.outcome_id IS NOT NULL"
)


def outcomes_in(database: sqlite3.Connection, area: WorkArea) -> set[str]:
    """The benefits that are `area`'s: those whose cards are in it, by a card's own area or else
    its chat's. A benefit behind cards of two areas is the first's in `WorkArea`'s order, so it
    counts in one area only."""
    rows = [
        (outcome, own, session) for outcome, own, session in database.execute(_BENEFIT_SESSIONS)
    ]
    areas = chat_areas.areas(database, (session for _, _, session in rows if session))
    placed: dict[str, WorkArea] = {}
    for outcome, own, session in rows:
        found = own or areas.get(session)
        held = placed.get(outcome)
        if found and (held is None or _ORDER.index(found) < _ORDER.index(held)):
            placed[outcome] = found
    return {outcome for outcome, held in placed.items() if held == area}


_ORDER: tuple[WorkArea, ...] = get_args(WorkArea.__value__)


def _out_of_date(assessment: Assessment, apps: list[str]) -> Assessment:
    """The assessment saying, in How sure, that part of it may be out of date until the user
    reconnects these apps."""
    said = (
        f"Part of this comes from {' and '.join(apps)}, which needs reconnecting: it may be out "
        "of date until you reconnect."
    )
    # First, so a long uncertainty never cuts it off.
    joined = f"{said} {assessment.uncertainty}".strip()
    limit = Assessment.model_fields["uncertainty"].metadata
    longest = next((rule.max_length for rule in limit if hasattr(rule, "max_length")), 4000)
    return assessment.model_copy(update={"uncertainty": joined[:longest]})


def explanation(
    assessment: Assessment,
    names: dict[str, financial_sources.Source],
    figure: Assessment | None = None,
) -> dict[str, Any]:
    """`names`: how From names each of the assessment's evidence sources (`financial_sources`);
    `figure`: the benefit's finding, whose amount the card shows, when it isn't this one. The
    model's words are said to the user, with money as money (`said_to_you`)."""
    amount = (figure or assessment).amount
    calculation = worked_out(amount) if amount else assessment.unknown_reason

    def shown(words: str) -> str:
        return said_to_you(words, amount.currency if amount else None)

    return dict(
        reason=shown(assessment.reason),
        goal=shown(assessment.goal),
        success_condition=shown(assessment.success_condition),
        sources=financial_sources.cited(assessment, names),
        assumptions=[shown(each) for each in assessment.assumptions],
        uncertainty=shown(assessment.uncertainty),
        calculation=shown(calculation),
        relevance=shown(assessment.relevance.reason),
    )


def _shown(database: sqlite3.Connection, month: Month) -> list[tuple[Any, ...]]:
    """The benefits the month's money shows, by id: each a card still shows, and each with money
    in the ledger this month."""
    # The cards read in one pass: financial_cards has no index by benefit, and a look per benefit
    # took 0.6 s on 800 (ESO-185).
    return database.execute(
        "SELECT id,book,currency,amount_cents,aggregate_cents,assessment,source_session FROM "
        "financial_outcomes WHERE id IN (SELECT outcome_id FROM financial_cards WHERE "
        "eligible=1 AND suppressed=0) OR EXISTS "
        "(SELECT 1 FROM financial_ledger WHERE outcome_id=financial_outcomes.id "
        "AND effective_at>=? AND effective_at<?) ORDER BY id",
        (month.start, month.end),
    ).fetchall()


def breakdown(
    database: sqlite3.Connection,
    month: Month,
    in_play: dict[str, financial_accounting.InPlay] | None = None,
) -> list[dict[str, Any]]:
    """The month's shown benefits (`_shown`) with their money, How? and history; `in_play`:
    `financial_accounting.in_play`, when the reader already has it."""
    rows = _shown(database, month)
    outcomes = [row[0] for row in rows]
    counted = financial_accounting.in_play(database) if in_play is None else in_play
    monthly = dict(
        database.execute(
            "SELECT outcome_id,SUM(amount_cents) FROM financial_ledger WHERE effective_at>=? "
            f"AND effective_at<? AND outcome_id IN ({_marks(outcomes)}) GROUP BY outcome_id",
            (month.start, month.end, *outcomes),
        ).fetchall()
    )
    card_keys: dict[str, list[str]] = {}
    for outcome, key in database.execute(
        "SELECT outcome_id,card_key FROM financial_cards "
        f"WHERE outcome_id IN ({_marks(outcomes)}) ORDER BY card_key",
        outcomes,
    ):
        card_keys.setdefault(outcome, []).append(key)
    ledgers = histories(database, outcomes)
    read = [(row, Assessment.model_validate_json(row[5])) for row in rows]
    sources = financial_sources.named(database, [(row[6], a, None) for row, a in read])
    return [
        dict(
            id=outcome,
            category=category,
            currency=currency,
            amount_cents=amount,
            aggregate_cents=aggregate,
            remaining_cents=None
            if aggregate is None
            else counted[outcome].cents
            if outcome in counted
            else 0,
            realized_cents=monthly.get(outcome, 0),
            card_keys=card_keys.get(outcome, []),
            explanation=explanation(assessment, names),
            history=ledgers.get(outcome, []),
        )
        for ((outcome, category, currency, amount, aggregate, _, _), assessment), names in zip(
            read, sources, strict=True
        )
    ]


def context(database: sqlite3.Connection, key: str) -> dict[str, Any]:
    found = request(database, key)
    if found is None:
        raise ValueError("No current prepared card.")
    evidence: dict[str, Any] = dict(
        prepared_card=found["seed"], revision=found["revision"], eligible=bool(found["eligible"])
    )
    if found["kind"] == "approval":
        evidence["legacy_statements"] = [
            dict(
                zip(["by", "amount_cents", "currency", "book", "basis", "source"], row, strict=True)
            )
            for row in database.execute(
                "SELECT said_by,amount_cents,currency,book,basis,source FROM card_worth "
                "WHERE card_id=?",
                (found["card_id"],),
            )
        ]
    source = financial_evidence.origin_task(database, found["kind"], found["card_id"])
    if source:
        evidence["original_work"] = source.instruction
        evidence["source_material"] = [
            dict(label=row[0], content=row[1], sources=row[2])
            for row in database.execute(
                "SELECT tool_name,content,source_refs FROM messages WHERE task_id=? AND "
                "role='tool' ORDER BY id DESC LIMIT 12",
                (source.id,),
            )
        ]
        evidence["follow_through"] = [
            dict(at=row[0], evidence=row[1], snapshot=row[2])
            for row in database.execute(
                "SELECT h.at,h.evidence,h.snapshot_json FROM open_item_history h JOIN "
                "open_items i ON i.id=h.item_id WHERE i.origin_task_id=? ORDER BY "
                "h.revision DESC LIMIT 8",
                (source.id,),
            )
        ]
    canonical = database.execute(
        "SELECT assessment FROM financial_outcomes WHERE id=?", (found["outcome_id"],)
    ).fetchone()
    evidence["prior_financial_finding"] = canonical[0] if canonical else found["assessment"]
    evidence["prior_financial_history"] = (
        history(database, found["outcome_id"]) if canonical else []
    )
    return evidence


def history(database: sqlite3.Connection, outcome: str) -> list[dict[str, Any]]:
    return histories(database, [outcome]).get(outcome, [])


def histories(database: sqlite3.Connection, outcomes: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Each of these benefits' ledger entries, oldest first, by benefit id."""
    found: dict[str, list[dict[str, Any]]] = {}
    for row in database.execute(
        "SELECT event_id,allocation,stage,amount_cents,effective_at,observed_at,evidence,book,"
        "currency,finding,outcome_id FROM financial_ledger "
        f"WHERE outcome_id IN ({_marks(outcomes)}) ORDER BY observed_at,rowid",
        outcomes,
    ):
        finding = json.loads(row[9])
        found.setdefault(row[10], []).append(
            dict(
                event_id=row[0],
                allocation=row[1],
                coverage_start=finding.get("coverage_start"),
                coverage_end=finding.get("coverage_end"),
                stage=row[2],
                amount_cents=row[3],
                effective_at=row[4],
                observed_at=row[5],
                evidence=[e["quote"] for e in json.loads(row[6]) if e["quote"] != FORGOTTEN_QUOTE],
                book=row[7],
                currency=row[8],
            )
        )
    return found


def _marks(values: list[str]) -> str:
    return ",".join("?" for _ in values)


def prepared_question(
    database: sqlite3.Connection, task_id: str, questions: dict[str, Any]
) -> None:
    """A persisted question is authored card content, even before there is a result message."""
    card = database.execute(
        "SELECT routine_id,title,communication FROM execution_cards WHERE task_id=? AND "
        "task_id NOT IN (SELECT task_id FROM status_cards)",
        (task_id,),
    ).fetchone()
    if card is None:
        return
    seed = json.dumps(dict(title=card[1], text=card[2], questions=questions), ensure_ascii=False)
    with transaction(database):
        database.execute(
            "INSERT INTO financial_cards(card_key,kind,card_id,seed,eligible) "
            "VALUES(?,'execution',?,?,?) ON CONFLICT(card_key) DO UPDATE SET "
            "revision=revision+1,seed=excluded.seed,state='pending',session_id=NULL,retry_at=0,"
            "attempts=0 WHERE financial_cards.seed!=excluded.seed AND "
            f"financial_cards.{FOLLOWED}",
            (
                "execution:" + task_id,
                task_id,
                seed,
                not bool(card[0] and card[0].startswith("brief:")),
            ),
        )


def in_play_goals(database: sqlite3.Connection, month: Month) -> list[dict[str, Any]]:
    """Each benefit the month's money shows that still has money in play, by id: its book,
    currency, cents in play and goal as `breakdown` says them, without the How? and history it
    works out, which a routine's worth never reads (the Routines page's look took 1.5 s on 400
    findings working them out, ESO-185)."""
    counted = financial_accounting.in_play(database)
    found: list[dict[str, Any]] = []
    for outcome, category, currency, _, aggregate, encoded, _ in _shown(database, month):
        if aggregate is None or outcome not in counted:
            continue
        assessment = Assessment.model_validate_json(encoded)
        found.append(
            dict(
                id=outcome,
                category=category,
                currency=currency,
                remaining_cents=counted[outcome].cents,
                goal=said_to_you(
                    assessment.goal, assessment.amount.currency if assessment.amount else None
                ),
            )
        )
    return found


def user_evidence(database: sqlite3.Connection, key: str) -> dict[str, Any]:
    """Authenticated directions and explicit financial corrections, separate from source text."""
    from atlas.store import task_directions

    found = request(database, key)
    if found is None:
        return {}
    source = financial_evidence.origin_task(database, found["kind"], found["card_id"])
    directions = (
        task_directions.user_directions(
            database, source, began_with_theirs=source.trigger in {"chat", "compose"}
        )
        if source
        else []
    )
    stated: dict[str, Any] = dict(directions=[d.text for d in directions])
    if found["kind"] == "approval":
        stated["legacy_figures"] = [
            dict(amount_cents=row[0], currency=row[1], basis=row[2])
            for row in database.execute(
                "SELECT amount_cents,currency,basis FROM card_worth WHERE card_id=? AND "
                "said_by='rep'",
                (found["card_id"],),
            )
        ]
    if (
        found["outcome_id"]
        and database.execute(
            "SELECT 1 FROM financial_overrides WHERE outcome_id=?", (found["outcome_id"],)
        ).fetchone()
    ):
        stated["additional_benefit"] = database.execute(
            "SELECT assessment FROM financial_outcomes WHERE id=?", (found["outcome_id"],)
        ).fetchone()[0]
    return stated


def refresh_basis(database: sqlite3.Connection, session: str, revisions: dict[str, int]) -> None:
    """Refresh researched benefit versions without changing money or authority."""
    with transaction(database):
        row = database.execute(
            "SELECT basis_versions FROM financial_cards WHERE session_id=? AND state='researching'",
            (session,),
        ).fetchone()
        if row:
            versions: dict[str, int] = json.loads(row[0])
            versions.update(revisions)
            database.execute(
                "UPDATE financial_cards SET basis_versions=? WHERE session_id=? AND "
                "state='researching'",
                (json.dumps(versions), session),
            )


def bind_profile(database: sqlite3.Connection, session: str, fingerprint: str) -> None:
    """Freeze the profile assumptions used by a dispatched financial revision."""
    with transaction(database):
        database.execute(
            "UPDATE financial_cards SET profile_fingerprint=? WHERE session_id=? AND "
            "state='researching'",
            (fingerprint, session),
        )


def check_profile(database: sqlite3.Connection, session: str, fingerprint: str) -> None:
    """Reject an awaited submission whose profile facts changed while it researched, queueing its
    own card's check again, its attempts kept. Only its own: a memory change re-checks no other
    card, whose next check reads memory as it is then
    (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md)."""
    row = database.execute(
        "SELECT profile_fingerprint FROM financial_cards WHERE session_id=? AND "
        "state='researching'",
        (session,),
    ).fetchone()
    if row and row[0] is not None and row[0] != fingerprint:
        with transaction(database):
            database.execute(
                "UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,"
                "retry_at=0,profile_fingerprint=? WHERE session_id=? AND state='researching'",
                (fingerprint, session),
            )
        raise ValueError("Profile facts changed; research the current financial revision.")
