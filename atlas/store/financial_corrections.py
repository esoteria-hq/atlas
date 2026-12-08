"""User benefit figures override valuation, preserve research and never realize money."""

import hashlib
import sqlite3
from decimal import Decimal
from typing import Any

from atlas.store import financial_accounting
from atlas.store.db import transaction
from atlas.store.financial_models import AmountInputs, Assessment, BenefitIdentity, Evidence
from atlas.store.financial_words import money_words
from atlas.store.money_lifecycles import FINANCIAL_CARDS

_USERS = "The user supplied this benefit figure; it is not proof of achievement."


def preserve(database: sqlite3.Connection, outcome: str, finding: Assessment) -> Assessment:
    """Keep the latest uncorrected research, applying the user's separately retained figure; a
    finding of no money leaves the benefit as the user's figure made it."""
    override = database.execute(
        "SELECT amount_json FROM financial_overrides WHERE outcome_id=?", (outcome,)
    ).fetchone()
    if not override:
        return finding
    database.execute(
        "UPDATE financial_overrides SET original=? WHERE outcome_id=?",
        (finding.model_dump_json(), outcome),
    )
    if finding.category == "answer":
        (kept,) = database.execute(
            "SELECT assessment FROM financial_outcomes WHERE id=?", (outcome,)
        ).fetchone()
        return Assessment.model_validate_json(kept)
    amount = AmountInputs.model_validate_json(override[0])
    if finding.amount and finding.amount.currency != amount.currency:
        raise ValueError("Research changed currency; reconcile the user's figure first.")
    return finding.model_copy(
        update={"amount": amount, "assumptions": [*finding.assumptions, _USERS]}
    )


def carry(
    database: sqlite3.Connection, key: str, before: str | None, outcome: str, identity: str
) -> None:
    """The user's figure on `key`'s benefit, carried to the one research now puts it on, unless
    that one has a figure of the user's or other cards stay on the old benefit (a copy would count
    it twice)."""
    if not before or before == outcome:
        return
    if database.execute(
        "SELECT 1 FROM financial_cards WHERE outcome_id=? AND card_key!=?", (before, key)
    ).fetchone():
        return
    said = database.execute(
        "SELECT original,created_at,amount_json FROM financial_overrides WHERE outcome_id=? AND "
        "amount_json IS NOT NULL",
        (before,),
    ).fetchone()
    if not said:
        return
    database.execute(
        "INSERT OR IGNORE INTO financial_outcomes(id,identity,assessment,book,updated_at) "
        "SELECT ?,?,assessment,book,updated_at FROM financial_outcomes WHERE id=?",
        (outcome, identity, before),
    )
    database.execute(
        "INSERT OR IGNORE INTO financial_overrides(outcome_id,original,created_at,amount_json) "
        "VALUES(?,?,?,?)",
        (outcome, *said),
    )


def say(
    database: sqlite3.Connection,
    key: str,
    cents: int | None,
    currency: str | None,
    book: str | None,
    now: float,
) -> bool:
    """Correct a canonical benefit, or clear to its latest research without changing realization.
    A card research hasn't valued, or valued as an Answer, takes the figure as its own benefit.
    False for a card with no money research (ineligible or none)."""
    card = database.execute(
        "SELECT outcome_id FROM financial_cards WHERE card_key=? AND eligible=1", (key,)
    ).fetchone()
    if not card:
        return False
    found = database.execute(
        "SELECT id,assessment,identity,source_session,book FROM financial_outcomes WHERE id=?",
        (card[0],),
    ).fetchone()
    with transaction(database):
        if cents is None:
            if found:
                _clear(database, key, found[0], now, only_yours=found[3] is None)
            return True
        if (not found or found[4] == "answer") and (deal := _deals_benefit(database, key)):
            database.execute(
                "UPDATE financial_cards SET outcome_id=? WHERE card_key=?", (deal[0], key)
            )
            found = deal
        said = _currency(database, key, currency, found[1] if found else None)
        if found:
            outcome, encoded = found[0], found[1]
        else:
            outcome, encoded = _own_benefit(database, key, _said(cents, said, book))
        finding = Assessment.model_validate_json(encoded)
        if finding.category == "answer":
            finding = _said(cents, said, book)
        finding = _corrected(finding, cents, said, book)
        database.execute(
            "INSERT INTO financial_overrides(outcome_id,original,created_at,amount_json) "
            "VALUES(?,?,?,?) ON CONFLICT(outcome_id) DO UPDATE SET "
            "amount_json=excluded.amount_json,created_at=excluded.created_at",
            (outcome, encoded, now, finding.amount.model_dump_json() if finding.amount else None),
        )
        _publish(database, outcome, finding, now)
    return True


