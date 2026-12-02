"""A deal's money counts once, as the user last said it: a card links to the benefit research
already found, a finding with no figure of its own never erases that benefit's, the user's figure
wins over research, each card keeps its own reasoning, and the month's answers are the cards whose
tag reads Answer (live 2026-11-06: Save counted the Globex renewal twice, "it's worth 30k" left
the card on Answer and later wiped the Acme pilot's $40,000, and every Acme receipt showed the
last card's reasoning)."""

import json
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import UTC
from typing import Any

from atlas.card_kinds import CardKind
from atlas.source_refs import SourceRef
from atlas.store import (
    action_reviews,
    approvals,
    financial,
    financial_accounting,
    financial_corrections,
    month_worth,
    sessions,
    tasks,
    trail_cards,
)
from atlas.store.db import connect
from atlas.store.financial_models import Assessment
from atlas.store.month_worth import month_of
from tests.store.test_financial import NOW, apply, finding, prepare, viewed

MONTH = month_of("2026-10", now=NOW, zone=UTC)


def _in_play(database: sqlite3.Connection) -> list[dict[str, Any]]:
    return financial.summary(database, MONTH)["in_play"]


def _research(database: sqlite3.Connection, key: str) -> str:
    request = financial.request(database, key)
    assert request
    session = uuid.uuid4().hex
    assert financial.start(database, key, request["revision"], session, NOW)
    return session


def _searched(database: sqlite3.Connection, session: str, outcome: str) -> None:
    """What a SearchFinancialFindings call in this research returned, as the run read it."""
    found = {"findings": [{"outcome_id": outcome, "identity": "order-7", "revision": 1}]}
    financial.remember(
        database,
        session,
        "call_history",
        json.dumps(found),
        NOW,
        (SourceRef(tool="SearchFinancialFindings", call_id="call_history"),),
    )


def _linked(outcome: str, *, amount: bool = True, goal: str = "Deliver the order") -> Assessment:
    """A finding that names its resource from the card, as the model wrote it live, and links to
    `outcome` with evidence from the history it searched and from the card."""
    data = finding().model_dump(mode="json")
    data["goal"] = goal
    data["identity"].update(
        source="card",
        existing_outcome=outcome,
        match_reason="The same order and fee the earlier finding counted.",
        match_evidence=[
            {"source": "call_history", "quote": f'"outcome_id": "{outcome}"'},
            {"source": "card", "quote": "order-7 pays 800 USD"},
        ],
    )
    if not amount:
        data.update(amount=None, unknown_reason="This card adds no money of its own.")
    return Assessment.model_validate(data)


def test_a_card_links_to_the_benefit_its_history_search_found_so_the_deal_counts_once() -> None:
    with closing(connect()) as database:
        first = prepare(database)
        apply(database, first, finding())
        existing = viewed(database, first)["outcome_id"]
        second = prepare(database, account="billing@example.test")
        session = _research(database, second)
        _searched(database, session, existing)

        financial.submit(database, session, _linked(existing), NOW)

        assert viewed(database, second)["outcome_id"] == existing
        assert _in_play(database) == [dict(book="grow", currency="USD", amount_cents=75000)]


def test_a_link_to_a_benefit_no_search_in_this_research_returned_is_refused() -> None:
    with closing(connect()) as database:
        first = prepare(database)
        apply(database, first, finding())
        existing = viewed(database, first)["outcome_id"]
        second = prepare(database, account="billing@example.test")
        session = _research(database, second)
        financial.remember(database, session, "call_history", f'"outcome_id": "{existing}"', NOW)

        try:
            financial.submit(database, session, _linked(existing), NOW)
        except ValueError as refused:
            assert "SearchFinancialFindings" in str(refused)
        else:
            raise AssertionError("A link no history search returned was accepted.")


def test_a_linked_finding_with_no_figure_of_its_own_keeps_the_benefits_figure() -> None:
    with closing(connect()) as database:
        first = prepare(database)
        apply(database, first, finding())
        existing = viewed(database, first)["outcome_id"]
        second = prepare(database, account="billing@example.test")
        session = _research(database, second)
        _searched(database, session, existing)

        financial.submit(database, session, _linked(existing, amount=False), NOW)

        assert viewed(database, first)["amount_cents"] == 75000
        assert viewed(database, second)["amount_cents"] == 75000
        assert _in_play(database) == [dict(book="grow", currency="USD", amount_cents=75000)]


