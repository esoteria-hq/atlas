"""The user sees which route Atlas browses from: every `computer.update` names it, and a session
that used the cloud computer hears again the moment a Mac's route attaches or goes. A browser
step says when the Mac route is switched on but no Mac carries it, so browsing falls back to the
cloud, and a challenged step names the route the challenge was seen on, still offering Take over
(`RequestTakeOver`)."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.integrations.cloud_computer import Challenge
from atlas.integrations.cloud_computer_types import BrowsingRoute
from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import mac_on_the_line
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
    """The next `computer.update` the session hears, outside any run."""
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


def test_with_the_switch_on_and_the_mac_away_the_step_says_browsing_falls_back(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, mac_route=True):
        pass

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert called.step["summary"] == f"{OPENED} {FALLBACK}"


def test_a_mac_signed_out_with_the_switch_on_leaves_no_fallback(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, mac_route=True) as mac:
        # The gateway ends a signed-out Device's line with 1008 (atlas/gateway/relay.py).
        mac.socket.close(1008)

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert called.step["summary"] == OPENED


def test_a_mac_signed_out_and_forgotten_with_the_switch_on_leaves_no_fallback(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, mac_route=True):
        pass
    rpc.call("rep.forget_device", {"device_id": "mac-1"})

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert called.step["summary"] == OPENED


def test_a_mac_that_signs_in_again_with_the_switch_on_falls_back_again_while_away(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, mac_route=True) as mac:
        mac.socket.close(1008)
    with mac_on_the_line(client, mac_route=True):
        pass

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert called.step["summary"] == f"{OPENED} {FALLBACK}"


def test_with_the_switch_off_the_step_says_nothing_of_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, mac_route=True) as mac:
        mac.route_switched(False)

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert called.step["summary"] == OPENED


def test_with_the_switch_on_and_the_mac_carrying_the_route_there_is_no_fallback(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, tunnel: FakeTunnelEndpoint
) -> None:
    with mac_on_the_line(client, mac_route=True), client.websocket_connect("/mac-route"):
        tunnel.wait_until_attached()
        called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert called.step["summary"] == OPENED


@pytest.mark.parametrize(
    ("route", "seen"),
    [
        ("cloud", "Seen while browsing from the cloud."),
        ("mac", "Seen while browsing from your Mac's connection."),
    ],
)
def test_a_challenged_step_names_the_route_it_was_seen_on_and_still_offers_take_over(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    route: BrowsingRoute,
    seen: str,
) -> None:
    challenge = Challenge("cloudflare", "Just a moment...", route)
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="", challenge=challenge)

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    blocked = "Cloudflare is checking whether a person is browsing."
    assert called.step["summary"] == f"{OPENED} {blocked} {seen}"
    assert called.result["challenge"]["route"] == route
    assert "Try it yourself first" in called.result["message"]
    # The computerUse Subagent that met it reports it blocked; the chat hands the user the screen.
    assert (
        "report it blocked, for the run that started you to bring the user in (RequestTakeOver "
        "or a LeaveLoginCard), only if it blocks required work"
    ) in called.result["message"]


def test_a_page_whose_browser_keeps_another_clock_tells_the_model_its_zone(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_cloud_computer.page(
        PRICING, title="Acme pricing", snapshot="", time_zone="America/New_York"
    )

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert "America/New_York time" in called.result["clock"]
    assert "not the user's (Asia/Kolkata)" in called.result["clock"]
    assert called.step["summary"] == OPENED


def test_a_time_typed_or_picked_on_a_page_on_another_clock_is_read_in_that_zone_too(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    # A booking page (Calendly, HubSpot meetings, a scheduled post, a CRM due date) reads a time
    # typed into it in the browser's zone: 3 pm for a Bangalore user is 5:30 am in New York.
    config.save_rep_timezone("Asia/Kolkata")
    fake_cloud_computer.page(
        PRICING, title="Book a call", snapshot="", time_zone="America/New_York"
    )

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    clock = called.result["clock"]
    assert "type or pick" in clock
    assert "convert" in clock


def test_a_page_on_another_clock_says_so_when_the_users_zone_is_unknown(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    assert config.rep_timezone() is None
    fake_cloud_computer.page(
        PRICING, title="Book a call", snapshot="", time_zone="America/New_York"
    )

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    clock = called.result["clock"]
    assert "America/New_York time" in clock
    assert "doesn't know the user's zone" in clock


def test_a_page_on_another_name_for_the_users_zone_says_nothing_of_it(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    # Chrome names India's zone Asia/Calcutta; the user's computer, Asia/Kolkata.
    config.save_rep_timezone("Asia/Kolkata")
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="", time_zone="Asia/Calcutta")

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert "clock" not in called.result


def test_a_page_whose_browser_keeps_the_users_clock_says_nothing_of_it(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot="", time_zone="Asia/Kolkata")

    called = run_tool(fake_openai, rpc, "OpenUrl", {"url": PRICING})

    assert "clock" not in called.result
