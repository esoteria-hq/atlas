"""Proof suite, waking: which email wakes Atlas and which it leaves asleep, by the Decision model's
answers (docs/adr/2026-11-01-jev-decides-which-ambient-events-wake-atlas.md,
docs/adr/2026-11-11-automated-mail-wakes-atlas-only-when-asked.md): the nothing_to_act_on and
nothing_new stops hold unless a yes that lifts each is sure enough, and two stops need both lifted.
Each row is one email through Gmail's notice, the Decision model's scores, and the row it leaves in
the Wake-up inbox (`tests/api/proactive_cases_waking.py`)."""

import pytest
from fastapi.testclient import TestClient

from tests.api.proactive_cases import Case, World, run
from tests.api.proactive_cases_waking import app_options as app_options
from tests.api.proactive_cases_waking import decision_model as decision_model
from tests.api.proactive_cases_waking import lift_cases, params
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe


@pytest.mark.parametrize(
    "case",
    params([c for c in lift_cases() if c.id.split("-")[0] not in ("users_rule", "automated")]),
)
def test_a_change_wakes_atlas_or_leaves_it_asleep(
    case: Case,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    run(World(rpc, browser, fake_openai, clock, decision_model, fake_google), case)
