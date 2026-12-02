"""What the machine broker asks every minute: the release the service runs, and how long nothing
has used the cloud computer. A session holding the browser, a running command, an open Screen
or a parked page keeps it in use; idle time counts from when the last of them ended."""

import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests.conftest import ASKER, GIVE_UP_AFTER, KEY
from tests.test_park import filled, park

RELEASE = "0ab5581c0ffe"


@pytest.fixture(scope="module")
def quiet(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    """A service of its own, so nothing another test left (a parked page) keeps it in use."""
    app = create_app(
        data_dir=tmp_path_factory.mktemp("quiet-data"),
        key_hash=hash_of(KEY),
        headless=True,
        give_up_after=GIVE_UP_AFTER,
        release=RELEASE,
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        yield client


def idle_for(service: TestClient) -> float:
    answer = service.get("/activity").json()
    assert answer["release"] == RELEASE
    return float(answer["idle_for"])


def test_the_broker_needs_the_key(quiet: TestClient) -> None:
    assert quiet.get("/activity", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_idle_time_counts_once_the_session_lets_go_of_the_browser(
    quiet: TestClient, pages: str
) -> None:
    quiet.post("/browser/navigate", json={"url": f"{pages}/pricing.html", **ASKER})
    time.sleep(1.2)
    held = idle_for(quiet)
    quiet.post("/browser/release", json=ASKER)
    time.sleep(1.2)

    assert held == 0.0
    assert idle_for(quiet) >= 1.0


def test_a_running_command_keeps_it_in_use(quiet: TestClient) -> None:
    command = threading.Thread(
        target=lambda: quiet.post("/terminal/run", json={"command": "sleep 2", **ASKER})
    )
    command.start()
    time.sleep(1.2)
    running = idle_for(quiet)
    command.join()

    assert running == 0.0


def test_a_legacy_parked_page_allows_idle_sleep(quiet: TestClient, pages: str) -> None:
    _, send = filled(quiet, pages)
    parked = park(quiet, send)
    quiet.post("/browser/release", json=ASKER)
    time.sleep(1.2)
    while_parked = idle_for(quiet)
    quiet.post("/parked/release", json={"parked_id": parked["parked_id"]})
    time.sleep(1.2)

    assert while_parked >= 1.0
    assert idle_for(quiet) >= 1.0


def test_a_new_service_has_been_idle_since_it_started(tmp_path: Path) -> None:
    app = create_app(data_dir=tmp_path, key_hash=hash_of(KEY), headless=True, release=RELEASE)
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as fresh:
        time.sleep(1.1)
        assert idle_for(fresh) >= 1.0


def test_reading_the_route_or_the_challenge_counts_is_not_use(quiet: TestClient) -> None:
    time.sleep(1.2)
    before = idle_for(quiet)
    assert quiet.get("/browsing-route").status_code == 200
    assert quiet.get("/challenges").status_code == 200

    assert idle_for(quiet) >= before
