"""A dead task Chrome is replaced without disturbing another task's browser."""

import asyncio
import hashlib
import json
import os
import signal
import time
from pathlib import Path

import websockets
from fastapi.testclient import TestClient

from tests.test_working_a_page import ref_of


def kill_task_chrome(data_dir: Path, task_id: str) -> None:
    profile = data_dir / "tasks" / hashlib.sha256(task_id.encode()).hexdigest() / "browser-profile"
    port, route = (profile / "DevToolsActivePort").read_text().splitlines()

    async def kill() -> int:
        async with websockets.connect(f"ws://127.0.0.1:{port}{route}") as socket:
            await socket.send(json.dumps({"id": 1, "method": "SystemInfo.getProcessInfo"}))
            while True:
                answer = json.loads(await socket.recv())
                if answer.get("id") == 1:
                    break
            pid = next(
                int(item["id"])
                for item in answer["result"]["processInfo"]
                if item["type"] == "browser"
            )
            os.kill(pid, signal.SIGKILL)
            await asyncio.wait_for(socket.wait_closed(), timeout=5)
            return pid

    pid = asyncio.run(kill())
    deadline = time.monotonic() + 5
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        assert time.monotonic() < deadline, "The owned Chrome process did not exit"
        time.sleep(0.02)


def test_a_crashed_task_browser_recovers_its_page_without_changing_its_peer(
    service: TestClient, data_dir: Path, pages: str
) -> None:
    first = {"session_id": "crash-a", "task_id": "crash-a", "trigger": "chat"}
    second = {"session_id": "crash-b", "task_id": "crash-b", "trigger": "chat"}
    for owner, page in [(first, "form.html"), (second, "pricing.html")]:
        opened = service.post("/browser/navigate", json={**owner, "url": f"{pages}/{page}"})
        assert opened.status_code == 200, opened.text

    kill_task_chrome(data_dir, "crash-a")

    recovered = service.post("/browser/snapshot", json=first)
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["url"] == f"{pages}/form.html"
    assert "New lead" in recovered.json()["snapshot"]
    peer = service.post("/browser/snapshot", json=second)
    assert peer.status_code == 200, peer.text
    assert peer.json()["url"] == f"{pages}/pricing.html"


def test_pre_crash_input_requires_a_new_observation_before_it_can_act(
    service: TestClient, data_dir: Path, pages: str
) -> None:
    owner = {"session_id": "stale-after-crash", "task_id": "stale-after-crash", "trigger": "chat"}
    page = service.post("/browser/navigate", json={**owner, "url": f"{pages}/form.html"})
    assert page.status_code == 200, page.text
    old_button = ref_of(page.json(), "button", "Save lead")
    kill_task_chrome(data_dir, "stale-after-crash")

    stale = service.post("/browser/click", json={**owner, "ref": old_button})
    assert stale.status_code == 409, stale.text
    fresh = service.post("/browser/snapshot", json=owner)
    assert fresh.status_code == 200, fresh.text
    assert "Nothing saved yet" in fresh.json()["snapshot"]
    assert "Saved  on Starter" not in fresh.json()["snapshot"]


def test_passive_viewing_and_private_control_do_not_restart_a_dead_browser(
    service: TestClient, data_dir: Path, pages: str
) -> None:
    owner = {"session_id": "private-crash", "task_id": "private-crash", "trigger": "chat"}
    opened = service.post("/browser/navigate", json={**owner, "url": f"{pages}/form.html"})
    assert opened.status_code == 200, opened.text
    assert service.post("/screen/take-over", json={"task_id": "private-crash"}).status_code == 200
    profile = data_dir / "tasks" / hashlib.sha256(b"private-crash").hexdigest() / "browser-profile"
    port_file = profile / "DevToolsActivePort"
    old_identity = port_file.read_bytes()
    kill_task_chrome(data_dir, "private-crash")

    passive = service.post("/screen/ticket", json={"task_id": "private-crash", "wake": False})
    assert passive.status_code == 503
    blocked = service.post("/browser/snapshot", json=owner)
    assert blocked.status_code == 409, blocked.text
    assert (
        service.get("/screen/control", params={"task_id": "private-crash"}).json()["holder"]
        == "rep"
    )
    assert port_file.read_bytes() == old_identity


def test_stopped_execution_cannot_recreate_its_crashed_browser(
    service: TestClient, data_dir: Path, pages: str
) -> None:
    owner = {"session_id": "stop-crash", "task_id": "stop-crash", "trigger": "chat", "epoch": 1}
    assert service.post("/tasks/claim", json=owner).status_code == 200
    opened = service.post("/browser/navigate", json={**owner, "url": f"{pages}/form.html"})
    assert opened.status_code == 200, opened.text
    kill_task_chrome(data_dir, "stop-crash")
    assert service.post("/tasks/stop", json=owner).status_code == 200
    refused = service.post("/browser/navigate", json={**owner, "url": f"{pages}/pricing.html"})
    assert refused.status_code == 409, refused.text


def test_releasing_a_crashed_browser_does_not_restart_it(
    service: TestClient, data_dir: Path, pages: str
) -> None:
    owner = {"session_id": "release-crash", "task_id": "release-crash", "trigger": "chat"}
    opened = service.post("/browser/navigate", json={**owner, "url": f"{pages}/form.html"})
    assert opened.status_code == 200, opened.text
    profile = data_dir / "tasks" / hashlib.sha256(b"release-crash").hexdigest() / "browser-profile"
    port_file = profile / "DevToolsActivePort"
    old_identity = port_file.read_bytes()
    kill_task_chrome(data_dir, "release-crash")

    released = service.post("/browser/release", json=owner)
    assert released.status_code == 200, released.text
    assert port_file.read_bytes() == old_identity
    recovered = service.post("/browser/snapshot", json=owner)
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["url"] == f"{pages}/form.html"
