"""A background command's saved outcome carries the line holding the text it was started watching
for, so the engine can tell the run from the receipt alone, even after a restart. A watch is
plain text in any case, never a pattern, so no output makes watching it slow."""

import time
from pathlib import Path

from fastapi.testclient import TestClient

from tests.conftest import service_on

OWNER = {"session_id": "noticed", "trigger": "chat", "task_id": "noticed-task"}


def _status(service: TestClient, command_id: str) -> dict[str, object]:
    answer = service.post("/terminal/status", json={**OWNER, "command_id": command_id})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _until(service: TestClient, command_id: str, done: str) -> dict[str, object]:
    deadline = time.monotonic() + 10
    while True:
        status = _status(service, command_id)
        if status[done] not in (None, "running") or time.monotonic() >= deadline:
            return status
        time.sleep(0.05)


def test_a_watched_line_is_saved_while_the_command_keeps_running(service: TestClient) -> None:
    started = service.post(
        "/terminal/start",
        json={
            **OWNER,
            "command_id": "dev-server",
            "command": "echo booting; sleep 0.3; echo 'Listening on port 8000'; "
            "echo 'Listening on port 9000'; sleep 30",
            "timeout": 60,
            "watch": "listening ON port",
        },
    )
    assert started.status_code == 200, started.text
    assert started.json()["watched"] is None
    try:
        status = _until(service, "dev-server", "watched")
        assert status["status"] == "running"
        assert status["watched"] == "Listening on port 8000"
    finally:
        service.post("/terminal/stop", json=OWNER)


def test_a_command_without_a_watch_never_reports_a_watched_line(service: TestClient) -> None:
    started = service.post(
        "/terminal/start",
        json={**OWNER, "command_id": "plain", "command": "echo ready", "timeout": 10},
    )
    assert started.status_code == 200, started.text
    status = _until(service, "plain", "status")
    assert status["status"] == "completed"
    assert status["watched"] is None


def test_a_watch_is_plain_text_with_alternatives(service: TestClient) -> None:
    started = service.post(
        "/terminal/start",
        json={
            **OWNER,
            "command_id": "literal",
            "command": "echo 'Listening on 8000'; echo 'ERROR ([unclosed'; exit 1",
            "timeout": 10,
            "watch": "([unclosed|Listening on 9",
        },
    )
    assert started.status_code == 200, started.text
    status = _until(service, "literal", "status")
    assert status["status"] == "failed"
    assert status["watched"] == "ERROR ([unclosed"


def test_a_watch_with_no_text_or_a_line_break_is_refused_before_anything_runs(
    service: TestClient,
) -> None:
    for watch in (" | ", "ready\nERROR"):
        refused = service.post(
            "/terminal/start",
            json={
                **OWNER,
                "command_id": "bad-watch",
                "command": "touch ran.txt",
                "timeout": 10,
                "watch": watch,
            },
        )
        assert refused.status_code == 422
    missing = service.post("/terminal/status", json={**OWNER, "command_id": "bad-watch"})
    assert missing.status_code == 404


def test_long_output_lines_keep_the_service_answering_and_only_their_start_is_watched(
    service: TestClient,
) -> None:
    """A watch once ran a regular expression over each growing line: `.*ready` on 80,000
    characters stalled the service for over a minute."""
    started = service.post(
        "/terminal/start",
        json={
            **OWNER,
            "command_id": "long-lines",
            "command": 'python3 -c "import sys\n'
            "for _ in range(16): sys.stdout.write('a' * 5000); sys.stdout.flush()\n"
            "print('ready late')\nprint('ready on 8000')\"",
            "timeout": 30,
            "watch": ".*ready|ready on",
        },
    )
    assert started.status_code == 200, started.text
    began = time.monotonic()
    status = _until(service, "long-lines", "status")

    assert time.monotonic() - began < 8
    assert status["status"] == "completed"
    assert status["watched"] == "ready on 8000"


def test_the_outcome_and_watched_line_survive_a_service_restart(data_dir: Path) -> None:
    with service_on(data_dir) as before:
        started = before.post(
            "/terminal/start",
            json={
                **OWNER,
                "command_id": "build",
                "command": "echo compiling; echo 'ERROR: missing module'; exit 3",
                "timeout": 10,
                "watch": "ERROR",
            },
        )
        assert started.status_code == 200, started.text
        assert _until(before, "build", "status")["status"] == "failed"
    with service_on(data_dir) as after:
        status = _status(after, "build")
        assert status["status"] == "failed"
        assert status["exit_code"] == 3
        assert status["watched"] == "ERROR: missing module"
