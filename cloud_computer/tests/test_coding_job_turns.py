"""A coding agent runs at most `MOST_RUNNING` jobs at once on the cloud computer; a start past that
is taken and waits its turn (`waiting`), first come first served, and starts on its own when a
running job ends, with nobody asking again."""

import os
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.coding_agents import CodingSetup
from cloud_computer.coding_receipts import MOST_RUNNING
from cloud_computer.keys import hash_of
from tests.conftest import KEY

STAND_IN = Path(__file__).parent / "fake_opencode.py"
OWNER = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "folder": "chats/Site"}
RELAY = {"base_url": "https://atlas.example.com/model-relay/dana/v1", "token": "job-token-" * 3}
REPOSITORIES = ("one", "two", "three", "four", "five", "six", "seven", "eight")
WAIT_ONE = REPOSITORIES[MOST_RUNNING]
WAIT_TWO = REPOSITORIES[MOST_RUNNING + 1]


def _service(data_dir: Path) -> TestClient:
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        coding=CodingSetup(agent=STAND_IN, poll=0.05, quiet=1.0),
    )
    return TestClient(app, headers={"Authorization": f"Bearer {KEY}"})


@pytest.fixture
def repositories(data_dir: Path) -> None:
    named = {
        "GIT_AUTHOR_NAME": "Dana",
        "GIT_AUTHOR_EMAIL": "dana@example.com",
        "GIT_COMMITTER_NAME": "Dana",
        "GIT_COMMITTER_EMAIL": "dana@example.com",
    }
    for name in REPOSITORIES:
        folder = data_dir / "home" / "chats" / "Site" / name
        folder.mkdir(parents=True)
        (folder / "README.md").write_text("# Site\n")
        for arguments in (
            ["init", "-q", "-b", "main"],
            ["add", "README.md"],
            ["commit", "-qm", "First"],
        ):
            subprocess.run(["git", *arguments], cwd=folder, check=True, env={**os.environ, **named})


@pytest.fixture
def service(data_dir: Path, repositories: None) -> Iterator[TestClient]:
    os.chmod(STAND_IN, 0o755)
    with _service(data_dir) as client:
        yield client


def _start(service: TestClient, job_id: str, directory: str, prompt: str) -> dict[str, Any]:
    started = service.post(
        "/coding/start",
        json={
            **OWNER,
            "job_id": job_id,
            "directory": directory,
            "prompt": prompt,
            "brief": "Commit your work to atlas/" + job_id + ".",
            "work_branch": "atlas/" + job_id,
            "model_relay": RELAY,
        },
    )
    assert started.status_code == 200, started.text
    return started.json()


def _status(service: TestClient, job_id: str) -> dict[str, Any]:
    answered = service.post("/coding/status", json={**OWNER, "job_id": job_id})
    assert answered.status_code == 200, answered.text
    return answered.json()


def _until(service: TestClient, job_id: str, *states: str) -> dict[str, Any]:
    deadline = time.monotonic() + 20
    while (job := _status(service, job_id))["state"] not in states:
        assert time.monotonic() < deadline, f"{job_id} stayed {job['state']}"
        time.sleep(0.05)
    return job


def _cancel(service: TestClient, job_id: str) -> dict[str, Any]:
    cancelled = service.post("/coding/cancel", json={**OWNER, "job_id": job_id})
    assert cancelled.status_code == 200, cancelled.text
    return cancelled.json()


def _running(service: TestClient) -> list[str]:
    running = [f"job-{name}" for name in REPOSITORIES[:MOST_RUNNING]]
    for job_id in running:
        _start(service, job_id, job_id.removeprefix("job-"), "SLOW rewrite everything")
    for job_id in running:
        _until(service, job_id, "working")
    return running


def test_a_start_past_the_limit_waits_its_turn_and_starts_when_a_running_job_ends(
    service: TestClient,
) -> None:
    first, *others = _running(service)

    waiting = _start(service, f"job-{WAIT_ONE}", WAIT_ONE, "Fix the header")

    assert waiting["state"] == "waiting", waiting
    assert waiting["error"] is None
    time.sleep(0.5)
    assert _status(service, f"job-{WAIT_ONE}")["state"] == "waiting"
    assert _cancel(service, first)["state"] == "stopped"
    job = _until(service, f"job-{WAIT_ONE}", "done", "failed", "stopped", "unknown")
    assert job["state"] == "done", job["error"]
    assert [commit["subject"] for commit in job["commits"]] == ["Fix the header"]
    assert _status(service, others[0])["state"] == "working"
    for job_id in others:
        _cancel(service, job_id)


def test_waiting_jobs_start_in_the_order_they_came(service: TestClient) -> None:
    first, *others = _running(service)
    assert _start(service, f"job-{WAIT_ONE}", WAIT_ONE, "SLOW header")["state"] == "waiting"
    assert _start(service, f"job-{WAIT_TWO}", WAIT_TWO, "SLOW footer")["state"] == "waiting"

    _cancel(service, first)

    _until(service, f"job-{WAIT_ONE}", "working")
    time.sleep(0.5)
    assert _status(service, f"job-{WAIT_TWO}")["state"] == "waiting"
    for job_id in (*others, f"job-{WAIT_ONE}", f"job-{WAIT_TWO}"):
        _cancel(service, job_id)


def test_a_job_stopped_while_it_waits_never_starts(service: TestClient) -> None:
    first, *others = _running(service)
    assert _start(service, f"job-{WAIT_ONE}", WAIT_ONE, "Fix the header")["state"] == "waiting"

    stopped = _cancel(service, f"job-{WAIT_ONE}")

    assert stopped["state"] == "stopped"
    _cancel(service, first)
    time.sleep(1.0)
    job = _status(service, f"job-{WAIT_ONE}")
    assert (job["state"], job["commits"]) == ("stopped", [])
    transcript = service.post(
        "/coding/transcript", json={**OWNER, "job_id": f"job-{WAIT_ONE}"}
    ).json()
    assert [entry for entry in transcript["entries"] if entry["role"] == "assistant"] == []
    assert _start(service, f"job-{WAIT_TWO}", WAIT_TWO, "Fix the footer")["state"] == "starting"
    assert _until(service, f"job-{WAIT_TWO}", "done")["state"] == "done"
    for job_id in others:
        _cancel(service, job_id)


def test_a_restart_ends_a_waiting_job_saying_it_never_started(
    repositories: None, data_dir: Path
) -> None:
    os.chmod(STAND_IN, 0o755)
    with _service(data_dir) as service:
        running = _running(service)
        assert _start(service, f"job-{WAIT_ONE}", WAIT_ONE, "Fix the header")["state"] == "waiting"

    with _service(data_dir) as restarted:
        job = _status(restarted, f"job-{WAIT_ONE}")
        assert job["state"] == "unknown"
        assert "never started" in (job["error"] or "")
        for job_id in running:
            _cancel(restarted, job_id)
