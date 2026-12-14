"""Coding jobs done by the user's Claude Code through the service's routes (a stand-in for Claude
Code, `tests/fake_claude_code.py`, installed by a stand-in for npm, `tests/fake_npm.py`)."""

import asyncio
import json
import os
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.claude_code import HOME_FOLDER, Install, outside_the_repository
from cloud_computer.coding_agents import CodingSetup
from cloud_computer.coding_receipts import Receipts
from cloud_computer.keys import hash_of
from cloud_computer.terminal import LocalTerminal
from tests.conftest import KEY

TESTS = Path(__file__).parent
OWNER = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "folder": "chats/Site"}
API_KEY = "sk-ant-api03-users-own-key-0123456789"
BRIEF = "Commit your work on your Work branch."
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201e2213bc80000000049454e44ae426082"
)


@pytest.fixture
def install(tmp_path: Path) -> Install:
    package = tmp_path / "claude_code"
    package.mkdir()
    (package / "package.json").write_text('{"dependencies": {"@anthropic-ai/claude-code": "x"}}')
    (package / "package-lock.json").write_text(json.dumps(_lockfile()))
    skills = tmp_path / "skills"
    (skills / "systematic-debugging").mkdir(parents=True)
    (skills / "systematic-debugging" / "SKILL.md").write_text("---\nname: x\n---\n")
    for stand_in in ("fake_claude_code.py", "fake_npm.py"):
        os.chmod(TESTS / stand_in, 0o755)
    return Install(package=package, npm=str(TESTS / "fake_npm.py"), skills=skills)


def _lockfile(*, unreachable: bool = False) -> dict[str, Any]:
    pinned = {"@anthropic-ai/claude-code": "9.9.9"}
    packages = {
        "": {"dependencies": pinned},
        "node_modules/@anthropic-ai/claude-code": {"version": "9.9.9"},
    }
    return {
        "lockfileVersion": 3,
        "packages": packages,
        **({"unreachable": True} if unreachable else {}),
    }


def _service(data_dir: Path, install: Install) -> TestClient:
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        coding=CodingSetup(claude_code=install, poll=0.05),
    )
    return TestClient(app, headers={"Authorization": f"Bearer {KEY}"})


@pytest.fixture
def repository(data_dir: Path) -> Path:
    folder = data_dir / "home" / "chats" / "Site" / "site"
    folder.mkdir(parents=True)
    _git(folder, "init", "-q", "-b", "main")
    # git guesses who commits from the host's name, which a Linux host's name doesn't pass.
    _git(folder, "config", "user.name", "Dana")
    _git(folder, "config", "user.email", "dana@example.com")
    (folder / "README.md").write_text("# Site\n")
    _git(folder, "add", "README.md")
    _git(folder, "commit", "-qm", "First")
    return folder


@pytest.fixture
def service(data_dir: Path, repository: Path, install: Install) -> Iterator[TestClient]:
    with _service(data_dir, install) as client:
        yield client


def _git(folder: Path, *arguments: str) -> str:
    who = {"GIT_AUTHOR_NAME": "Dana", "GIT_AUTHOR_EMAIL": "dana@example.com"}
    who |= {"GIT_COMMITTER_NAME": "Dana", "GIT_COMMITTER_EMAIL": "dana@example.com"}
    return subprocess.run(
        ["git", *arguments],
        cwd=folder,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **who},
    ).stdout


def _start(
    service: TestClient, job_id: str, prompt: str, key: str | None = API_KEY, **more: Any
) -> Any:
    return service.post(
        "/coding/start",
        json={
            **OWNER,
            "job_id": job_id,
            "agent": "claude_code",
            "directory": "site",
            "prompt": prompt,
            "brief": BRIEF,
            "work_branch": "atlas/" + job_id,
            "secrets": {"ANTHROPIC_API_KEY": key} if key else {},
            **more,
        },
    )


def _reply(service: TestClient, job_id: str, text: str, mode: str) -> Any:
    replied = service.post(
        "/coding/reply",
        json={**OWNER, "job_id": job_id, "text": text, "mode": mode},
    )
    assert replied.status_code == 200, replied.text
    return replied.json()


