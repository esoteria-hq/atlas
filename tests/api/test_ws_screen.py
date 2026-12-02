"""The Screen through the engine: `screen.open` asks the rep's cloud computer for a ticket, and the
desktop's `/screen` socket (the rep's own token, through the gateway) is relayed both ways to the
cloud computer's Screen with that ticket."""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer


def test_screen_open_answers_a_ticket_from_the_cloud_computer(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()

    opened = rpc.call("screen.open")

    assert opened == {"ticket": fake_cloud_computer.screen.ticket}
    assert fake_cloud_computer.paths() == ["/screen/ticket"]


def test_the_screen_socket_is_relayed_both_ways_with_the_ticket(
    client: TestClient, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    ticket = rpc.call("screen.open")["ticket"]
    fake_cloud_computer.screen.shows(b"RFB 003.008\n")

    with client.websocket_connect(f"/screen?ticket={ticket}") as viewer:
        assert viewer.receive_bytes() == b"RFB 003.008\n"
        viewer.send_bytes(b"RFB 003.008\n")
        fake_cloud_computer.screen.wait_for(b"RFB 003.008\n")

    assert fake_cloud_computer.screen.opened_with == [ticket]


def test_the_screen_socket_needs_the_reps_token(
    client: TestClient, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    ticket = rpc.call("screen.open")["ticket"]
    stranger = TestClient(client.app)

    with pytest.raises(WebSocketDisconnect):  # noqa: SIM117 - the refusal is on connect
        with stranger.websocket_connect(f"/screen?ticket={ticket}"):
            pass
    assert fake_cloud_computer.screen.opened_with == []


def test_a_profile_without_a_cloud_computer_has_no_screen(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.has_screen = False
    name_cloud_computer()

    with pytest.raises(RpcError) as refused:
        rpc.call("screen.open")

    assert refused.value.message == "This cloud computer has no screen to show."
