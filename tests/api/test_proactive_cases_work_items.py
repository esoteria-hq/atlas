"""Proof suite, the Wake-up's work: what a Wake-up an email started does with Open items and cards,
end to end (docs/guides/engine/proactive-work.md, docs/adr/2026-11-01-an-open-item-has-one-card.md):
an item is found before a second is made, a write carries its version, a close says why and a merge
hands its cards on (docs/adr/2026-11-14-an-open-item-owns-its-works-card-from-the-first-write.md).
The rows: tests/api/proactive_cases_work_rows.py."""

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases import Case, World, run
from tests.api.proactive_cases_work_rows import app_options as app_options
from tests.api.proactive_cases_work_rows import closing_cases, items_cases, params
from tests.api.proactive_cases_work_rows import decision_model as decision_model
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe


@pytest.mark.parametrize("case", params(items_cases() + closing_cases()))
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