def _ended(service: TestClient, job_id: str, within: float = 20) -> dict[str, Any]:
    deadline = time.monotonic() + within
    while True:
        job = service.post("/coding/status", json={**OWNER, "job_id": job_id})
        assert job.status_code == 200, job.text
        if job.json()["state"] not in ("starting", "working") or time.monotonic() > deadline:
            return job.json()
        time.sleep(0.05)


def _installs(data_dir: Path) -> int:
    counted = data_dir / "home" / "fake-npm-installs"
    return int(counted.read_text()) if counted.is_file() else 0


def test_claude_code_is_installed_on_first_use_and_comes_back_with_its_commits(
    service: TestClient, repository: Path, data_dir: Path
) -> None:
    started = _start(service, "job-1", "Fix the login bug")

    assert started.status_code == 200, started.text
    assert started.json()["state"] == "starting"
    job = _ended(service, "job-1")
    assert job["state"] == "done", job["error"]
    assert job["trouble"] is None
    assert job["branch"] == "atlas/job-1"
    assert [commit["subject"] for commit in job["commits"]] == ["Fix the login bug"]
    assert job["work"] is not None
    assert "key yes; brief True" in job["summary"]
    assert "skills systematic-debugging; CLAUDE.md False" in job["summary"]
    assert "/coding-jobs/job-1.tmp (made)." in job["summary"]
    assert not (repository / "CLAUDE.md").exists()
    assert (data_dir / "home" / HOME_FOLDER / "9.9.9" / "node_modules/.bin/claude").exists()
    assert _installs(data_dir) == 1

    assert _start(service, "job-2", "Add a footer").status_code == 200
    assert _ended(service, "job-2")["state"] == "done"
    assert _installs(data_dir) == 1


def test_a_follow_up_after_the_end_takes_the_same_session_up_again(service: TestClient) -> None:
    assert _start(service, "job-3", "Fix the login bug").status_code == 200
    first = _ended(service, "job-3")
    session = first["summary"].split("session ")[1].split(";")[0]

    refused = service.post("/coding/reply", json={**OWNER, "job_id": "job-3", "text": "More"})
    assert refused.status_code == 409
    replied = service.post(
        "/coding/reply",
        json={
            **OWNER,
            "job_id": "job-3",
            "text": "Also fix the footer",
            "secrets": {"ANTHROPIC_API_KEY": API_KEY},
        },
    )

    assert replied.status_code == 200, replied.text
    job = _ended(service, "job-3")
    assert job["state"] == "done", job["error"]
    assert f"session {session}; resumed True" in job["summary"]
    assert [c["subject"] for c in job["commits"]] == ["Fix the login bug", "Also fix the footer"]


def test_an_interrupt_stops_the_turn_and_the_same_process_takes_the_follow_up(
    service: TestClient,
) -> None:
    assert _start(service, "job-4", "SLOW rewrite everything").status_code == 200
    _working(service, "job-4")

    _reply(service, "job-4", "Stop that and just fix the footer", "interrupt")

    job = _ended(service, "job-4")
    assert job["state"] == "done", job["error"]
    assert job["summary"].startswith("Committed Stop that and just fix the footer")
    assert "resumed False" in job["summary"]
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-4"}).json()
    told = [entry["text"] for entry in transcript["entries"] if entry["role"] == "user"]
    assert told == ["SLOW rewrite everything", "Stop that and just fix the footer"]
    steps = [(tool["tool"], tool["title"]) for e in transcript["entries"] for tool in e["tools"]]
    committed = "git commit -qm 'Stop that and just fix the footer'"
    assert ("Bash", f"echo 0 >> work.txt && git add work.txt && {committed}") in steps


def test_a_follow_up_kept_when_claude_code_dies_takes_the_session_up_again_and_is_told(
    service: TestClient, data_dir: Path
) -> None:
    assert _start(service, "job-18", "CRASH rewrite everything").status_code == 200
    _working(service, "job-18")
    _reply(service, "job-18", "Add a footer", "queue")

    (data_dir / "home" / "fake-crash").touch()

    job = _ended(service, "job-18")
    assert job["state"] == "done", job["error"]
    assert [c["subject"] for c in job["commits"]] == ["Add a footer"]
    assert job["summary"].startswith("Committed Add a footer")
    assert "resumed True" in job["summary"]
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-18"}).json()
    told = [entry["text"] for entry in transcript["entries"] if entry["role"] == "user"]
    assert told == ["CRASH rewrite everything", "Add a footer"]


