"""Proof suite, notices and when a card leaves (docs/guides/engine/proactive-work.md, "Notices for
cards Atlas brought unasked" and "Every card leaves on its own"), which cards ring at all, and once.
Each row is data: what Atlas brings, each through a Linear change's Wake-up on the whole engine, the
clock's moves, and what a Device's claim, Home and What Atlas did then show
(`tests/api/proactive_cases_notices.py`)."""

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases_notices import (
    At,
    Card,
    Claim,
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

# Which cards ring at all, and once.
RINGS = [
    Row("a-question-rings", (Card("a"), Claim(("a",)))),
    Row("a-stuck-card-rings", (Card("a", "stuck"), Claim(("a",)))),
    Row("a-held-draft-rings", (Card("a", "draft"), Claim(("a",)))),
    Row("a-result-never-rings", (Card("a", "result"), Claim())),
    Row("a-quiet-end-rings-nothing", (Card("a", "quiet"), Claim())),
    Row("the-users-own-chat-draft-rings", (Card("a", "chat"), Claim(("a",)))),
    Row("a-shown-notice-rings-once", (Card("a"), Claim(("a",)), At(M), Claim())),
    Row(
        "each-card-rings-for-itself",
        (
            Card("a"),
            Card("b", "stuck"),
            Card("c", "result"),
            Card("d", "draft"),
            Claim(("a", "b", "d")),
        ),
    ),
]


@pytest.mark.parametrize("row", rows(RINGS))
def test_notices_and_card_endings(
    row: Row,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_row(row, rpc, browser, fake_openai, clock, monkeypatch)
