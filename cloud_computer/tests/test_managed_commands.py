"""Managed command identity, recovery and workspaces through public service routes."""

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.conftest import service_on


def test_reattaching_does_not_execute_a_command_twice(service: TestClient) -> None:
    owner = {"session_id": "managed", "trigger": "chat", "task_id": "managed-task"}
    command = {
        **owner,
        "command_id": "append-once",
        "command": "printf x >> once.txt; sleep 0.2; cat once.txt",
        "timeout": 10,
    }
    started = service.post("/terminal/start", json=command)
    assert started.status_code == 200
    assert service.post("/terminal/start", json=command).status_code == 200
    current = service.post("/terminal/status", json={**owner, "command_id": "append-once"})
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        current = service.post("/terminal/status", json={**owner, "command_id": "append-once"})
        if current.json()["status"] != "running":
            break
        time.sleep(0.05)
    assert current.json()["status"] == "completed"
    assert current.json()["output"] == "x"
    other = service.post(
        "/terminal/status", json={**owner, "task_id": "other", "command_id": "append-once"}
    )
    assert other.status_code == 404


def test_stopping_one_background_command_leaves_the_others_running(service: TestClient) -> None:
    owner = {"session_id": "two", "trigger": "chat", "task_id": "two-task"}
    for name in ("server", "watcher"):
        started = service.post(
            "/terminal/start",
            json={**owner, "command_id": name, "command": "sleep 30", "timeout": 60},
        )
        assert started.status_code == 200, started.text
    assert (
        service.post("/terminal/stop", json={**owner, "command_id": "watcher"}).status_code == 200
    )

    def status(name: str) -> str:
        return service.post("/terminal/status", json={**owner, "command_id": name}).json()["status"]

    deadline = time.monotonic() + 5
    while status("watcher") == "running" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert status("watcher") != "running"
    assert status("server") == "running"
    service.post("/terminal/stop", json=owner)


def test_running_command_exposes_bounded_output_and_keeps_it_after_stop(
    service: TestClient,
) -> None:
    owner = {"session_id": "stream", "trigger": "chat", "task_id": "stream-task"}
    command_id = "stream-output"
    started = service.post(
        "/terminal/start",
        json={
            **owner,
            "command_id": command_id,
            "command": "printf ready; head -c 1100000 /dev/zero | tr '\\0' x; sleep 30",
            "timeout": 60,
        },
    )
    assert started.status_code == 200, started.text
    deadline = time.monotonic() + 5
    while True:
        current = service.post("/terminal/status", json={**owner, "command_id": command_id})
        assert current.status_code == 200, current.text
        status = current.json()
        if status["cut"] or time.monotonic() >= deadline:
            break
        time.sleep(0.05)
    assert status["status"] == "running"
    assert status["output"].startswith("ready")
    assert len(status["output"]) == 1_000_000
    assert status["cut"] is True
    other = service.post(
        "/terminal/status", json={**owner, "task_id": "another-task", "command_id": command_id}
    )
    assert other.status_code == 404
    stopped = service.post("/terminal/stop", json={**owner, "command_id": command_id})
    assert stopped.status_code == 200, stopped.text
    status = service.post("/terminal/status", json={**owner, "command_id": command_id}).json()
    assert status["status"] == "stopped"
    assert status["output"].startswith("ready")
    assert len(status["output"]) <= 1_000_000
    assert status["cut"] is True


@pytest.mark.parametrize("output_bytes", [0, 1_100_000])
def test_restart_keeps_partial_output_without_recreating_unknown_command(
    service: TestClient, data_dir: Path, output_bytes: int
) -> None:
    owner = {"session_id": "restart-output", "trigger": "chat", "task_id": "restart-task"}
    stream = f"head -c {output_bytes} /dev/zero | tr '\\0' x; " if output_bytes else ""
    command = {
        **owner,
        "command_id": "restart-output",
        "command": f"printf x >> once.txt; printf ready; {stream}sleep 30",
        "timeout": 60,
    }
    started = service.post("/terminal/start", json=command)
    assert started.status_code == 200, started.text
    deadline = time.monotonic() + 5
    while True:
        current = service.post("/terminal/status", json={**owner, "command_id": "restart-output"})
        assert current.status_code == 200, current.text
        status = current.json()
        output_ready = status["cut"] if output_bytes else status["output"].startswith("ready")
        if output_ready:
            break
        assert time.monotonic() < deadline
        time.sleep(0.05)
    try:
        with service_on(data_dir) as restarted:
            current = restarted.post(
                "/terminal/status", json={**owner, "command_id": "restart-output"}
            )
            assert current.status_code == 200, current.text
            status = current.json()
            assert status["status"] == "unknown"
            assert "ready" in status["output"]
            assert "unknown" in status["output"]
            assert len(status["output"]) <= 1_000_000
            repeated = restarted.post("/terminal/start", json=command)
            assert repeated.status_code == 200, repeated.text
            assert repeated.json() == status
            info = restarted.post(
                "/files/info", json={"task_id": owner["task_id"], "path": "work/once.txt"}
            )
            assert info.status_code == 200, info.text
            assert info.json()["size"] == 1
    finally:
        service.post("/terminal/stop", json={**owner, "command_id": "restart-output"})


def test_status_omits_running_output_when_requested_and_returns_full_output_when_done(
    service: TestClient,
) -> None:
    owner = {"session_id": "omit", "trigger": "chat", "task_id": "omit-task"}
    command_id = "omit-running-output"
    started = service.post(
        "/terminal/start",
        json={
            **owner,
            "command_id": command_id,
            "command": "printf ready; head -c 50000 /dev/zero | tr '\\0' x; sleep 30",
            "timeout": 60,
        },
    )
    assert started.status_code == 200, started.text
    full: dict[str, object] = {}
    for _ in range(100):
        full = service.post("/terminal/status", json={**owner, "command_id": command_id}).json()
        if len(str(full["output"])) >= 50_005:
            break
        time.sleep(0.05)
    assert full["status"] == "running"
    assert len(str(full["output"])) >= 50_005

    quiet = service.post(
        "/terminal/status",
        json={**owner, "command_id": command_id, "include_output": False},
    )
    assert quiet.status_code == 200, quiet.text
    quiet_body = quiet.json()
    assert quiet_body["status"] == "running"
    assert quiet_body["output"] == ""

    stopped = service.post("/terminal/stop", json={**owner, "command_id": command_id})
    assert stopped.status_code == 200, stopped.text
    final = service.post(
        "/terminal/status",
        json={**owner, "command_id": command_id, "include_output": False},
    ).json()
    assert final["status"] == "stopped"
    assert final["output"].startswith("ready")
    assert len(final["output"]) >= 50_005