def _deals_benefit(database: sqlite3.Connection, key: str) -> tuple[Any, ...] | None:
    return database.execute(
        "SELECT o.id,o.assessment,o.identity,o.source_session,o.book FROM card_worth mine "
        "JOIN card_worth theirs ON theirs.deal_id=mine.deal_id AND theirs.said_by='atlas' AND "
        "theirs.card_id!=mine.card_id JOIN financial_cards c ON c.kind='approval' AND "
        "c.card_id=theirs.card_id JOIN financial_outcomes o ON o.id=c.outcome_id "
        "WHERE mine.card_id=? AND mine.said_by='atlas' AND o.book!='answer' AND "
        "o.amount_cents IS NOT NULL ORDER BY o.updated_at DESC LIMIT 1",
        (key.removeprefix("approval:"),),
    ).fetchone()


def _clear(
    database: sqlite3.Connection, key: str, outcome: str, now: float, *, only_yours: bool
) -> None:
    """`only_yours`: the benefit is one the user's figure made, with no research behind it. While
    another card still says it, this card only leaves it."""
    shared = database.execute(
        "SELECT 1 FROM financial_cards WHERE outcome_id=? AND card_key!=? LIMIT 1", (outcome, key)
    ).fetchone()
    if only_yours and shared:
        database.execute("UPDATE financial_cards SET outcome_id=NULL WHERE card_key=?", (key,))
        _back_to_its_research(database, key, outcome)
        return
    prior = database.execute(
        "SELECT original FROM financial_overrides WHERE outcome_id=?", (outcome,)
    ).fetchone()
    if not prior:
        return
    database.execute("DELETE FROM financial_overrides WHERE outcome_id=?", (outcome,))
    if only_yours:
        database.execute("UPDATE financial_cards SET outcome_id=NULL WHERE card_key=?", (key,))
        database.execute("DELETE FROM financial_outcomes WHERE id=?", (outcome,))
        return
    research = Assessment.model_validate_json(prior[0])
    kept = financial_accounting.kept_goal(database, outcome)
    settled_by_research = kept if kept and kept.status != "achieved" else None
    restored = financial_accounting.with_goal(
        database, outcome, research, research.amount, settled_by_research
    )
    _publish(database, outcome, restored.finding, now, closed=restored.closed)
    _back_to_its_research(database, key, outcome)


def _back_to_its_research(database: sqlite3.Connection, key: str, joined: str) -> None:
    researched = database.execute(
        "SELECT outcome_id,assessment FROM financial_assessments WHERE card_key=? AND "
        "session_id IS NOT NULL ORDER BY revision DESC,created_at DESC LIMIT 1",
        (key,),
    ).fetchone()
    if researched is None:
        database.execute("UPDATE financial_cards SET outcome_id=NULL WHERE card_key=?", (key,))
    elif researched[0] != joined:
        database.execute(
            "UPDATE financial_cards SET outcome_id=?,assessment=? WHERE card_key=?",
            (*researched, key),
        )


def _currency(
    database: sqlite3.Connection, key: str, currency: str | None, encoded: str | None
) -> str:
    known = Assessment.model_validate_json(encoded).amount if encoded else None
    deal = database.execute(
        "SELECT currency FROM card_worth WHERE card_id=? AND said_by='atlas'",
        (key.removeprefix("approval:"),),
    ).fetchone()
    found = currency or (known.currency if known else None) or (deal[0] if deal else None)
    if not found:
        raise ValueError(
            "Which currency is that in? Say it with the figure, such as “30k euros” or “30k US"
            " dollars”."
        )
    return found.upper()