def test_each_card_keeps_its_own_reasoning_while_sharing_the_benefits_figure() -> None:
    with closing(connect()) as database:
        first = prepare(database)
        apply(database, first, finding())
        existing = viewed(database, first)["outcome_id"]
        second = prepare(database, account="billing@example.test")
        session = _research(database, second)
        _searched(database, session, existing)

        financial.submit(database, session, _linked(existing, goal="Get a next step"), NOW)

        assert viewed(database, first)["assessment"]["goal"] == "Deliver the order"
        assert viewed(database, second)["assessment"]["goal"] == "Get a next step"


def test_the_users_figure_on_a_card_not_yet_researched_shows_at_once_and_wins() -> None:
    with closing(connect()) as database:
        key = prepare(database)

        assert financial_corrections.say(database, key, 3_000_000, "USD", None, NOW)

        said = viewed(database, key)
        assert (said["category"], said["amount_cents"], said["currency"]) == (
            "grow",
            3_000_000,
            "USD",
        )
        apply(database, key, finding())
        assert viewed(database, key)["amount_cents"] == 3_000_000
        assert _in_play(database) == [dict(book="grow", currency="USD", amount_cents=3_000_000)]


def test_the_users_figure_becomes_the_deals_when_research_links_the_card_to_it() -> None:
    with closing(connect()) as database:
        first = prepare(database)
        apply(database, first, finding())
        existing = viewed(database, first)["outcome_id"]
        second = prepare(database, account="billing@example.test")
        assert financial_corrections.say(database, second, 3_000_000, "USD", "grow", NOW)
        session = _research(database, second)
        _searched(database, session, existing)

        financial.submit(database, session, _linked(existing, amount=False), NOW)

        assert viewed(database, first)["amount_cents"] == 3_000_000
        assert viewed(database, second)["amount_cents"] == 3_000_000
        assert _in_play(database) == [dict(book="grow", currency="USD", amount_cents=3_000_000)]


def test_the_users_figure_on_a_card_research_called_an_answer_is_kept() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        answer = {
            "category": "answer",
            "reason": "A note with no money in it.",
            "goal": "Keep a note",
            "success_condition": "The note is kept.",
            "evidence": [{"source": "card", "quote": "order-7 pays 800 USD"}],
        }
        apply(database, key, Assessment.model_validate(answer))

        assert financial_corrections.say(database, key, 3_000_000, "USD", None, NOW)
        apply(database, key, Assessment.model_validate(answer))

        kept = viewed(database, key)
        assert (kept["category"], kept["amount_cents"]) == ("grow", 3_000_000)


def _went(database: sqlite3.Connection, key: str) -> str:
    card_id = key.removeprefix("approval:")
    database.execute(
        "UPDATE approvals SET status='sent',decided_at=? WHERE id=?", (time.time(), card_id)
    )
    return card_id


def test_the_months_answers_and_the_records_marked_answer_are_the_cards_tagged_answer() -> None:
    with closing(connect()) as database:
        valued = prepare(database)
        apply(database, valued, finding())
        answered = prepare(database, order="order-8")
        apply(
            database,
            answered,
            Assessment.model_validate(
                {
                    "category": "answer",
                    "reason": "No money in it.",
                    "goal": "Say when",
                    "success_condition": "They know when.",
                    "evidence": [{"source": "card", "quote": "order-8 pays 800 USD"}],
                }
            ),
        )
        went = {_went(database, valued): False, _went(database, answered): True}
        month = month_worth.month_of(None, now=time.time(), zone=UTC)

        assert month_worth.answers(database, month) == 1
        marked = {
            entry.id.removeprefix(trail_cards.CARD): entry.answer
            for entry in trail_cards.decided_cards(database)
        }
        assert marked == went


def test_the_findings_the_user_reads_under_how_are_asked_for_in_words_not_ids() -> None:
    """Live 2026-11-06 How sure read "outcome 85fafefc…" and "connected_now empty": the contract
    never said the user reads these fields."""
    fields = Assessment.model_json_schema()["properties"]
    for shown in ("reason", "goal", "success_condition", "unknown_reason", "uncertainty"):
        assert "never an id" in fields[shown]["description"], shown
    assert "never an id" in fields["assumptions"]["description"]


