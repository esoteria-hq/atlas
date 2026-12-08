"""The user's figure on a card that belongs to a deal is that deal's figure, so the deal counts
once."""

import sqlite3
from contextlib import closing
from datetime import UTC
from typing import Any

from atlas.store import card_worth, financial, financial_corrections
from atlas.store.db import connect
from atlas.store.financial_models import Assessment
from atlas.store.month_worth import month_of
from atlas.store.worth import Worth
from tests.store.test_financial import NOW, apply, finding, prepare, viewed

MONTH = month_of("2026-10", now=NOW, zone=UTC)
PILOT = "companies/acme.md#Acme pilot"


def _on_the_pilot(database: sqlite3.Connection, key: str) -> None:
    card_worth.keep(
        database,
        key.removeprefix("approval:"),
        Worth(
            deal_id=PILOT,
            amount_cents=4_000_000,
            currency="USD",
            book="grow",
            basis="Acme pilot",
            how="Acme's open deal, $40,000 at Proposal",
            source="Acme",
        ),
        now=NOW,
    )


def _answer(order: str, *, named: bool = False) -> Assessment:
    said: dict[str, Any] = {
        "category": "answer",
        "reason": "Scheduling a security review carries no money of its own.",
        "goal": "Book the security review",
        "success_condition": "The review is on the calendar.",
        "evidence": [{"source": "card", "quote": f"{order} pays 800 USD"}],
    }
    if named:
        said["identity"] = {"resource": order, "scope": "security review"}
    return Assessment.model_validate(said)


def _money(database: sqlite3.Connection) -> tuple[list[dict[str, Any]], int]:
    month = financial.summary(database, MONTH)
    grows = [o for o in month["outcomes"] if o["category"] == "grow" and o["remaining_cents"]]
    return month["in_play"], len(grows)


def _pilot_and_review(database: sqlite3.Connection) -> tuple[str, str]:
    pilot = prepare(database)
    _on_the_pilot(database, pilot)
    apply(database, pilot, finding())
    review = prepare(database, order="order-8")
    _on_the_pilot(database, review)
    apply(database, review, _answer("order-8"))
    return pilot, review


def test_the_users_figure_on_a_card_of_a_deal_sets_that_deals_figure() -> None:
    with closing(connect()) as database:
        pilot, review = _pilot_and_review(database)

        assert financial_corrections.say(database, review, 3_000_000, None, None, NOW)

        assert viewed(database, review)["outcome_id"] == viewed(database, pilot)["outcome_id"]
        for key in (pilot, review):
            said = viewed(database, key)
            assert (said["category"], said["amount_cents"], said["currency"]) == (
                "grow",
                3_000_000,
                "USD",
            )
        assert _money(database) == ([dict(book="grow", currency="USD", amount_cents=3_000_000)], 1)


def test_the_deals_figure_stays_one_when_the_card_is_researched_again() -> None:
    with closing(connect()) as database:
        _, review = _pilot_and_review(database)
        assert financial_corrections.say(database, review, 3_000_000, None, None, NOW)

        apply(database, review, _answer("order-8", named=True))

        assert _money(database) == ([dict(book="grow", currency="USD", amount_cents=3_000_000)], 1)


def test_the_users_figure_on_a_card_of_no_deal_stands_alone() -> None:
    with closing(connect()) as database:
        pilot, _ = _pilot_and_review(database)
        lone = prepare(database, order="order-9")
        apply(database, lone, _answer("order-9"))

        assert financial_corrections.say(database, lone, 1_000_000, "USD", None, NOW)

        assert viewed(database, lone)["outcome_id"] != viewed(database, pilot)["outcome_id"]
        assert viewed(database, lone)["amount_cents"] == 1_000_000
        assert viewed(database, pilot)["amount_cents"] == 75_000
        assert _money(database) == ([dict(book="grow", currency="USD", amount_cents=1_075_000)], 2)


def test_clearing_the_users_figure_puts_the_card_back_where_its_research_left_it() -> None:
    with closing(connect()) as database:
        pilot, review = _pilot_and_review(database)
        assert financial_corrections.say(database, review, 3_000_000, None, None, NOW)

        assert financial_corrections.say(database, review, None, None, None, NOW)

        said = viewed(database, review)
        assert (said["category"], said["amount_cents"]) == ("answer", None)
        assert viewed(database, pilot)["amount_cents"] == 75_000
        assert _money(database) == ([dict(book="grow", currency="USD", amount_cents=75_000)], 1)


def test_clearing_one_unresearched_cards_figure_leaves_it_on_another_that_joined_it() -> None:
    with closing(connect()) as database:
        first = prepare(database, order="order-8")
        _on_the_pilot(database, first)
        second = prepare(database, order="order-9")
        _on_the_pilot(database, second)
        for key in (first, second):
            assert financial_corrections.say(database, key, 3_000_000, None, None, NOW)

        assert financial_corrections.say(database, first, None, None, None, NOW)

        assert viewed(database, first)["amount_cents"] is None
        kept = viewed(database, second)
        assert (kept["category"], kept["amount_cents"]) == ("grow", 3_000_000)
        assert _money(database) == ([dict(book="grow", currency="USD", amount_cents=3_000_000)], 1)


def test_a_changed_figure_checks_the_cards_money_again() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        revisions: list[int] = []
        for cents in (3_000_000, 3_500_000):
            card_worth.keep(
                database,
                key.removeprefix("approval:"),
                Worth(
                    deal_id=PILOT,
                    amount_cents=cents,
                    currency="USD",
                    book="grow",
                    basis="Acme pilot",
                    how="You said it",
                    source="You said",
                    by="rep",
                ),
                now=NOW,
            )
            request = financial.request(database, key)
            assert request
            revisions.append(request["revision"])

        assert revisions[1] == revisions[0] + 1
