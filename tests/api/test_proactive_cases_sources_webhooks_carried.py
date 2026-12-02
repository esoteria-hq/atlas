"""Proof suite, sources: the user's own signed webhooks: what a delivery carries and where it goes:
its route, its fields and size, and its routine deleted, paused or resumed. Each row is what is
delivered, what it is heard as, the rows kept and the runs started (docs/specs/2026-10-15-atlas-
event-workflows.md)."""

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases_signed_sources import (
    HOOKS_CARRIED,
    Hook,
    HookOutcome,
    custom_webhook_delivery,
)
from tests.api.proactive_cases_signed_sources import app_options as app_options
from tests.api.proactive_cases_sources import rows_of
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(("sends", "before", "outcome"), rows_of(HOOKS_CARRIED))
def test_a_custom_webhook_delivery(
    sends: tuple[Hook | int, ...],
    before: str,
    outcome: HookOutcome,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    custom_webhook_delivery(sends, before, outcome, rpc, browser, fake_openai, clock)