def test_claude_code_dying_during_a_follow_up_is_no_done(
    service: TestClient, data_dir: Path
) -> None:
    assert _start(service, "job-19", "SLOW rewrite everything").status_code == 200
    _working(service, "job-19")
    (data_dir / "home" / "fake-crash").touch()
    _reply(service, "job-19", "CRASH add a footer", "queue")
    _reply(service, "job-19", "Just fix the login", "steer")

    job = _ended(service, "job-19")

    assert job["state"] == "failed"
    assert "Committed Just fix the login" not in job["summary"]
    cut = "Claude Code stopped before it finished; how far it got is in the transcript."
    assert job["error"] == cut


def test_a_steer_reaches_the_running_turn_and_a_queued_follow_up_waits_for_it(
    service: TestClient,
) -> None:
    assert _start(service, "job-15", "SLOW rewrite everything").status_code == 200
    _working(service, "job-15")

    _reply(service, "job-15", "Add a footer", "queue")
    _reply(service, "job-15", "Just fix the login", "steer")

    job = _ended(service, "job-15")
    assert job["state"] == "done", job["error"]
    assert [c["subject"] for c in job["commits"]] == ["Just fix the login", "Add a footer"]
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-15"}).json()
    finals = [e["text"] for e in transcript["entries"] if e["text"].startswith("Committed")]
    assert "steered True" in finals[0] and "steered False" in finals[1]
    assert all("resumed False" in final for final in finals)


@pytest.mark.parametrize("mode", ["steer", "interrupt"])
def test_a_follow_up_kept_before_the_first_message_is_told_acts_ahead_of_queued_ones(
    service: TestClient, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    preparing = threading.Event()
    prepare = Receipts.prepare

    async def held(self: Receipts, record: dict[str, Any]) -> Any:
        preparing.set()
        await asyncio.sleep(1.5)
        return await prepare(self, record)

    monkeypatch.setattr(Receipts, "prepare", held)
    assert _start(service, "job-21", "SLOW rewrite everything").status_code == 200
    assert preparing.wait(20)

    _reply(service, "job-21", "Add a footer", "queue")
    _reply(service, "job-21", "Just fix the login", mode)

    job = _ended(service, "job-21")
    assert job["state"] == "done", job["error"]
    assert [c["subject"] for c in job["commits"]] == ["Just fix the login", "Add a footer"]


def test_the_tasks_stop_ends_the_job_stopped_with_its_kept_follow_up_never_told(
    service: TestClient,
) -> None:
    assert _start(service, "job-22", "SLOW rewrite everything").status_code == 200
    _working(service, "job-22")
    _reply(service, "job-22", "Add a footer", "queue")
    task = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "epoch": 1}
    assert service.post("/tasks/claim", json=task).status_code == 200

    assert service.post("/tasks/stop", json=task).status_code == 200

    later = {**OWNER, **task, "epoch": 2, "job_id": "job-22"}
    assert service.post("/tasks/claim", json={**task, "epoch": 2}).status_code == 200
    deadline = time.monotonic() + 20
    while (job := service.post("/coding/status", json=later).json())["state"] == "working":
        assert time.monotonic() < deadline, job
        time.sleep(0.05)
    assert job["state"] == "stopped", job
    transcript = service.post("/coding/transcript", json=later).json()
    told = [entry["text"] for entry in transcript["entries"] if entry["role"] == "user"]
    assert told == ["SLOW rewrite everything"]


