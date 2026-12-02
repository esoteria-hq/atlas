"""Proof suite, notices and when a card leaves (docs/guides/engine/proactive-work.md, "Notices for
cards Atlas brought unasked" and "Every card leaves on its own"), when a question, a ready-to-
approve card and a stuck card end: their own moment, their item's deadline, the end of the user's
working day. Each row is data: what Atlas brings, each through a Linear change's Wake-up on the
whole engine, the clock's moves, and what a Device's claim, Home and What Atlas did then show
(`tests/api/proactive_cases_notices.py`)."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.card_endings import EVERY
from tests.api.proactive_cases_notices import (
    DAY_END,
    Answered,
    At,
    Card,
    DraftGone,
    Ended,
    H,
    InTrail,
    Listed,
    M,
    Row,
    Step,
    rows,
    run_row,
    utc,
)
from tests.api.proactive_cases_notices import linear_clock as linear_clock
from tests.api.proactive_cases_notices import linear_options as linear_options
from tests.api.proactive_cases_notices import nobody_asked as nobody_asked
from tests.api.rpc import Rpc
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


def ends(card: Card, after: timedelta, **row: Any) -> Row:
    """`card` stays on Home a minute before `after` and has ended once the five-minute pass comes
    after it."""
    steps: tuple[Step, ...] = (
        card,
        At(after - M),
        Listed(shown=(card.label,)),
        At(after + timedelta(seconds=EVERY)),
        Ended(card.label),
    )
    if card.kind == "draft":
        steps += (DraftGone(card.label),)
    return Row(row.pop("id"), steps, **row)


ENDS = [
    *(
        ends(Card("a", kind), DAY_END, id=f"a-{kind}-ends-at-the-days-end")
        for kind in ("question", "stuck", "draft")
    ),
    ends(Card("a", useful_until="2026-10-09T13:00"), 2 * H, id="a-question-ends-at-its-moment"),
    ends(
        Card("a", "stuck", useful_until="2026-10-09T14:00"),
        3 * H,
        id="a-stuck-card-ends-at-its-moment",
    ),
    ends(Card("a", deadline=3 * H), 3 * H, id="a-question-ends-at-its-items-deadline"),
    ends(Card("a", "stuck", deadline=5 * H), 5 * H, id="a-stuck-card-ends-at-its-items-deadline"),
    ends(
        Card("a", deadline=90 * M, useful_until="2026-10-09T13:00"),
        90 * M,
        id="the-deadline-before-the-moment-ends-it",
    ),
    ends(
        Card("a", deadline=4 * H, useful_until="2026-10-09T12:00"),
        H,
        id="the-moment-before-the-deadline-ends-it",
    ),
    ends(Card("a", deadline=30 * H), DAY_END, id="the-days-end-before-a-later-deadline-ends-it"),
    ends(
        Card("a", useful_until="2026-10-10T10:00"),
        DAY_END,
        id="a-moment-past-the-days-end-is-cut-back-to-it",
    ),
    ends(Card("a"), 13 * H, id="a-day-ending-at-midnight", day_end_hour=24),
    ends(Card("a"), 3 * H, id="a-day-ending-at-two-in-the-afternoon", day_end_hour=14),
    ends(Card("a"), 24 * H, id="with-no-time-zone-a-card-lasts-a-whole-day", zone=None),
    ends(Card("a"), 23 * H, id="a-card-after-the-days-end-lasts-to-the-next", start=utc(10, 1)),
    ends(Card("a"), 5 * H, id="tokyos-day-ends-at-20-there", zone="Asia/Tokyo", start=utc(10, 6)),
    Row(
        "a-moment-already-past-is-refused-and-asked-again",
        (
            Card("a", late_moment="2026-10-09T10:00"),
            Answered("already passed"),
            At(DAY_END - M),
            Listed(("a",)),
            At(DAY_END + timedelta(seconds=EVERY)),
            Ended("a"),
        ),
    ),
    Row(
        "a-results-never-end-as-unanswered",
        (Card("a", "result"), At(DAY_END + timedelta(seconds=EVERY)), InTrail("a")),
    ),
    Row(
        "two-cards-end-each-at-its-own-time",
        (
            Card("a", useful_until="2026-10-09T12:00"),
            Card("b"),
            At(H + timedelta(seconds=EVERY)),
            Ended("a"),
            Listed(("b",)),
            At(DAY_END + timedelta(seconds=EVERY)),
            Ended("b"),
        ),
    ),
]


@pytest.mark.parametrize("row", rows(ENDS))
def test_notices_and_card_endings(
    row: Row,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_row(row, rpc, browser, fake_openai, clock, monkeypatch)
