"""The Mac route through the engine: a Mac's traffic line (`/mac-route`, the user's own token,
through the gateway) is joined to its cloud computer's tunnel endpoint while that machine is
awake, and the relay passes every message both ways unread. A sleeping cloud computer is never
woken for the route alone: the route attaches when work next wakes it. The relay pings both ends
every minute, which keeps a quiet route open, and ends a route whose end stops answering."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from atlas.api.mac_route_ws import MAC_SILENT, REPLACED, TUNNEL_ENDED, MacRouteTiming
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser import PRICING, PRICING_SNAPSHOT
from tests.api.test_ws_waking import open_pricing
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tunnel_endpoint import PING, PONG, FakeTunnelEndpoint

# Not tunnel frames: the relay never reads what it carries.
FROM_THE_CLOUD = b"\x01\x00\x00\x00\x01\x01\xbb\x0bexample.com"
FROM_THE_MAC = b"\xff anything at all \x00"


@pytest.fixture
def tunnel() -> FakeTunnelEndpoint:
    return FakeTunnelEndpoint()


# A minute between pings becomes a moment, with time to answer each.
QUICK_PINGS = MacRouteTiming(ping_every=0.02, answer_within=5.0)
# An end that doesn't answer within a moment is gone.
IMPATIENT = MacRouteTiming(ping_every=0.02, answer_within=0.2)


@pytest.fixture
def timing() -> MacRouteTiming:
    return MacRouteTiming()


@pytest.fixture
def app_options(tunnel: FakeTunnelEndpoint, timing: MacRouteTiming) -> dict[str, Any]:
    return {"run_briefs": False, "mac_tunnel": tunnel.open, "mac_route_timing": timing}


def answer_pings(mac: WebSocketTestSession, rounds: int) -> None:
    """Answers the relay's pings as the Mac's traffic line does, until `rounds` have come. The
    cloud computer's pongs reach the Mac too, passed on unread, and need nothing."""
    pinged = 0
    while pinged < rounds:
        message = mac.receive_bytes()
        if message.startswith(PING):
            mac.send_bytes(PONG + message[len(PING) :])
            pinged += 1


def next_not_pong(mac: WebSocketTestSession) -> bytes:
    while (message := mac.receive_bytes()).startswith(PONG):
        pass
    return message


def test_the_relay_passes_messages_both_ways_unread(
    client: TestClient, tunnel: FakeTunnelEndpoint
) -> None:
    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_attached()

        tunnel.sends(FROM_THE_CLOUD)
        assert mac.receive_bytes() == FROM_THE_CLOUD
        mac.send_bytes(FROM_THE_MAC)
        tunnel.wait_for(FROM_THE_MAC)

    tunnel.wait_until_detached()


def test_a_sleeping_cloud_computer_isnt_woken_and_the_route_attaches_when_work_wakes_it(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    tunnel: FakeTunnelEndpoint,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)
    tunnel.asleep = True

    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_tried()
        assert fake_cloud_computer.broker.wakes == 0
        assert not tunnel.attached

        tunnel.asleep = False
        open_pricing(fake_openai, rpc)
        tunnel.wait_until_attached()

        tunnel.sends(FROM_THE_CLOUD)
        assert mac.receive_bytes() == FROM_THE_CLOUD
    assert fake_cloud_computer.broker.wakes == 1


def test_the_macs_line_closes_when_the_cloud_computers_end_does(
    client: TestClient, tunnel: FakeTunnelEndpoint
) -> None:
    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_attached()

        tunnel.ends()

        with pytest.raises(WebSocketDisconnect) as closed:
            mac.receive_bytes()
    assert closed.value.code == TUNNEL_ENDED


def test_a_newer_mac_replaces_the_one_before_which_hears_why(
    client: TestClient, tunnel: FakeTunnelEndpoint
) -> None:
    with client.websocket_connect("/mac-route") as first:
        tunnel.wait_until_attached()

        with client.websocket_connect("/mac-route") as second:
            with pytest.raises(WebSocketDisconnect) as closed:
                first.receive_bytes()
            tunnel.wait_until_tried(2)
            tunnel.wait_until_attached()
            tunnel.sends(FROM_THE_CLOUD)
            assert second.receive_bytes() == FROM_THE_CLOUD

    assert closed.value.code == REPLACED
    assert tunnel.attaches == 2