def test_tasks_stop_during_progress_check_still_ends_the_job_stopped(
    service: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    checking_progress = threading.Event()
    execute = LocalTerminal._execute  # pyright: ignore[reportPrivateUsage] - pauses the progress check mid-run

    async def held_progress(
        self: LocalTerminal,
        session_id: str,
        command: str,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        if "git diff --numstat" in command:
            checking_progress.set()
            await asyncio.sleep(2.0)
        return await execute(self, session_id, command, *args, **kwargs)

    monkeypatch.setattr(LocalTerminal, "_execute", held_progress)
    assert _start(service, "job-22-progress", "SLOW rewrite everything").status_code == 200
    _working(service, "job-22-progress")
    assert checking_progress.wait(10)

    task = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "epoch": 1}
    assert service.post("/tasks/claim", json=task).status_code == 200
    assert service.post("/tasks/stop", json=task).status_code == 200

    later = {**OWNER, **task, "epoch": 2, "job_id": "job-22-progress"}
    assert service.post("/tasks/claim", json={**task, "epoch": 2}).status_code == 200
    deadline = time.monotonic() + 5
    while (job := service.post("/coding/status", json=later).json())["state"] == "working":
        assert time.monotonic() < deadline, job
        time.sleep(0.05)
    assert job["state"] == "stopped", job


def test_a_working_job_says_its_change_counts(service: TestClient) -> None:
    assert _start(service, "job-16", "SLOW rewrite everything").status_code == 200
    _working(service, "job-16")
    deadline = time.monotonic() + 10

    while not ((job := _status(service, "job-16"))["changes"] and job["changes"]["files"]):
        assert time.monotonic() < deadline, job
        time.sleep(0.05)

    assert job["state"] == "working"
    assert job["changes"] == {"added": 1, "removed": 0, "files": 1}
    service.post("/coding/cancel", json={**OWNER, "job_id": "job-16"})


def test_images_go_as_images_and_a_named_model_is_its_model(
    service: TestClient, data_dir: Path
) -> None:
    (data_dir / "home" / "chats" / "Site" / "shot.png").write_bytes(PNG)

    started = _start(
        service, "job-17", "Fix what the picture shows", model="opus", images=["shot.png"]
    )

    assert started.status_code == 200, started.text
    job = _ended(service, "job-17")
    assert job["state"] == "done", job["error"]
    assert "model opus; images 1" in job["summary"]


def test_cancelling_stops_claude_code(service: TestClient) -> None:
    assert _start(service, "job-5", "SLOW rewrite everything").status_code == 200
    _working(service, "job-5")

    cancelled = service.post("/coding/cancel", json={**OWNER, "job_id": "job-5"})

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "stopped"
    assert _ended(service, "job-5")["state"] == "stopped"


@pytest.mark.parametrize("lease", ["lapsed", "stopped", "a newer execution not yet claimed"])
def test_a_job_is_cancelled_whatever_its_tasks_lease(
    service: TestClient, lease: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _start(service, "job-14", "SLOW rewrite everything").status_code == 200
    _working(service, "job-14")
    task = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "epoch": 1}
    assert service.post("/tasks/claim", json=task).status_code == 200
    if lease == "lapsed":
        later = time.time() + 3600
        monkeypatch.setattr("cloud_computer.leases.time.time", lambda: later)
    elif lease == "stopped":
        assert service.post("/tasks/stop", json=task).status_code == 200
    else:
        task["epoch"] = 2

    cancelled = service.post("/coding/cancel", json={**OWNER, **task, "job_id": "job-14"})

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] not in ("starting", "working")


