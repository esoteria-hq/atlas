"""Which cards keep their money in play (`financial_accounting.in_play`,
docs/adr/2026-10-25-a-draft-and-the-work-that-prepared-it-count-once.md)."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC
from typing import Any

import pytest

from atlas.approvals import card_worth
from atlas.store import (
    approvals,
    execution_attention,
    failed_cards,
    financial,
    financial_accounting,
    financial_corrections,
    rolodex_history,
    rolodex_people,
    sessions,
)
from atlas.store.db import connect
from atlas.store.financial_models import Evidence
from atlas.store.month_worth import month_of
from tests.api.rolodex_page_seeds import write_pilot
from tests.store.test_financial import (
    NOW,
    QUOTE,
    apply,
    finding,
    halvard,
    prepare,
    viewed,
    work_that_prepared,
)

_IN_PLAY = [{"book": "grow", "currency": "USD", "amount_cents": 74_000_000}]
_ORDER = "order-7 pays 800 USD; direct costs 50 USD."


def _money(database: sqlite3.Connection) -> tuple[list[dict[str, Any]], int]:
    summary = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))
    behind = sum(o["remaining_cents"] or 0 for o in summary["outcomes"])
    return summary["in_play"], behind


def _draft(database: sqlite3.Connection) -> str:
    key = prepare(database, order="Halvard quote", body=f"Ingrid, {QUOTE}")
    apply(database, key, halvard("Halvard quote"))
    assert _money(database) == (_IN_PLAY, 74_000_000)
    return key.removeprefix("approval:")


def _approved(database: sqlite3.Connection, card_id: str) -> None:
    card = approvals.find_card(database, card_id)
    assert card is not None
    assert approvals.start_sending(database, card_id, card.payload, now=NOW, by="pressed")


def _sending(database: sqlite3.Connection, card_id: str) -> None:
    _approved(database, card_id)


def _ended(status: Any) -> Callable[[sqlite3.Connection, str], None]:
    def end(database: sqlite3.Connection, card_id: str) -> None:
        _approved(database, card_id)
        assert approvals.finish(database, card_id, status)

    return end


@pytest.mark.parametrize(
    "becomes",
    [_sending, _ended("sent"), _ended("unknown"), _ended("failed")],
    ids=["sending", "sent", "unknown", "failed with Try again"],
)
def test_a_draft_that_may_go_or_has_gone_keeps_its_money_in_play(
    becomes: Callable[[sqlite3.Connection, str], None],
) -> None:
    with closing(connect()) as database:
        card_id = _draft(database)

        becomes(database, card_id)

        assert _money(database) == (_IN_PLAY, 74_000_000)


@pytest.mark.parametrize("goal", ["achieved", "lost", "cancelled"])
def test_a_finding_whose_goal_is_settled_puts_nothing_in_play(goal: str) -> None:
    with closing(connect()) as database:
        key = prepare(database, order="Halvard quote", body=f"Ingrid, {QUOTE}")
        settled = halvard("Halvard quote").model_copy(update={"goal_status": goal})
        apply(database, key, settled)

        assert _money(database) == ([], 0)
        assert viewed(database, key)["remaining_cents"] == 0


def test_a_finding_kept_before_goals_were_tracked_keeps_its_money_in_play() -> None:
    with closing(connect()) as database:
        _draft(database)
        database.execute(
            "UPDATE financial_outcomes SET assessment=json_remove(assessment,'$.goal_status')"
        )

        assert _money(database) == (_IN_PLAY, 74_000_000)


def test_a_closed_goal_an_earlier_clear_left_live_stays_out_of_play_until_research_reopens_it() -> (
    None
):
    reopened = "order-7 is back on: it pays 800 USD; direct costs 50 USD."
    with closing(connect()) as database:
        key = prepare(database)
        apply(database, key, finding())
        database.execute("UPDATE financial_outcomes SET closed=1")

        assert _money(database) == ([], 0)
        apply(database, key, finding())
        assert _money(database) == ([], 0)
        apply(
            database,
            key,
            finding().model_copy(
                update={"reopen_evidence": Evidence(source="receipt", quote=reopened)}
            ),
            evidence=reopened,
        )
        assert _money(database) == (
            [{"book": "grow", "currency": "USD", "amount_cents": 75_000}],
            75_000,
        )


def test_a_draft_the_user_dismissed_puts_nothing_in_play_until_they_bring_it_back() -> None:
    with closing(connect()) as database:
        card_id = _draft(database)

        assert approvals.dismiss(database, card_id, now=NOW, by="pressed")

        assert _money(database) == ([], 0)
        assert viewed(database, f"approval:{card_id}")["remaining_cents"] == 0

        assert approvals.undismiss(database, card_id)
        assert _money(database) == (_IN_PLAY, 74_000_000)


def test_a_draft_atlas_withdrew_or_replaced_puts_nothing_in_play() -> None:
    with closing(connect()) as database:
        card_id = _draft(database)

        assert approvals.dismiss(database, card_id, now=NOW, problem="A newer draft replaced it.")

        assert _money(database) == ([], 0)


def test_a_failed_draft_the_user_dismissed_puts_nothing_in_play() -> None:
    with closing(connect()) as database:
        card_id = _draft(database)
        _ended("failed")(database, card_id)

        assert failed_cards.dismiss(database, card_id, NOW)

        assert _money(database) == ([], 0)


def test_dismissing_the_draft_doesnt_put_the_work_that_prepared_it_in_play_instead() -> None:
    with closing(connect()) as database:
        draft = prepare(database, order="Halvard quote", body=f"Ingrid, {QUOTE}")
        work = work_that_prepared(database, draft, f"Halvard PO will follow: {QUOTE}")
        apply(database, draft, halvard("Halvard quote"))
        apply(database, work, halvard("Halvard PO"))

        assert approvals.dismiss(database, draft.removeprefix("approval:"), now=NOW, by="pressed")

        assert _money(database) == ([], 0)


def test_an_atlas_card_the_user_dismissed_puts_nothing_in_play() -> None:
    with closing(connect()) as database:
        draft = prepare(database, order="Halvard call", body="Ingrid, can we talk on Thursday?")
        work = work_that_prepared(database, draft, f"Halvard PO will follow: {QUOTE}")
        apply(database, work, halvard("Halvard PO"))
        assert _money(database) == (_IN_PLAY, 74_000_000)

        execution_attention.dismiss(database, work.removeprefix("execution:"), NOW)

        assert _money(database) == ([], 0)


def _settled_under_the_users_figure(database: sqlite3.Connection, key: str) -> None:
    """Research settles the goal while the user's figure stands, then research says it is live
    again with no evidence it reopened."""
    apply(database, key, finding().model_copy(update={"goal_status": "lost"}))
    apply(database, key, finding())
    assert _money(database) == ([], 0)


def test_clearing_the_users_figure_keeps_a_goal_research_settled_out_of_play() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        apply(database, key, finding())
        assert financial_corrections.say(database, key, 60_000, "USD", "grow", NOW)
        _settled_under_the_users_figure(database, key)

        assert financial_corrections.say(database, key, None, None, None, NOW)

        assert viewed(database, key)["amount_cents"] == 75_000
        assert _money(database) == ([], 0)
        apply(database, key, finding())
        assert _money(database) == ([], 0)


def test_clearing_the_users_figure_that_money_received_paid_puts_the_rest_back_in_play() -> None:
    paid = "order-7 received 600 USD."
    received = finding(
        events=[
            {
                "event_id": "paid-7",
                "allocation": "fee",
                "amount_cents": 60_000,
                "effective_at": NOW,
                "stage": "received",
                "evidence": [{"source": "receipt", "quote": paid}],
            }
        ]
    )
    rest = ([{"book": "grow", "currency": "USD", "amount_cents": 15_000}], 15_000)
    with closing(connect()) as database:
        key = prepare(database)
        apply(database, key, received, evidence=paid)
        assert financial_corrections.say(database, key, 60_000, "USD", "grow", NOW)
        apply(database, key, received, evidence=paid)
        assert _money(database) == ([], 0)

        assert financial_corrections.say(database, key, None, None, None, NOW)

        assert _money(database) == rest
        apply(database, key, received, evidence=paid)
        assert _money(database) == rest


def test_undoing_the_users_figure_on_its_deal_keeps_a_goal_research_settled_out_of_play() -> None:
    write_pilot()
    with closing(connect()) as database:
        sessions.create_session(database, "to-priya", source="chat", model="test", now=NOW)
        card = approvals.create_card(
            database,
            session_id="to-priya",
            tool_call_id="prepare",
            connection_id=None,
            account="user@example.test",
            kind="email.send",
            payload={"to": ["priya@acme.com"], "subject": "order-7", "body": _ORDER},
            summary="Follow up order-7",
            now=NOW,
        )
        key = f"approval:{card.id}"
        card_worth.value(database, card)
        apply(database, key, finding())
        figure = card_worth.say(database, card, 60_000, currency="USD", book=None, now=NOW)
        assert figure is not None
        assert financial_corrections.say(database, key, 60_000, "USD", None, NOW)
        card_worth.onto_the_deal(database, card.id, figure, now=NOW)
        _settled_under_the_users_figure(database, key)

        before = rolodex_people.deals()
        [change] = rolodex_history.history("companies/acme.md", 1)
        rolodex_history.undo(change.id, by="user", why="Undone", users_word="Undone")
        taken = card_worth.off_the_cards(database, before, now=NOW)

        assert [card.id for card in taken] == [card.id]
        assert viewed(database, key)["amount_cents"] == 75_000
        assert _money(database) == ([], 0)


def _work(database: sqlite3.Connection) -> int:
    steps = 0

    def counted() -> int:
        nonlocal steps
        steps += 1
        return 0

    database.set_progress_handler(counted, 1_000)
    try:
        financial_accounting.in_play(database)
    finally:
        database.set_progress_handler(None, 0)
    return steps


def _benefits(database: sqlite3.Connection, start: int, count: int) -> None:
    for number in range(start, start + count):
        order = f"order-{number}"
        apply(database, prepare(database, order=order), finding(order=order))


def test_what_is_in_play_reads_in_time_that_grows_with_the_benefits_not_their_square() -> None:
    with closing(connect()) as database:
        _benefits(database, 0, 150)
        before = _work(database)
        _benefits(database, 150, 150)

        assert _work(database) < 3 * before
