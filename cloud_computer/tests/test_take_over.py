"""Take over and Hand back: the rep takes the cloud computer's mouse and keyboard on the Screen;
Atlas's browser actions then answer that the rep has control, and control comes back to Atlas
only when the rep explicitly hands it back."""

import struct
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests.conftest import ASKER, KEY
from tests.fake_screen import FRAME, HANDSHAKE_FROM_VIEWER, SERVER_INIT, FakeScreen

KEY_HEADER = {"Authorization": f"Bearer {KEY}"}
KEY_PRESS = b"\x04\x01\x00\x00" + struct.pack(">I", 0x61)


@pytest.fixture
def screen() -> Iterator[FakeScreen]:
    fake = FakeScreen().start()
    yield fake
    fake.stop()


@pytest.fixture
def service(tmp_path: Path, screen: FakeScreen) -> Iterator[TestClient]:
    app = create_app(
        data_dir=tmp_path,
        key_hash=hash_of(KEY),
        headless=True,
        screen_socket=screen.socket,
        give_up_after=3.0,
    )
    with TestClient(app, headers=KEY_HEADER) as client:
        yield client


def control(service: TestClient) -> dict[str, object]:
    return service.get("/screen/control").json()


def test_take_over_gives_the_rep_control_and_hand_back_returns_it(service: TestClient) -> None:
    assert control(service) == {"holder": "atlas", "epoch": 0}

    assert service.post("/screen/take-over").json() == {"holder": "rep", "epoch": 1}
    assert service.post("/screen/hand-back").json() == {"holder": "atlas", "epoch": 2}


def test_while_the_rep_has_control_browser_actions_refuse_before_navigation(
    service: TestClient, pages: str, page_signal: str
) -> None:
    service.post("/screen/take-over")

    for path, body in [
        ("/browser/navigate", {"url": f"{pages}/pricing.html?visit_signal={page_signal}"}),
        ("/browser/snapshot", {}),
        ("/browser/click", {"ref": 3}),
    ]:
        response = service.post(path, json={**body, **ASKER})
        assert response.status_code == 409
        assert response.json() == {
            "error": "The rep has control of the cloud computer: wait until they hand it back."
        }
    assert httpx.get(f"{pages}/page-signals/{page_signal}").text == "wait"


def test_the_reps_input_reaches_the_screen_only_while_they_hold_control(
    service: TestClient, screen: FakeScreen
) -> None:
    ticket = service.post("/screen/ticket").json()["ticket"]
    with service.websocket_connect(f"/screen?ticket={ticket}", headers=KEY_HEADER) as viewer:
        shown = bytearray()
        viewer.send_bytes(HANDSHAKE_FROM_VIEWER)
        while not shown.endswith(SERVER_INIT + FRAME):
            shown += viewer.receive_bytes()
        viewer.send_bytes(KEY_PRESS)  # Atlas holds control: dropped
        service.post("/screen/take-over")
        viewer.send_bytes(KEY_PRESS)  # the rep holds it: reaches the screen
        time.sleep(0.3)

    assert bytes(screen.received) == KEY_PRESS


def test_a_login_hold_requires_explicit_hand_back(service: TestClient) -> None:
    service.post("/screen/take-over")

    assert control(service)["holder"] == "rep"
    assert service.post("/browser/snapshot", json=ASKER).status_code == 409
    service.post("/screen/hand-back")
    assert service.post("/browser/snapshot", json=ASKER).status_code == 200


def test_a_step_during_which_the_rep_took_over_is_thrown_away(
    service: TestClient, pages: str
) -> None:
    answers: list[Response] = []
    slow = threading.Thread(
        target=lambda: answers.append(
            service.post("/browser/navigate", json={"url": f"{pages}/never-loads", **ASKER})
        )
    )
    slow.start()
    time.sleep(0.5)
    service.post("/screen/take-over")
    slow.join(timeout=10)

    response = answers[0]
    assert response.status_code == 409
    assert "hand" in response.json()["error"]
    assert "snapshot" not in response.json()
