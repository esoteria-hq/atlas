"""Proof suite, the Round: each row is data, run through the whole engine on a moved clock
(`tests/api/proactive_cases_round_tables.py`). No round comes before the user's time zone is known,
with proactivity off, or with nothing to go over; the user's day start, day end and spacing move the
rounds; and the day's last round closes the day (`docs/guides/engine/config.md`,
`proactivity.rounds`)."""

import pytest

from tests.api.proactive_cases_round_tables import WhenCase, run_when_case, when_cases
from tests.api.proactive_cases_round_tables import app_options as app_options
from tests.api.proactive_cases_round_tables import clock as clock
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(c, id=c.id)
        for c in [
            c
            for c in when_cases()
            if not c.id.startswith(("utc-", "new-york-", "tokyo-", "kolkata-"))
        ]
    ],
)
def test_a_round_comes_only_in_the_users_day(
    case: WhenCase, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    run_when_case(case, rpc, fake_openai, clock)
