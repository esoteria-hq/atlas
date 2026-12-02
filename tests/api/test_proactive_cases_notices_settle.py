"""Proof suite, notices and when a card leaves (docs/guides/engine/proactive-work.md, "Notices for
cards Atlas brought unasked" and "Every card leaves on its own"), the two-minute settle: a card
Atlas brought unasked rings only once it has settled. Each row is data: what Atlas brings, each
through a Linear change's Wake-up on the whole engine, the clock's moves, and what a Device's claim,
Home and What Atlas did then show (`tests/api/proactive_cases_notices.py`)."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases_notices import (
    At,
    Card,
    Claim,
    Compare,
    Compared,
    Listed,
    M,
    Row,
    rows,
    run_row,
)
from tests.api.proactive_cases_notices import linear_clock as linear_clock
from tests.api.proactive_cases_notices import linear_options as linear_options
from tests.api.proactive_cases_notices import nobody_asked as nobody_asked
from tests.api.rpc import Rpc
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

# The two-minute settle: a card Atlas brought unasked rings only once it has settled; the user's
# own chat question doesn't wait.
SETTLES = [
    *(
        Row(
            f"a-{kind}-settles-{int(wait.total_seconds())}s-before-ringing",
            (Card("a", kind), At(wait), Claim(("a",) if wait >= 2 * M else ())),
            settle=120,
        )
        for kind in ("question", "stuck", "draft")
        for wait in (timedelta(0), 119 * timedelta(seconds=1), 2 * M, 30 * M)
    ),
    Row(
        "one-settling-card-needs-no-comparison",
        (Card("a"), At(3 * M), Claim(("a",)), Compared(0)),
        settle=120,
    ),
    Row(
        "a-comparison-withdraws-a-duplicate-before-it-rings",
        (
            Card("a"),
            Card("b"),
            Compare(withdraws="b"),
            At(3 * M),
            Claim(("a",)),
            Listed(shown=("a",), gone=("b",)),
            Compared(2),
        ),
        settle=120,
    ),
    Row(
        "a-comparison-finding-no-duplicate-lets-both-ring",
        (Card("a"), Card("b", "stuck"), Compare(), At(3 * M), Claim(("a", "b")), Compared(1)),
        settle=120,
    ),
    Row(
        "a-result-never-rings-after-the-settle",
        (Card("a", "result"), At(3 * M), Claim()),
        settle=120,
    ),
    Row(
        "the-users-chat-draft-rings-at-once-under-the-settle",
        (Card("a", "chat"), Claim(("a",))),
        settle=120,
    ),
]


@pytest.mark.parametrize("row", rows(SETTLES))
def test_notices_and_card_endings(
    row: Row,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_row(row, rpc, browser, fake_openai, clock, monkeypatch)
