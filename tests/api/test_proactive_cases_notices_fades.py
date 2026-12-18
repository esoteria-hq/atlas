"""Proof suite, notices and when a card leaves (docs/guides/engine/proactive-work.md, "Notices
for cards Atlas brought unasked" and "Every card leaves on its own"), a result fading off Home,
and a draft ending with its card."""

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
    Seen,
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

FADES = [
    Row(
        f"a-result-fades-{name}",
        (
            Card("a", "result", useful_until=moment),
            *((Seen("a"),) if seen else ()),
            At(after - M),
            Listed(("a",)),
            At(after),
            Listed(gone=("a",)),
            InTrail("a"),
        ),
        **extra,
    )
    for name, moment, after, seen, extra in cast(
        list[tuple[str, str, timedelta, bool, dict[str, Any]]],
        [
            ("at-the-days-end-when-seen", "", DAY_END, True, {}),
            ("at-48h-when-unseen", "", 48 * H, False, {}),
            ("at-its-moment", "2026-10-09T13:00", 2 * H, False, {}),
            ("at-the-days-end-before-a-later-moment", "2026-10-10T09:00", DAY_END, True, {}),
            ("after-a-whole-day-with-no-zone", "", 24 * H, True, {"zone": None}),
            ("at-a-midnight-day-end", "", 13 * H, True, {"day_end_hour": 24}),
        ],
    )
]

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
