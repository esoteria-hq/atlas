"""The verify-atlas sample world's Link purchase (`seed-world.py --link`, under the productivity
fixture's scripted Link) is one the engine's `link.purchases` job follows as it follows a real one:
Link still waits for the user, so the card waits, an engine restart included, and its Cancel
cancels the spend request in Link."""

import importlib.util
import runpy
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_cards import decide
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_link import FakeLink
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until

type Json = dict[str, Any]

SKILL = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas"


@pytest.fixture
def app_options() -> dict[str, Any]:
    # The engine looks for its due jobs every hundredth of a second; the clock says when.
    return {"look_every": 0.01}


@pytest.fixture
def seeded_link(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """The skill's `seeded_link.py`, the one seed-world.py imports beside it."""
    specification = importlib.util.spec_from_file_location("seeded_link", SKILL / "seeded_link.py")
    assert specification and specification.loader
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    monkeypatch.setitem(sys.modules, "seeded_link", module)
    return module


def link_card(rpc: Rpc) -> Json:
    cards = rpc.call("approval.list", {"include_recent": True})["cards"]
    [card] = [c for c in cards if c["kind"] == "finance.buy" and c["purchase"]["app"] == "Link"]
    return card


def test_the_seeded_link_purchase_waits_in_link_across_a_restart_and_cancels_there(
    rpc: Rpc,
    fake_link: FakeLink,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
    seeded_link: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seeded_link.stand_in(fake_link)
    seed = SKILL / "seed-world.py"
    monkeypatch.setattr(sys, "argv", [str(seed), "--link"])
    runpy.run_path(str(seed), run_name="__main__")
    capsys.readouterr()
    asked = f"/spend_requests/{seeded_link.SPEND_REQUEST}"

    restarted = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(fake_link.provider()),
        cloud_computer=fake_cloud_computer.client(),
        look_every=0.01,
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        again = Rpc(socket)
        until(lambda: fake_link.asked("GET", asked) or link_card(again)["status"] != "pending")
        waiting = link_card(again)
        assert (waiting["status"], waiting["problem"], waiting["purchase"]["status"]) == (
            "pending",
            None,
            "Waiting for you in Link",
        )

        cancelled = decide(again, waiting, "dismiss")
    assert cancelled["purchase"]["status"] == "Cancelled"
    assert fake_link.asked("POST", f"{asked}/cancel")
    assert fake_link.spend_requests[seeded_link.SPEND_REQUEST].status == "canceled"