def _corrected(finding: Assessment, cents: int, currency: str, book: str | None) -> Assessment:
    if book and book != finding.category:
        raise ValueError("A category correction requires reassessing the financial benefit.")
    known = finding.amount.currency if finding.amount else None
    if known and currency != known:
        raise ValueError("A correction must keep its currency; exchange needs researched evidence.")
    if cents <= 0 or cents >= 100000000000:
        raise ValueError("Use a supported positive conditional benefit amount.")
    inputs: dict[str, Any] = (
        finding.amount.model_dump() if finding.amount else dict(currency=currency)
    )
    inputs.update(
        unit_amount=Decimal(cents) / 100,
        unit_divisor=1,
        baseline_divisor=1,
        cost_divisor=1,
        quantity=Decimal(1),
        baseline=Decimal(0),
        direct_cost=Decimal(0),
        basis="user",
        method="direct",
        comparables=[],
        comparability="",
    )
    data = finding.model_dump()
    data.update(
        amount=inputs,
        assumptions=[*[a for a in finding.assumptions if a != _USERS], _USERS],
    )
    return Assessment.model_validate(data)


def _own_benefit(database: sqlite3.Connection, key: str, said: Assessment) -> tuple[str, str]:
    outcome = hashlib.sha256(key.encode()).hexdigest()
    encoded = said.model_dump_json()
    database.execute(
        "INSERT INTO financial_outcomes(id,identity,assessment,book,updated_at) VALUES(?,?,?,?,0)"
        " ON CONFLICT(id) DO UPDATE SET assessment=excluded.assessment,book=excluded.book",
        (outcome, key, encoded, said.category),
    )
    database.execute("UPDATE financial_cards SET outcome_id=? WHERE card_key=?", (outcome, key))
    return outcome, encoded


def _said(cents: int, currency: str, book: str | None) -> Assessment:
    said = f"You said it's worth {money_words(Decimal(cents) / 100, currency)}"
    return Assessment(
        category="save" if book == "save" else "grow",
        reason=f"{said}.",
        goal="Your figure for this card",
        success_condition="The work on this card succeeds.",
        evidence=[Evidence(source="user", quote=said)],
        identity=BenefitIdentity(source="user", resource="your figure", scope=said),
        amount=AmountInputs(unit_amount=Decimal(cents) / 100, currency=currency, basis="user"),
        assumptions=[_USERS],
    )


def _publish(
    database: sqlite3.Connection,
    outcome: str,
    finding: Assessment,
    now: float,
    *,
    closed: bool | None = None,
) -> None:
    """`closed`: the goal's closed flag when it changes with `finding`, None to keep it."""
    amount = finding.amount
    aggregate = amount.aggregate() if amount else None
    financial_accounting.realized_within(
        database,
        outcome,
        aggregate,
        "The correction is below recognized value; reconcile an evidenced adjustment first.",
    )
    encoded = finding.model_dump_json()
    database.execute(
        "UPDATE financial_outcomes SET assessment=?,amount_cents=?,aggregate_cents=?,book=?,"
        "currency=COALESCE(?,currency),closed=COALESCE(?,closed),revision=revision+1,"
        "updated_at=? WHERE id=?",
        (
            encoded,
            amount.cents() if amount else None,
            aggregate,
            finding.category,
            amount.currency if amount else None,
            closed,
            now,
            outcome,
        ),
    )
    database.execute(
        "UPDATE financial_cards SET revision=revision+1,assessed_revision=revision+1,"
        "assessment=CASE WHEN json_extract(assessment,'$.category')!=? THEN ? ELSE assessment END,"
        "updated_at=? WHERE outcome_id=? AND assessment IS NOT NULL",
        (finding.category, encoded, now, outcome),
    )
    # Stopped checks stay: docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md
    for (key,) in database.execute(
        "SELECT card_key FROM financial_cards WHERE outcome_id=? AND assessment IS NOT NULL",
        (outcome,),
    ).fetchall():
        FINANCIAL_CARDS.move(database, key, "assessed")
    database.execute(
        "INSERT INTO financial_assessments(card_key,revision,assessment,created_at,outcome_id) "
        "SELECT card_key,revision,assessment,?,outcome_id FROM financial_cards WHERE outcome_id=? "
        "AND assessment IS NOT NULL",
        (now, outcome),
    )
