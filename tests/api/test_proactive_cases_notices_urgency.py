"""Proof suite, notices and when a card leaves (docs/guides/engine/proactive-work.md, "Notices for
cards Atlas brought unasked" and "Every card leaves on its own"), how soon a card needs the user,
from its item's deadline. Each row is data: what Atlas brings, each through a Linear change's Wake-
up on the whole engine, the clock's moves, and what a Device's claim, Home and What Atlas did then
show (`tests/api/proactive_cases_notices.py`)."""

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases_notices import (
    Card,
    H,
    M,
    Row,
    Urgency,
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

# How soon a card needs the user, from its item's deadline (store/card_urgency.py): now within
# four hours, today within the user's day, else whenever; a stated urgent reason is now.
URGENCY = [
    Row(
        f"urgency-deadline-in-{label}-is-{expected}",
        (Card("a", deadline=deadline), Urgency("a", expected)),
        zone=zone,
    )
    for label, deadline, expected, zone in (
        ("none", None, "whenever", "UTC"),
        ("1h", H, "now", "UTC"),
        ("4h", 4 * H, "now", "UTC"),
        ("4h1m", 4 * H + M, "today", "UTC"),
        ("8h", 8 * H, "today", "UTC"),
        ("10h-utc", 10 * H, "whenever", "UTC"),
        ("10h-new-york", 10 * H, "today", "America/New_York"),
        ("13h-new-york", 13 * H, "whenever", "America/New_York"),
        ("3-days", 72 * H, "whenever", "UTC"),
    )
] + [
    Row(
        "urgency-an-urgent-reason-is-now",
        (Card("a", "stuck", urgent="The offer lapses today."), Urgency("a", "now")),
        zone="UTC",
    ),
    Row(
        "urgency-a-stuck-card-with-a-close-deadline-is-now",
        (Card("a", "stuck", deadline=2 * H), Urgency("a", "now")),
        zone="UTC",
    ),
    Row(
        "urgency-a-result-needs-nothing",
        (Card("a", "result", deadline=H), Urgency("a", None)),
        zone="UTC",
    ),
]


@pytest.mark.parametrize("row", rows(URGENCY))
def test_notices_and_card_endings(
    row: Row,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_row(row, rpc, browser, fake_openai, clock, monkeypatch)
