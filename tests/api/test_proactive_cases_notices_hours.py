"""Proof suite, notices and when a card leaves (docs/guides/engine/proactive-work.md, "Notices for
cards Atlas brought unasked" and "Every card leaves on its own"), the user's hours for Atlas writing
first. Each row is data: what Atlas brings, each through a Linear change's Wake-up on the whole
engine, the clock's moves, and what a Device's claim, Home and What Atlas did then show
(`tests/api/proactive_cases_notices.py`)."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from atlas.api.card_endings import EVERY
from tests.api.proactive_cases_notices import (
    At,
    Card,
    Claim,
    Ended,
    H,
    Listed,
    M,
    Row,
    hours,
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

# The user's hours for Atlas writing first hold every notice Atlas raised, urgent too, until they
# open; the user's own chat question is theirs.
NY_7AM = utc(10, 11)
HOURS = [
    Row("inside-the-hours-it-rings", (Card("a"), Claim(("a",))), hours=hours(9, 17)),
    *(
        Row(
            f"a-{kind}-before-the-hours-waits-for-them",
            (Card("a", kind), Claim(), At(2 * H - M), Claim(), At(2 * H), Claim(("a",))),
            start=NY_7AM,
            hours=hours(9, 17),
        )
        for kind in ("question", "stuck", "draft")
    ),
    Row(
        "an-urgent-card-waits-for-the-hours-too",
        (Card("a", "stuck", urgent="The offer lapses at noon."), Claim(), At(2 * H), Claim(("a",))),
        start=NY_7AM,
        hours=hours(9, 17),
    ),
    Row(
        "the-users-own-chat-draft-rings-outside-the-hours",
        (Card("a", "chat"), Claim(("a",))),
        start=NY_7AM,
        hours=hours(9, 17),
    ),
    Row(
        "a-minute-before-the-hours-end-it-rings",
        (Card("a"), Claim(("a",))),
        start=utc(9, 20, 59),
        hours=hours(9, 17),
    ),
    Row(
        "at-the-hours-end-it-waits",
        (Card("a"), Claim()),
        start=utc(9, 21),
        hours=hours(9, 17),
        day_end_hour=24,
    ),
    Row(
        "overnight-hours-ring-late-at-night",
        (Card("a"), Claim(("a",))),
        start=utc(10, 3),
        hours=hours(22, 6),
        day_end_hour=24,
    ),
    Row(
        "overnight-hours-hold-the-afternoon",
        (Card("a", "stuck"), Claim()),
        start=utc(9, 16),
        hours=hours(22, 6),
    ),
    Row(
        "a-question-held-past-the-days-end-never-rings",
        (Card("a"), Claim(), At(9 * H + timedelta(seconds=EVERY)), Ended("a"), At(11 * H), Claim()),
        start=utc(9, 16),
        hours=hours(22, 6),
    ),
    Row(
        "with-no-time-zone-the-hours-cant-hold-it",
        (Card("a"), Claim(("a",))),
        zone=None,
        start=NY_7AM,
        hours=hours(9, 17),
    ),
    Row(
        "tokyos-hours-open-at-midnight-utc",
        (Card("a"), Claim(), At(H), Claim(("a",))),
        zone="Asia/Tokyo",
        start=utc(9, 23),
        hours=hours(9, 17),
    ),
    Row(
        "the-hours-and-the-limit-together",
        (Card("a"), Card("b"), Claim(), At(2 * H), Claim(("a",)), Listed(("a", "b"))),
        start=NY_7AM,
        hours=hours(9, 17),
        daily=1,
    ),
]


@pytest.mark.parametrize("row", rows(HOURS))
def test_notices_and_card_endings(
    row: Row,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_row(row, rpc, browser, fake_openai, clock, monkeypatch)
