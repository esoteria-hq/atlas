"""A coding job of Atlas's coding agent ends once and never hangs (a stand-in for OpenCode's server,
`tests/fake_opencode.py`)."""

import asyncio
import json
import os
import subprocess
import threading
import time
from collections.abc import Callable, Coroutine, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.coding_agents import CodingSetup
from cloud_computer.coding_receipts import Receipts
from cloud_computer.files import FileRefusal
from cloud_computer.keys import hash_of
from cloud_computer.opencode import OpenCode
from tests.conftest import KEY

STAND_IN = Path(__file__).parent / "fake_opencode.py"
OWNER = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "folder": "chats/Site"}
RELAY = {"base_url": "https://atlas.example.com/model-relay/dana/v1", "token": "job-token-" * 3}
SECRET = "sk_test_" + "fake9HqLyjWDarjtT1zdp7dc"

type Step = Callable[..., Coroutine[Any, Any, Any]]


@pytest.fixture
def repository(data_dir: Path) -> Path:
    folder = data_dir / "home" / "chats" / "Site" / "site"
    folder.mkdir(parents=True)
    named = {
        "GIT_AUTHOR_NAME": "Dana",
        "GIT_AUTHOR_EMAIL": "dana@example.com",
        "GIT_COMMITTER_NAME": "Dana",
        "GIT_COMMITTER_EMAIL": "dana@example.com",
    }
    (folder / "README.md").write_text("# Site\n")
    for arguments in (
        ["init", "-q", "-b", "main"],
        ["add", "README.md"],
        ["commit", "-qm", "First"],
    ):
        subprocess.run(["git", *arguments], cwd=folder, check=True, env={**os.environ, **named})
    return folder


@pytest.fixture
def service(data_dir: Path, repository: Path) -> Iterator[TestClient]:
    os.chmod(STAND_IN, 0o755)
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        coding=CodingSetup(agent=STAND_IN, poll=0.05, quiet=1.0),
    )
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as client:
        yield client


def _start(service: TestClient, job_id: str, prompt: str, **more: Any) -> None:
    started = service.post(
        "/coding/start",
        json={
            **OWNER,
            "job_id": job_id,
            "directory": "site",
            "prompt": prompt,
            "brief": "Commit your work to atlas/" + job_id + ".",
            "work_branch": "atlas/" + job_id,
            "model_relay": RELAY,
            **more,
        },
    )
    assert started.status_code == 200, started.text


def _status(service: TestClient, job_id: str) -> dict[str, Any]:
    return service.post("/coding/status", json={**OWNER, "job_id": job_id}).json()


def _ended(service: TestClient, job_id: str, within: float = 20) -> dict[str, Any]:
    deadline = time.monotonic() + within
    while (job := _status(service, job_id))["state"] in ("starting", "working"):
        if time.monotonic() > deadline:
            return job
        time.sleep(0.05)
    return job


def _held_once(
    monkeypatch: pytest.MonkeyPatch, step: str, *, seconds: float = 1.5
) -> threading.Event:
    started = threading.Event()
    original: Step = getattr(Receipts, step)

    async def held(self: Receipts, *arguments: Any) -> Any:
        if not started.is_set():
            started.set()
            await asyncio.sleep(seconds)
        return await original(self, *arguments)

    monkeypatch.setattr(Receipts, step, held)
    return started


