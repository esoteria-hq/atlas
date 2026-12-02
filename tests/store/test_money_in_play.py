"""Which cards keep their money in play: a draft counts while it may still go or has gone
(waiting, sending, sent, unknown, failed with Try again), and stops once the user dismissed it or
Atlas withdrew it, as does an Atlas card the user dismissed (`financial_accounting.in_play`,
docs/adr/2026-10-25-a-draft-and-the-work-that-prepared-it-count-once.md)."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC
from typing import Any

import pytest

from atlas.store import (
    approvals,
    execution_attention,
    failed_cards,
    financial,
    financial_accounting,
)
from atlas.store.db import connect
from atlas.store.month_worth import month_of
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


def _money(database: sqlite3.Connection) -> tuple[list[dict[str, Any]], int]:
    """Home's in-play totals, and what What makes it up adds to."""
    summary = financial.summary(database, month_of("2026-10", now=NOW, zone=UTC))
    behind = sum(o["remaining_cents"] or 0 for o in summary["outcomes"])
    return summary["in_play"], behind


def _draft(database: sqlite3.Connection) -> str:
    """A waiting draft that puts the Halvard quote in play; its card id."""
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


def _work(database: sqlite3.Connection) -> int:
    """How much SQLite's machine ran to read what is in play, in thousands of its steps."""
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
    # Live 2026-11-11 a profile of 1,740 researched cards read it in a second, every card list and
    # money read among them, as each benefit looked through every card for its own.
    with closing(connect()) as database:
        _benefits(database, 0, 150)
        before = _work(database)
        _benefits(database, 150, 150)

        assert _work(database) < 3 * before