def test_a_replaced_mac_takes_the_route_back_only_once_no_mac_carries_it(
    client: TestClient, tunnel: FakeTunnelEndpoint
) -> None:
    with client.websocket_connect("/mac-route"):
        tunnel.wait_until_attached()
        with client.websocket_connect("/mac-route") as newer:
            tunnel.wait_until_tried(2)
            tunnel.wait_until_attached()

            with pytest.raises(WebSocketDisconnect) as refused:  # noqa: SIM117 - the refusal is raised on connect, before the inner block
                with client.websocket_connect("/mac-route?resume=1"):
                    pass
            tunnel.sends(FROM_THE_CLOUD)
            assert next_not_pong(newer) == FROM_THE_CLOUD
            assert refused.value.code == REPLACED
            assert tunnel.tries == 2
    tunnel.wait_until_detached()

    with client.websocket_connect("/mac-route?resume=1") as resumed:
        tunnel.wait_until_attached()
        tunnel.sends(FROM_THE_CLOUD)
        assert resumed.receive_bytes() == FROM_THE_CLOUD
    assert tunnel.attaches == 3


def test_the_traffic_line_needs_the_reps_token(
    client: TestClient, tunnel: FakeTunnelEndpoint
) -> None:
    stranger = TestClient(client.app)

    with pytest.raises(WebSocketDisconnect):  # noqa: SIM117 - the refusal is on connect
        with stranger.websocket_connect("/mac-route"):
            pass
    assert tunnel.tries == 0


def test_after_its_line_drops_the_macs_next_line_attaches_at_once(
    client: TestClient, tunnel: FakeTunnelEndpoint
) -> None:
    with client.websocket_connect("/mac-route"):
        tunnel.wait_until_attached()
    tunnel.wait_until_detached()

    # The engine restarting or the server deploying drops the line; the Mac dials again.
    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_attached()
        tunnel.sends(FROM_THE_CLOUD)
        assert mac.receive_bytes() == FROM_THE_CLOUD

    assert tunnel.attaches == 2


def test_the_route_comes_back_after_the_cloud_computer_sleeps_and_work_wakes_it(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    tunnel: FakeTunnelEndpoint,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(PRICING, title="Acme pricing", snapshot=PRICING_SNAPSHOT)
    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_attached()
        tunnel.asleep = True
        tunnel.ends()
        with pytest.raises(WebSocketDisconnect) as closed:
            mac.receive_bytes()
    assert closed.value.code == TUNNEL_ENDED

    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_tried(2)
        tunnel.asleep = False
        open_pricing(fake_openai, rpc)
        tunnel.wait_until_attached()
        tunnel.sends(FROM_THE_CLOUD)
        assert mac.receive_bytes() == FROM_THE_CLOUD


@pytest.mark.parametrize("timing", [MacRouteTiming(retry_every=0.05)])
def test_the_route_attaches_to_a_cloud_computer_that_woke_without_this_engine(
    client: TestClient, fake_cloud_computer: FakeCloudComputer, tunnel: FakeTunnelEndpoint
) -> None:
    tunnel.asleep = True
    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_tried()

        tunnel.asleep = False
        tunnel.wait_until_attached()
        tunnel.sends(FROM_THE_CLOUD)
        assert mac.receive_bytes() == FROM_THE_CLOUD
    assert fake_cloud_computer.broker.wakes == 0


@pytest.mark.parametrize("timing", [QUICK_PINGS])
def test_a_route_with_no_traffic_for_ten_minutes_of_pings_is_still_open(
    client: TestClient, tunnel: FakeTunnelEndpoint
) -> None:
    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_attached()

        answer_pings(mac, rounds=10)

        tunnel.sends(FROM_THE_CLOUD)
        assert next_not_pong(mac) == FROM_THE_CLOUD
        assert tunnel.pings >= 10
        # The Mac's pongs reach the cloud computer like any message, which needs nothing more.
        assert any(data.startswith(PONG) for data in tunnel.received)


@pytest.mark.parametrize("timing", [IMPATIENT])
def test_a_mac_that_stops_answering_loses_the_route_and_browsing_falls_back(
    client: TestClient, tunnel: FakeTunnelEndpoint
) -> None:
    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_attached()

        with pytest.raises(WebSocketDisconnect) as closed:
            while True:
                mac.receive_bytes()

    assert closed.value.code == MAC_SILENT
    tunnel.wait_until_detached()


@pytest.mark.parametrize("timing", [IMPATIENT])
def test_a_cloud_computer_that_stops_answering_ends_the_route(
    client: TestClient, tunnel: FakeTunnelEndpoint
) -> None:
    with client.websocket_connect("/mac-route") as mac:
        tunnel.wait_until_attached()
        tunnel.silent = True

        with pytest.raises(WebSocketDisconnect) as closed:
            answer_pings(mac, rounds=1_000)

    assert closed.value.code == TUNNEL_ENDED
    tunnel.wait_until_detached()
