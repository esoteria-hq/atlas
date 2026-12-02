"""The verify-atlas scenario of a chat's send an engine restart cuts off
(`.claude/skills/verify-atlas/send_across_restart.py`): what the fixture keeps as the send lands
brings the restarted engine the same Gmail, so its start-up look finds the send in Sent, and the
wake that follows has its scripted reply."""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store.approvals import find_card
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until

SKILL = Path(__file__).resolve().parents[2] / ".claude/skills/verify-atlas"
ADDRESS = "dana@verification.example"


def _scenario() -> ModuleType:
    """The scenario's module, its sibling `card_tour` importable as the fixture has it."""
    sys.path.insert(0, str(SKILL))
    try:
        specification = importlib.util.spec_from_file_location(
            "send_across_restart", SKILL / "send_across_restart.py"
        )
        assert specification and specification.loader
        module = importlib.util.module_from_spec(specification)
        specification.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(SKILL))


def test_a_send_cut_off_by_a_restart_is_found_in_sent_and_its_chat_is_told(
    fake_openai: FakeOpenAI, clock: MovableClock, tmp_path: Path
) -> None:
    scenario = _scenario()
    fake_google = scenario.LandingGoogle()
    fixture = SimpleNamespace(
        model=fake_openai, google=fake_google, address=ADDRESS, run_folder=tmp_path
    )
    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        connect_google(rpc, client, fake_google, ADDRESS)
        scenario.SCENARIOS["email-nina"](fixture)
        session = rpc.call("session.create")["session_id"]
        card = card_of(rpc.submit(session, scenario.ASK))
        scenario.SCENARIOS["hold-landed-send"](fixture)
        held = fake_google.answer_hold
        assert held is not None
        decide(rpc, card, "approve")
        held.wait_reached()
    assert (tmp_path / scenario.SAVED).exists()

    # The restarted fixture: a fresh fake Google, given back what the first one kept.
    restarted = FakeGoogle()
    assert scenario.restore(restarted, fake_openai, tmp_path)
    asked = len(fake_openai.requests)
    app = create_app(
        openai=fake_openai.client(), providers=Providers(restarted.provider()), clock=clock
    )
    with rep_client(app) as client, client.websocket_connect("/ws"):
        until(lambda: (found := find_card(connect(), card["id"])) and found.status == "sent")
        told = until(
            lambda: [
                body
                for body in map(json.dumps, fake_openai.requests[asked:])
                if "pressed Send" in body
            ]
        )
    assert len(told) == 1
    # The one send that landed before the restart, and none after it.
    assert len(restarted.sent(ADDRESS)) == 1
    assert not [r for r in restarted.requests if r.url.path.endswith("/messages/send")]