PILOT = "We could consider a $70,000 pilot after scope approval"


def _pilot(resource: str, quote: str = PILOT, dollars: str = "70000") -> Assessment:
    """Research finding the pilot worth `dollars` once, naming the deal's record `resource`."""
    return Assessment.model_validate(
        {
            "category": "grow",
            "reason": "Acme runs the pilot once its scope is approved.",
            "goal": "Win the Acme pilot",
            "success_condition": "Acme approves the scope and signs the pilot.",
            "identity": {"resource": resource, "scope": "pilot"},
            "evidence": [{"source": "card", "quote": quote}],
            "amount": {"unit_amount": dollars, "currency": "USD"},
        }
    )


def _wake_up(database: sqlite3.Connection) -> tasks.Task:
    """One Wake-up's work, as an email's event started it."""
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="event", model="test", now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=1,
        instruction="Look at what's new",
        trigger="event",
        toolset="proactive",
        owner="runner",
        now=NOW,
    )


def _prepared(
    database: sqlite3.Connection, work: tasks.Task, kind: CardKind, payload: dict[str, Any]
) -> str:
    """A waiting approval card `work` prepared; its key."""
    card = approvals.create_card(
        database,
        session_id=work.session_id,
        tool_call_id=uuid.uuid4().hex,
        connection_id=None,
        account="user@example.test",
        kind=kind,
        payload=payload,
        summary="Acme pilot",
        now=NOW,
    )
    action_reviews.bind(database, card.id, work)
    return f"approval:{card.id}"


def _reply(database: sqlite3.Connection, work: tasks.Task, quote: str = PILOT) -> str:
    return _prepared(
        database,
        work,
        "email.send",
        {"to": ["buyer@acme.com"], "subject": "Re: pilot", "body": f"You wrote: {quote}."},
    )


def _comment(database: sqlite3.Connection, work: tasks.Task, quote: str = PILOT) -> str:
    return _prepared(
        database,
        work,
        "tool.action",
        {"tool": "CreateLinearComment", "arguments": {"issue": "ENG-42", "body": quote}},
    )


def _figures(database: sqlite3.Connection) -> list[dict[str, Any]]:
    return financial_accounting.figures(database, MONTH.start, MONTH.end)[0]


def test_two_cards_one_wake_up_prepared_on_one_deal_put_it_in_play_once() -> None:
    # Live 2026-11-18 (run 2026-11-18-13-55-43-9123): one Wake-up on "We could consider a
    # $70,000 pilot" prepared a reply to the buyer and a Linear comment; each card's research
    # named the pilot from its own app, so the deal became two benefits and Home said
    # "In play · Grow $140,000".
    with closing(connect()) as database:
        work = _wake_up(database)
        reply, comment = _reply(database, work), _comment(database, work)
        apply(database, reply, _pilot("buyer@acme.com"))
        apply(database, comment, _pilot("ENG-42"))
        cards = financial.views(database, [reply, comment])
        assert cards[reply]["outcome_id"] != cards[comment]["outcome_id"]

        assert _figures(database) == [dict(book="grow", currency="USD", amount_cents=7_000_000)]
        assert [cards[key]["amount_cents"] for key in (reply, comment)] == [7_000_000] * 2
        assert sorted(cards[key]["remaining_cents"] for key in (reply, comment)) == [0, 7_000_000]


def test_two_cards_one_work_prepared_with_different_amounts_both_count() -> None:
    with closing(connect()) as database:
        work = _wake_up(database)
        smaller = "A $20,000 discovery phase comes first"
        reply, comment = _reply(database, work), _comment(database, work, smaller)
        apply(database, reply, _pilot("buyer@acme.com"))
        apply(database, comment, _pilot("ENG-42", smaller, "20000"))

        assert _figures(database) == [dict(book="grow", currency="USD", amount_cents=9_000_000)]


def test_equal_amounts_two_pieces_of_work_prepared_both_count() -> None:
    with closing(connect()) as database:
        reply, comment = (
            _reply(database, _wake_up(database)),
            _comment(database, _wake_up(database)),
        )
        apply(database, reply, _pilot("buyer@acme.com"))
        apply(database, comment, _pilot("ENG-42"))

        assert _figures(database) == [dict(book="grow", currency="USD", amount_cents=14_000_000)]
