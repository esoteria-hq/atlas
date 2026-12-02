"""The verify-atlas skill's Stackless fixture (`stackless-engine.py`) runs its scripted campaign
through the engine as `up --fixture stackless` does: the user's ask gets the Quote card, and Pay
and start carries the task on to find the companies, people and work emails the fixture's fake
suppliers hold, then plan, write and launch, so the receipt counts what was found. The quote's
turn ends on SendToUser (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md), so the
paid run starts after that call's output."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from atlas.integrations.blitz import KEY_NAME
from tests.api.rpc import Rpc
from tests.api.sales_quotes import receipt_update, save_address
from tests.api.slack_cards import decide
from tests.fakes.fake_blitz import KEY as BLITZ_KEY
from tests.fakes.fake_blitz import FakeBlitz
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI

SKILL = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas"
ASK = "Find heads of sales at US Series A fintechs and email them"


def stackless_engine() -> ModuleType:
    """The fixture engine as a module, its `fixture_model` beside it importable."""
    specification = importlib.util.spec_from_file_location(
        "stackless_engine", SKILL / "stackless-engine.py"
    )
    assert specification and specification.loader
    engine = importlib.util.module_from_spec(specification)
    sys.path.insert(0, str(SKILL))
    try:
        specification.loader.exec_module(engine)
    finally:
        sys.path.remove(str(SKILL))
    return engine


@pytest.fixture
def engine() -> ModuleType:
    return stackless_engine()


@pytest.fixture
def stackless(engine: ModuleType, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The fixture's scripted model and fake suppliers; the Blitz key it sets is undone after."""
    monkeypatch.setenv(KEY_NAME, BLITZ_KEY)
    return engine.Fixture()


@pytest.fixture
def fake_openai(stackless: Any) -> FakeOpenAI:
    return stackless.model


@pytest.fixture
def fake_blitz(stackless: Any) -> FakeBlitz:
    return stackless.blitz


@pytest.fixture
def fake_instantly(stackless: Any) -> FakeInstantly:
    return stackless.instantly


def test_pay_and_start_carries_the_scripted_campaign_on_to_its_finds_and_launch(
    engine: ModuleType, stackless: Any, rpc: Rpc
) -> None:
    engine.switched_on(stackless)
    save_address(rpc)
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, ASK)
    [card] = rpc.call("approval.list")["cards"]

    decide(rpc, card, "approve")

    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]
    found = {line["step"]: (line["found"], line["quoted"]) for line in receipt["lines"]}
    assert found["companies"] == (3, 10)
    assert found["people"] == (4, 50)
    assert found["work_emails"] == (3, 50)
    launched = [r for r in stackless.instantly.requests if r.path.endswith("/activate")]
    assert len(launched) == 1
