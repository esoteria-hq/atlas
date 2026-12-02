"""Proof suite, the Wake-up's work: what a Wake-up an email started does with Open items and cards,
end to end (docs/guides/engine/proactive-work.md, docs/adr/2026-11-01-an-open-item-has-one-card.md):
news joins an item's card, a draft waits on the user unless an Allow rule covers it, and the run
is told to act ahead and ask only for what only the user has. The rows:
tests/api/proactive_cases_work_rows.py."""

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases import Case, World, run
from tests.api.proactive_cases_work_rows import app_options as app_options
from tests.api.proactive_cases_work_rows import decision_model as decision_model
from tests.api.proactive_cases_work_rows import (
    news_cases,
    params,
    prompt_cases,
    rule_cases,
    sending_cases,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe


@pytest.mark.parametrize(
    "case", params(news_cases() + sending_cases() + rule_cases() + prompt_cases())
)
def test_a_wake_ups_work_on_open_items_and_cards(
    case: Case,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    run(World(rpc, browser, fake_openai, clock, decision_model, fake_google), case)
