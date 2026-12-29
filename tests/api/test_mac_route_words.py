"""The user sees which route Atlas browses from: every `computer.update` names it, and a session
that used the cloud computer hears again the moment a Mac's route attaches or goes."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.test_ws_waking import open_pricing
from tests.api.tool_runs import Json, run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tunnel_endpoint import FakeTunnelEndpoint
from tests.waits import HANG_GUARD

FALLBACK = "Your Mac isn't connected, so browsing from the cloud."
OPENED = f"Opened Acme pricing ({PRICING})."


@pytest.fixture
def tunnel() -> FakeTunnelEndpoint:
    return FakeTunnelEndpoint()


@pytest.fixture
def app_options(tunnel: FakeTunnelEndpoint) -> dict[str, Any]:
    return {"run_briefs": False, "mac_tunnel": tunnel.open}


@pytest.fixture(autouse=True)
def named(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)


def updates(events: list[Json]) -> list[Json]:
    return [event["payload"] for event in events if event["type"] == "computer.update"]


def next_update(rpc: Rpc, session_id: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        heard = [
            event["payload"]
            for event in rpc.received()
            if event["type"] == "computer.update" and event["session_id"] == session_id
        ]
        if heard:
            return heard[-1]
        time.sleep(0.02)
    raise AssertionError("the session heard no computer.update")


def test_every_update_names_the_route_and_a_session_hears_the_route_change_at_once(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, tunnel: FakeTunnelEndpoint
) -> None:
    events = open_pricing(fake_openai, rpc)
    session_id = events[-1]["session_id"]
    assert updates(events)[-1]["route"] == "cloud"

    with client.websocket_connect("/mac-route"):
        tunnel.wait_until_attached()
        heard = next_update(rpc, session_id)
        assert (heard["state"], heard["route"]) == ("ready", "mac")

        assert updates(open_pricing(fake_openai, rpc))[-1]["route"] == "mac"

    heard = next_update(rpc, session_id)
    assert (heard["state"], heard["route"]) == ("ready", "cloud")


def test_a_page_on_another_name_for_the_users_zone_says_nothing_of_it(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    # Chrome names India's zone Asia/Calcutta; the user's computer, Asia/Kolkata.
    config.save_rep_timezone("Asia/Kolkata")
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="", time_zone="Asia/Calcutta")

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert "clock" not in called.result
