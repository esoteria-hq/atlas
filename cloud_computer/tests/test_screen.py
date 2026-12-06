"""The Screen: the user watches the cloud computer's virtual screen through a WebSocket opened
with a ticket that works once and for a short while; the user's input never reaches the screen
unless the user has taken over."""

import struct
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests.conftest import KEY
from tests.fake_screen import FRAME, HANDSHAKE_FROM_VIEWER, SERVER_INIT, FakeScreen

KEY_HEADER = {"Authorization": f"Bearer {KEY}"}
FRAMEBUFFER_REQUEST = b"\x03\x01" + struct.pack(">HHHH", 0, 0, 1920, 1200)
KEY_PRESS = b"\x04\x01\x00\x00" + struct.pack(">I", 0x61)  # "a" down
POINTER = b"\x05\x01" + struct.pack(">HH", 100, 200)  # left button down at 100,200


@pytest.fixture
def screen() -> Iterator[FakeScreen]:
    fake = FakeScreen().start()
    yield fake
    fake.stop()


@pytest.fixture
def screen_service(tmp_path: Path, screen: FakeScreen) -> Iterator[TestClient]:
    app = create_app(
        data_dir=tmp_path,
        key_hash=hash_of(KEY),
        headless=True,
        screen_socket=screen.socket,
        ticket_life=1.0,
    )
    with TestClient(app, headers=KEY_HEADER) as client:
        yield client


def ticket(service: TestClient) -> str:
    response = service.post("/screen/ticket", json={"session_id": "s1", "trigger": "chat"})
    assert response.status_code == 200, response.json()
    return response.json()["ticket"]


def test_a_ticket_opens_the_screen_once(screen_service: TestClient) -> None:
    once = ticket(screen_service)

    with screen_service.websocket_connect(f"/screen?ticket={once}", headers=KEY_HEADER) as viewer:
        assert viewer.receive_bytes().startswith(b"RFB 003.008\n")
    with pytest.raises(WebSocketDisconnect):  # noqa: SIM117 - the refusal is on connect
        with screen_service.websocket_connect(f"/screen?ticket={once}", headers=KEY_HEADER):
            pass


def test_an_old_ticket_or_none_is_refused(screen_service: TestClient) -> None:
    old = ticket(screen_service)
    time.sleep(1.2)

    for url in (f"/screen?ticket={old}", "/screen", "/screen?ticket=made-up"):
        with pytest.raises(WebSocketDisconnect):  # noqa: SIM117 - the refusal is on connect
            with screen_service.websocket_connect(url, headers=KEY_HEADER):
                pass


def test_the_screen_needs_the_cloud_computers_key_too(screen_service: TestClient) -> None:
    once = ticket(screen_service)
    anonymous = TestClient(screen_service.app)

    with pytest.raises(WebSocketDisconnect):  # noqa: SIM117 - the refusal is on connect
        with anonymous.websocket_connect(f"/screen?ticket={once}"):
            pass


def test_the_screen_shows_everything_but_the_reps_input_reaches_it_only_after_take_over(
    screen_service: TestClient, screen: FakeScreen
) -> None:
    with screen_service.websocket_connect(
        f"/screen?ticket={ticket(screen_service)}", headers=KEY_HEADER
    ) as viewer:
        shown = bytearray()
        while len(shown) < len(b"RFB 003.008\n"):
            shown += viewer.receive_bytes()
        viewer.send_bytes(HANDSHAKE_FROM_VIEWER[:12])
        viewer.send_bytes(HANDSHAKE_FROM_VIEWER[12:])
        viewer.send_bytes(KEY_PRESS + POINTER + FRAMEBUFFER_REQUEST)
        while not shown.endswith(SERVER_INIT + FRAME):
            shown += viewer.receive_bytes()
        time.sleep(0.3)

    assert bytes(screen.received) == FRAMEBUFFER_REQUEST


def test_a_cloud_computer_without_a_screen_gives_no_tickets(service: TestClient) -> None:
    response = service.post("/screen/ticket", json={"session_id": "s1", "trigger": "chat"})

    assert response.status_code == 503
    assert response.json() == {"error": "This cloud computer has no screen to show."}


def test_passive_viewing_an_absent_display_does_not_offer_a_user_wake(service: TestClient) -> None:
    response = service.post("/screen/ticket", json={"task_id": "old-task", "wake": False})

    assert response.status_code == 502
    assert response.json()["error"] == (
        "This task has no live display. Atlas restores it when work needs it."
    )


def test_watching_the_screen_allows_the_cloud_computer_to_sleep(screen_service: TestClient) -> None:
    once = ticket(screen_service)

    with screen_service.websocket_connect(f"/screen?ticket={once}", headers=KEY_HEADER) as viewer:
        viewer.receive_bytes()
        time.sleep(1.2)
        watching = screen_service.get("/activity").json()["idle_for"]
    time.sleep(1.2)

    assert watching >= 1.0
    assert screen_service.get("/activity").json()["idle_for"] >= 1.0