def test_a_cancel_while_a_start_that_cant_prepare_ends_answers_that_end(
    service: TestClient, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (data_dir / "home" / "chats" / "Site" / "broken" / ".git").mkdir(parents=True)
    ending = threading.Event()
    end = Receipts.end

    async def held(self: Receipts, *arguments: Any, **named: Any) -> None:
        ending.set()
        await asyncio.sleep(1.5)
        await end(self, *arguments, **named)

    monkeypatch.setattr(Receipts, "end", held)
    assert _start(service, "job-20", "Fix it", directory="broken").status_code == 200
    assert ending.wait(20)

    cancelled = service.post("/coding/cancel", json={**OWNER, "job_id": "job-20"})

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "failed", cancelled.json()
    assert "couldn't be prepared" in (cancelled.json()["error"] or "")


def test_a_refused_key_fails_the_job_at_once_saying_so(service: TestClient) -> None:
    assert (
        _start(service, "job-6", "Fix it", key="sk-ant-refused-key-0123456789").status_code == 200
    )

    job = _ended(service, "job-6", within=10)

    assert (job["state"], job["trouble"]) == ("failed", "bad_key")
    assert "refused" in job["error"]


def test_no_key_fails_the_job_as_not_signed_in(service: TestClient) -> None:
    assert _start(service, "job-7", "Fix it", key=None).status_code == 200

    job = _ended(service, "job-7")

    assert (job["state"], job["trouble"]) == ("failed", "not_signed_in")


def test_an_install_that_fails_says_claude_code_is_not_installed(
    data_dir: Path, repository: Path, install: Install
) -> None:
    (install.package / "package-lock.json").write_text(json.dumps(_lockfile(unreachable=True)))
    with _service(data_dir, install) as service:
        assert _start(service, "job-8", "Fix it").status_code == 200

        job = _ended(service, "job-8")

    assert (job["state"], job["trouble"]) == ("failed", "not_installed")
    assert job["commits"] == []


def test_a_job_of_claude_code_reads_the_same_after_a_restart(
    service: TestClient, data_dir: Path, install: Install
) -> None:
    assert _start(service, "job-9", "Fix the login bug").status_code == 200
    job = _ended(service, "job-9")

    with _service(data_dir, install) as restarted:
        assert restarted.post("/coding/status", json={**OWNER, "job_id": "job-9"}).json() == job
        other = restarted.post("/coding/status", json={**OWNER, "task_id": "t2", "job_id": "job-9"})
        assert other.status_code == 404


def _status(service: TestClient, job_id: str) -> dict[str, Any]:
    return service.post("/coding/status", json={**OWNER, "job_id": job_id}).json()


def _working(service: TestClient, job_id: str) -> None:
    deadline = time.monotonic() + 10
    while True:
        status = _status(service, job_id)
        transcript = None
        if status["state"] == "working":
            transcript = service.post("/coding/transcript", json={**OWNER, "job_id": job_id}).json()
            if any(entry["role"] == "assistant" for entry in transcript["entries"]):
                return
        assert time.monotonic() < deadline, (status, transcript)
        time.sleep(0.05)


def test_the_release_pins_claude_code() -> None:
    project = TESTS.parent
    lock = json.loads((project / "claude_code" / "package-lock.json").read_text())
    package = json.loads((project / "claude_code" / "package.json").read_text())
    version = Install(project / "claude_code").version
    pinned = {"@anthropic-ai/claude-code": version}

    assert package["dependencies"] == lock["packages"][""]["dependencies"] == pinned
    installed = {name: each for name, each in lock["packages"].items() if name}
    assert "node_modules/@anthropic-ai/claude-code-linux-x64" in installed
    for each in installed.values():
        assert each["version"] == version
        assert each["integrity"].startswith("sha512-")


def test_only_the_repositorys_own_claude_md_loads_none_from_a_folder_above_it() -> None:
    """Claude Code loads the CLAUDE.md of every folder above its working folder as instructions."""
    excluded = outside_the_repository("/data/home/chats/Site (draft)/site")

    assert "/data/home/.claude/CLAUDE.md" in excluded
    assert "/data/home/CLAUDE.md" in excluded and "/CLAUDE.md" in excluded
    assert "/data/home/chats/Site \\(draft\\)/.claude/rules/**" in excluded
    assert not any(path.startswith("/data/home/chats/Site \\(draft\\)/site/") for path in excluded)


def test_error_during_execution_with_error_text_fails_instead_of_reporting_stopped() -> None:
    from cloud_computer import claude_code

    said = [
        {
            "type": "result",
            "subtype": "error_during_execution",
            "is_error": True,
            "result": "Rate limit exceeded",
            "session_id": "ses-1",
        }
    ]
    out = claude_code.outcome(said, stopped=False)
    assert out.state == "failed"
    assert out.error == "Rate limit exceeded"
    assert any(m["info"].get("error") for m in claude_code.messages(said))


def test_own_agent_jobs_reads_output_past_50mb_without_returning_empty(
    service: TestClient, data_dir: Path
) -> None:
    assert _start(service, "job-big", "Fix the login bug").status_code == 200
    assert _ended(service, "job-big")["state"] == "done"
    big = data_dir / "home" / "coding-jobs" / "job-big.claude-code.jsonl"
    padding = "x" * (51 * 1024 * 1024)
    big.write_text(
        json.dumps({"type": "user", "isReplay": True, "message": {"content": padding}})
        + "\n"
        + json.dumps(
            {
                "type": "assistant",
                "message": {
                    "id": "m-big",
                    "content": [{"type": "text", "text": "Finished past 50 MB."}],
                },
            }
        )
        + "\n"
    )
    dumped = service.post("/coding/dump", json={**OWNER, "job_id": "job-big"})
    assert dumped.status_code == 200, dumped.text
    transcript = (data_dir / "home" / dumped.json()["path"].removeprefix("~/")).read_text()
    assert "Finished past 50 MB." in transcript
