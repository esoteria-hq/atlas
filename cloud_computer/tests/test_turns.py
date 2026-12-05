"""Runs take turns on the browser: one session holds it at a time, a waiting chat run goes ahead
of waiting jobs, and the holder lets go when its run ends (or after it goes quiet)."""

import threading
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests.conftest import KEY

WAIT_AT_MOST = 4.0


@pytest.fixture(scope="module")
def turns_service(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    app = create_app(
        data_dir=tmp_path_factory.mktemp("turns"),
        key_hash=hash_of(KEY),
        headless=True,
        wait_for_turn=WAIT_AT_MOST,
        holder_quiet_after=5.0,
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        yield client


def snapshot(service: TestClient, session_id: str, trigger: str = "chat") -> int:
    asker = {"session_id": session_id, "trigger": trigger}
    return service.post("/browser/snapshot", json=asker).status_code


def release(service: TestClient, session_id: str) -> None:
    service.post("/browser/release", json={"session_id": session_id, "trigger": "chat"})


class Waiting(threading.Thread):
    def __init__(self, service: TestClient, session_id: str, trigger: str) -> None:
        super().__init__(daemon=True)
        self._service, self._session_id, self._trigger = service, session_id, trigger
        self.status: int | None = None
        self.answered_at = 0.0

    def run(self) -> None:
        self.status = snapshot(self._service, self._session_id, self._trigger)
        self.answered_at = time.monotonic()


def test_a_browser_request_naming_no_session_is_refused_before_it_takes_a_turn(
    turns_service: TestClient,
) -> None:
    refused = turns_service.post("/browser/snapshot", json={"trigger": "chat"})

    assert (refused.status_code, refused.json()) == (422, {"error": "Invalid request."})


def test_a_second_session_waits_until_the_first_lets_go(turns_service: TestClient) -> None:
    assert snapshot(turns_service, "first") == 200
    second = Waiting(turns_service, "second", "chat")
    second.start()
    time.sleep(0.5)
    assert second.status is None

    release(turns_service, "first")
    second.join(timeout=5)

    assert second.status == 200
    release(turns_service, "second")


def test_a_waiting_chat_run_goes_before_a_waiting_job(turns_service: TestClient) -> None:
    assert snapshot(turns_service, "holder") == 200
    job = Waiting(turns_service, "job-run", "job")
    job.start()
    time.sleep(0.3)
    chat = Waiting(turns_service, "chat-run", "chat")
    chat.start()
    time.sleep(0.3)

    release(turns_service, "holder")
    chat.join(timeout=5)
    time.sleep(0.3)
    assert chat.status == 200
    assert job.status is None
    release(turns_service, "chat-run")
    job.join(timeout=5)

    assert job.status == 200
    release(turns_service, "job-run")


def test_a_wait_longer_than_the_service_holds_a_request_asks_again(
    turns_service: TestClient,
) -> None:
    assert snapshot(turns_service, "keeps-it") == 200

    response = turns_service.post(
        "/browser/snapshot", json={"session_id": "patient", "trigger": "chat"}
    )

    assert response.status_code == 423
    assert response.json() == {
        "error": "Another of Atlas's sessions is using the cloud computer's browser.",
        "waiting": True,
    }
    release(turns_service, "keeps-it")
    assert snapshot(turns_service, "patient") == 200
    release(turns_service, "patient")


def test_a_holder_that_goes_quiet_loses_the_browser(turns_service: TestClient) -> None:
    assert snapshot(turns_service, "went-quiet") == 200
    time.sleep(5.2)

    assert snapshot(turns_service, "next-in-line") == 200
    release(turns_service, "next-in-line")


def test_a_request_without_the_key_never_takes_a_turn(turns_service: TestClient) -> None:
    anonymous = TestClient(turns_service.app)
    assert (
        anonymous.post(
            "/browser/snapshot", json={"session_id": "intruder", "trigger": "chat"}
        ).status_code
        == 401
    )

    assert snapshot(turns_service, "rep-session") == 200
    release(turns_service, "rep-session")
