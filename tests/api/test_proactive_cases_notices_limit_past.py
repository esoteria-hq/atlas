"""Proof suite, notices and when a card leaves (docs/guides/engine/proactive-work.md, "Notices for
cards Atlas brought unasked" and "Every card leaves on its own"), the day's limit of cards that
ring: the user's own number over the setting, an urgent reason ringing past the limit, a later card
quiet but on Home, and a card that ended before it showed. Each row is data, each card through a
Linear change's Wake-up on the whole engine (`tests/api/proactive_cases_notices_limits.py`)."""

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases_notices import Row, rows, run_row
from tests.api.proactive_cases_notices import linear_clock as linear_clock
from tests.api.proactive_cases_notices import linear_options as linear_options
from tests.api.proactive_cases_notices import nobody_asked as nobody_asked
from tests.api.proactive_cases_notices_limits import PAST_THE_LIMIT
from tests.api.rpc import Rpc
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize("row", rows(PAST_THE_LIMIT))
def test_notices_and_card_endings(
    row: Row,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_row(row, rpc, browser, fake_openai, clock, monkeypatch)
