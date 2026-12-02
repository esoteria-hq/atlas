"""Proof suite, the Round: each row is data, run through the whole engine on a moved clock
(`tests/api/proactive_cases_round_tables.py`). The Round starts a Wake-up for an Open item needing
work now (`StartWakeUp`), refused, saying why, for an item closed, paused, stopped or unknown,
already started this round, or its work waiting on the user's answer
(docs/adr/2026-11-05-the-round-starts-wake-ups.md)."""

import pytest

from tests.api.proactive_cases_round_tables import RoundCase, run_round_case, starting_cases
from tests.api.proactive_cases_round_tables import app_options as app_options
from tests.api.proactive_cases_round_tables import clock as clock
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize("case", [pytest.param(c, id=c.id) for c in starting_cases()])
def test_the_round_starts_a_wake_up_or_says_why_not(
    case: RoundCase, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    run_round_case(case, rpc, fake_openai, clock)
