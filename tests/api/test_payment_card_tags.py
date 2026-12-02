"""A payment card's tag (GLOSSARY, Card category): Answer, unless paying avoids a loss the evidence
states (a late fee, a paid service lapsing, an early-payment discount), then Save with that loss
as its figure, never what the payment pays; never Grow, whoever chose the tag: money research,
Atlas's own work or the user. A Save on a payment counts in the month like any Save."""

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC
from typing import Any

import pytest

from atlas.api.card_views import cards_viewed
from atlas.api.contracts.approvals import ApprovalCard
from atlas.approvals import card_worth
from atlas.card_kinds import CardKind
from atlas.store import action_reviews, approvals, card_estimates, execution_cards, financial, tasks
from atlas.store.approvals import Card
from atlas.store.db import connect
from atlas.store.financial_models import Assessment
from atlas.store.month_worth import month_of
from atlas.store.payment_tags import pays
from atlas.store.sessions import create_session

NOW = 1791532800.0
# A website's Pay the cloud computer parked (`site_sends.propose`'s card), for a renewal whose
# invoice says what paying late costs.
PAY: dict[str, Any] = {
    "site": "Northwind",
    "url": "https://billing.northwind-saas.example/renewal",
    "title": "Northwind billing",
    "button": "Pay $1,200",
    "fields": [{"label": "Amount", "value": "$1,200"}],
    "total": "Total due today $1,200.00",
}
DUE = "Pay the Northwind renewal, $1,200, by Friday, when a $45 late fee is added"


def _found(category: str, **said: object) -> dict[str, Any]:
    """Money research's finding on the Pay card, citing the card's own words."""
    return {
        "category": category,
        "reason": "Paying by Friday avoids the $45 late fee.",
        "goal": "Pay the Northwind renewal on time",
        "success_condition": "The renewal is paid before Friday.",
        "evidence": [{"source": "card", "quote": DUE}],
        **({"identity": {"resource": "Northwind renewal", "scope": "late fee"}} if said else {}),
        **said,
    }


LATE_FEE = _found("save", amount={"unit_amount": "45", "currency": "USD"})
GROWS = _found("grow", amount={"unit_amount": "1200", "currency": "USD"})
NO_FIGURE = _found("save", unknown_reason="The invoice states no fee.")
WHAT_IT_PAYS = _found("save", amount={"unit_amount": "1200", "currency": "USD"})


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        create_session(database, "paying", source="chat", model="gpt-6-luna", now=NOW)
        yield database


def _card(database: sqlite3.Connection, payload: dict[str, Any] = PAY) -> Card:
    return approvals.create_card(
        database,
        session_id="paying",
        tool_call_id=uuid.uuid4().hex,
        connection_id=None,
        account="Northwind",
        kind="browser.send",
        payload=payload,
        summary=DUE,
        now=NOW,
    )


def _research(database: sqlite3.Connection, card: Card, said: dict[str, Any]) -> None:
    key = "approval:" + card.id
    request = financial.request(database, key)
    assert request
    session = uuid.uuid4().hex
    assert financial.start(database, key, request["revision"], session, NOW)
    financial.submit(database, session, Assessment.model_validate(said), NOW)


def _viewed(database: sqlite3.Connection, card: Card) -> ApprovalCard:
    [view] = cards_viewed(database, [card], now=NOW)
    return view


def _figure(view: ApprovalCard) -> tuple[str, int | None]:
    """The tag the card shows from its research, as the desktop's `hasFigure` reads it."""
    money = view.financial
    if (
        money
        and money.eligible
        and money.category in {"grow", "save"}
        and money.amount_cents is not None
        and money.currency
    ):
        return money.category, money.amount_cents
    return "answer", None


def test_a_payment_whose_research_says_save_with_a_late_fee_reads_save_with_that_fee(
    database: sqlite3.Connection,
) -> None:
    card = _card(database)

    _research(database, card, LATE_FEE)

    view = _viewed(database, card)
    assert (view.category, _figure(view)) == ("save", ("save", 4500))
    in_play = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["in_play"]
    assert in_play == [{"book": "save", "currency": "USD", "amount_cents": 4500}]


