"""Proof suite, the Round: each row is data, run through the whole engine on a moved clock
(`tests/api/proactive_cases_round_tables.py`). A round may not set a Next check to now, and the next
round hears how each Wake-up it started ended (docs/adr/2026-11-05-the-round-starts-wake-ups.md)."""

import pytest

from tests.api.proactive_cases_round_tables import (
    RoundCase,
    check_and_next_round_cases,
    run_round_case,
)
from tests.api.proactive_cases_round_tables import app_options as app_options
from tests.api.proactive_cases_round_tables import clock as clock
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id) for c in check_and_next_round_cases()])
def test_the_round_starts_a_wake_up_or_says_why_not(
    case: RoundCase, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    run_round_case(case, rpc, fake_openai, clock)
