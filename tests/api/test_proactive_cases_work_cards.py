"""Proof suite, the Wake-up's work: what a Wake-up an email started does with Open items and cards,
end to end (docs/guides/engine/proactive-work.md, docs/adr/2026-11-01-an-open-item-has-one-card.md):
every card of Atlas's own work belongs to one item, an item has one card, a card whose ask is done
is withdrawn with why, and a card refused says why; its heading never only holds its place and its
own moment is never already past. The rows: tests/api/proactive_cases_work_rows.py."""

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases import Case, World, run
from tests.api.proactive_cases_work_rows import app_options as app_options
from tests.api.proactive_cases_work_rows import cards_cases, params, refused_card_cases
from tests.api.proactive_cases_work_rows import decision_model as decision_model
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe


@pytest.mark.parametrize("case", params(cards_cases() + refused_card_cases()))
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