@pytest.mark.parametrize(
    ("said", "why"),
    [
        (GROWS, "never Grow"),
        (NO_FIGURE, "never Grow"),
        (WHAT_IT_PAYS, "what the payment pays"),
    ],
    ids=["grow", "save with no figure", "save with what it pays"],
)
def test_research_reading_a_payment_as_anything_but_a_stated_loss_goes_back_and_it_reads_answer(
    database: sqlite3.Connection, said: dict[str, Any], why: str
) -> None:
    card = _card(database)

    with pytest.raises(ValueError, match=why):
        _research(database, card, said)

    view = _viewed(database, card)
    assert (view.category, _figure(view)) == ("answer", ("answer", None))
    assert financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))["in_play"] == []


def test_a_cancel_on_a_website_pays_nothing_so_its_save_is_its_own(
    database: sqlite3.Connection,
) -> None:
    card = _card(database, {**PAY, "button": "Cancel subscription"})

    _research(database, card, WHAT_IT_PAYS)

    assert _figure(_viewed(database, card)) == ("save", 120000)


def _prepared_by_atlas(
    database: sqlite3.Connection, card: Card, category: str, estimate: bool
) -> None:
    """Atlas's own work that prepared `card`, choosing `category` for it, with an estimate of the
    late fee when `estimate`."""
    task = tasks.begin(
        database,
        session_id=card.session_id,
        message_id=1,
        instruction="Look at what's new",
        trigger="event",
        toolset="proactive",
        owner="runner",
        now=NOW,
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
        "origin_id) VALUES(?,NULL,?,?,?,?)",
        (task.id, "Northwind's renewal is due", NOW, "event", "observation"),
    )
    action_reviews.bind(database, card.id, task)
    execution_cards.communicate(
        database,
        task.id,
        title="Northwind's renewal is due",
        text=DUE,
        category=category,
        reason="Paying by Friday avoids the $45 late fee.",
        quiet=False,
    )
    if estimate:
        card_estimates.keep(
            database,
            task.id,
            card_estimates.Estimate(4500, "USD", "Northwind's late fee", "$45 fee", "The invoice"),
        )


@pytest.mark.parametrize(
    ("category", "estimate", "shown"),
    [("grow", True, "answer"), ("save", False, "answer"), ("save", True, "save")],
    ids=["grow", "save with no estimate", "save with its estimate"],
)
def test_atlas_own_tag_on_a_payment_is_save_beside_its_estimate_else_answer(
    database: sqlite3.Connection, category: str, estimate: bool, shown: str
) -> None:
    card = _card(database)
    _prepared_by_atlas(database, card, category, estimate)

    assert _viewed(database, card).category == shown


def test_the_users_own_figure_is_refused_on_every_payment(database: sqlite3.Connection) -> None:
    card = _card(database)

    with pytest.raises(card_worth.FigureRefused):
        card_worth.say(database, card, 4500, currency="USD", book="save", now=NOW)

    assert _viewed(database, card).value is None


@pytest.mark.parametrize(
    ("kind", "payload", "paying"),
    [
        ("finance.buy", {}, True),
        ("credits.spend", {}, True),
        ("sales.quote", {}, True),
        ("browser.send", PAY, True),
        ("browser.send", {**PAY, "button": "Cancel subscription"}, False),
        ("browser.send", {"site": "Notion", "button": "Send invite"}, False),
        ("tool.action", {"context": {"effect": {"kind": "spend"}}}, True),
        ("tool.action", {"context": {"effect": {"kind": "change"}}}, False),
        ("finance.write", {"action": "invoice_send"}, False),
        ("email.send", {}, False),
    ],
)
def test_a_card_pays_when_its_money_goes_out(
    kind: CardKind, payload: dict[str, Any], paying: bool
) -> None:
    assert pays(kind, payload) is paying
