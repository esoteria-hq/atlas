"""Proof suite, notices and when a card leaves (docs/guides/engine/proactive-work.md, "Notices for
cards Atlas brought unasked" and "Every card leaves on its own"), a result fading off Home, and a
draft ending with its card. Each row is data: what Atlas brings, each through a Linear change's
Wake-up on the whole engine, the clock's moves, and what a Device's claim, Home and What Atlas did
then show (`tests/api/proactive_cases_notices.py`)."""

from datetime import timedelta
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas.api.card_endings import EVERY
from tests.api.proactive_cases_notices import (
    DAY_END,
    At,
    Card,
    Claim,
    DraftGone,
    H,
    InTrail,
    Listed,
    M,
    Row,
    Stop,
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

# A result fades off Home at its moment or the end of the day, and stays in What Atlas did.
FADES = [
    Row(
        f"a-result-fades-{name}",
        (
            Card("a", "result", useful_until=moment),
            At(after - M),
            Listed(("a",)),
            At(after),
            Listed(gone=("a",)),
            InTrail("a"),
        ),
        **extra,
    )
    for name, moment, after, extra in cast(
        list[tuple[str, str, timedelta, dict[str, Any]]],
        [
            ("at-the-days-end", "", DAY_END, {}),
            ("at-its-moment", "2026-10-09T13:00", 2 * H, {}),
            ("at-the-days-end-before-a-later-moment", "2026-10-10T09:00", DAY_END, {}),
            ("after-a-whole-day-with-no-zone", "", 24 * H, {"zone": None}),
            ("at-a-midnight-day-end", "", 13 * H, {"day_end_hour": 24}),
        ],
    )
]

# A draft ends with its card, and one of stopped work leaves Needs you.
DRAFTS = [
    Row(
        "a-draft-leaves-needs-you-when-the-user-stops-its-work",
        (Card("a", "draft"), Stop("a"), At(timedelta(seconds=EVERY + 1)), DraftGone("a"), Claim()),
    ),
    Row(
        "a-question-stopped-by-the-user-never-rings",
        (Card("a"), Stop("a"), Claim()),
    ),
    Row(
        "a-stuck-card-stopped-by-the-user-never-rings",
        (Card("a", "stuck"), Stop("a"), Claim()),
    ),
]


@pytest.mark.parametrize("row", rows(FADES + DRAFTS))
def test_notices_and_card_endings(
    row: Row,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_row(row, rpc, browser, fake_openai, clock, monkeypatch)