def test_a_follow_up_told_while_the_jobs_end_is_written_is_told_after_it(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ending = _held_once(monkeypatch, "_commits")
    _start(service, "job-1", "Fix the header")
    assert ending.wait(20)

    replied = service.post(
        "/coding/reply",
        json={**OWNER, "job_id": "job-1", "text": "Also fix the footer", "model_relay": RELAY},
    )

    assert replied.status_code == 200, replied.text
    job = _ended(service, "job-1")
    assert job["state"] == "done", job["error"]
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-1"}).json()
    told = [entry["text"] for entry in transcript["entries"] if entry["role"] == "user"]
    assert told == ["Fix the header", "Also fix the footer"]
    assert transcript["entries"][-1]["role"] == "assistant"


def test_a_follow_up_that_starts_a_turn_as_the_last_one_settles_is_waited_for(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settled = threading.Event()
    news = OpenCode.news

    async def held(self: OpenCode, session: str, quiet: float) -> Any:
        said = await news(self, session, quiet)
        if said not in (None, "stepped") and not settled.is_set():
            settled.set()
            await asyncio.sleep(1.5)
        return said

    monkeypatch.setattr(OpenCode, "news", held)
    _start(service, "job-7", "Fix the header")
    assert settled.wait(20)

    queued = {**OWNER, "job_id": "job-7", "text": "SLOW then the footer", "mode": "queue"}
    assert service.post("/coding/reply", json=queued).json()["state"] == "working"
    time.sleep(3)

    assert _status(service, "job-7")["state"] == "working"
    steered = {**OWNER, "job_id": "job-7", "text": "Fix the footer", "mode": "steer"}
    assert service.post("/coding/reply", json=steered).status_code == 200
    job = _ended(service, "job-7")
    assert job["state"] == "done", job["error"]
    assert [c["subject"] for c in job["commits"]] == ["Fix the header", "Fix the footer"]


def test_an_unexpected_error_in_the_watch_ends_the_job_failed(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refused(self: Receipts, record: dict[str, Any]) -> None:
        raise FileRefusal("The home folder is full.")

    monkeypatch.setattr(Receipts, "progress", refused)
    _start(service, "job-2", "Fix the header")

    job = _ended(service, "job-2")

    assert job["state"] == "failed"
    assert job["error"] and "FileRefusal" not in job["error"]


def test_a_cancel_as_the_job_ends_keeps_the_end_it_came_after(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ending = _held_once(monkeypatch, "_commits")
    _start(service, "job-3", "Fix the header")
    assert ending.wait(20)

    cancelled = service.post("/coding/cancel", json={**OWNER, "job_id": "job-3"})

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "done"
    assert [c["subject"] for c in cancelled.json()["commits"]] == ["Fix the header"]
    assert _status(service, "job-3")["state"] == "done"


def test_a_cancel_before_the_repository_is_ready_shows_no_commits(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    preparing = _held_once(monkeypatch, "prepare")
    _start(service, "job-4", "Fix the header")
    assert preparing.wait(20)

    cancelled = service.post("/coding/cancel", json={**OWNER, "job_id": "job-4"})

    assert cancelled.status_code == 200, cancelled.text
    job = cancelled.json()
    assert job["state"] == "stopped"
    assert (job["commits"], job["changes"], job["work"]) == ([], None, None)


def test_what_a_job_saves_hides_the_values_of_its_secrets(
    service: TestClient, data_dir: Path
) -> None:
    _start(
        service,
        "job-5",
        f"Fix the header\nCharge with the key {SECRET}",
        secrets={"STRIPE_KEY": SECRET},
    )
    job = _ended(service, "job-5")
    assert job["state"] == "done", job["error"]

    dumped = service.post("/coding/dump", json={**OWNER, "job_id": "job-5"})
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-5"})

    file = data_dir / "home" / "coding-jobs" / "job-5.transcript.jsonl"
    assert dumped.status_code == 200, dumped.text
    for said in (file.read_text(), transcript.text, json.dumps(job)):
        assert SECRET not in said
    assert "[REDACTED]" in file.read_text()
    kept = list((data_dir / "coding-jobs").glob("*.transcript.json"))
    assert kept and all(SECRET not in each.read_text() for each in kept)


def test_a_coding_agent_that_cannot_start_says_so_in_plain_words(service: TestClient) -> None:
    _start(service, "job-6", "Fix the header", brief="NO-START")

    job = _ended(service, "job-6")

    assert job["state"] == "failed"
    assert job["error"] == "Atlas's coding agent couldn't start on the cloud computer."
