"""Coding jobs done by the user's Claude Code through the service's routes (a stand-in for Claude
Code, `tests/fake_claude_code.py`, installed by a stand-in for npm, `tests/fake_npm.py`): installed
on first use from the release's lockfile at the version it pins, run as one live session in the
job's repository with the user's Claude API key from their secrets, steered, interrupted and
queued while it works, shown images, on the model the user named, followed up on the same
session after it ended, stopped, and its trouble (no key, a refused key, no install) said plainly
in the receipt."""

import json
import os
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.claude_code import HOME_FOLDER, Install, outside_the_repository
from cloud_computer.coding_agents import CodingSetup
from cloud_computer.keys import hash_of
from tests.conftest import KEY

TESTS = Path(__file__).parent
OWNER = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "folder": "chats/Site"}
API_KEY = "sk-ant-api03-users-own-key-0123456789"
BRIEF = "Commit your work on your Work branch."
# A one-pixel PNG.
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
    """A lockfile pinning a stand-in version, which the install takes its folder's name from."""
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
    # The engine names who commits in every repository it gives a job; without that, git guesses
    # from the host's name, which a Mac's `.local` passes and a Linux host's doesn't.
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
    # The user's key reached it, the brief came as its system prompt and no CLAUDE.md was written
    # into the repository; the coding skills are its user skills.
    assert "key yes; brief True" in job["summary"]
    assert "skills systematic-debugging; CLAUDE.md False" in job["summary"]
    # Its temporary files live in the job's own folder, not the sandbox's /tmp.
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
    # The session went on in the same process: nothing was resumed.
    assert "resumed False" in job["summary"]
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-4"}).json()
    told = [entry["text"] for entry in transcript["entries"] if entry["role"] == "user"]
    assert told == ["SLOW rewrite everything", "Stop that and just fix the footer"]
    # Each step says what it acted on, from its own input: the command, not its description.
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

    # The steered turn's result came before the follow-up it died on: the job didn't finish.
    assert job["state"] == "failed"
    assert job["error"] and "Committed Just fix the login" not in job["summary"]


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


def test_a_working_job_says_its_change_counts(service: TestClient) -> None:
    assert _start(service, "job-16", "SLOW rewrite everything").status_code == 200
    _working(service, "job-16")
    deadline = time.monotonic() + 10

    while (job := _status(service, "job-16"))["changes"] is None:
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
    """The engine's Stop ends a job whatever its task's lease: lapsed (the task answered),
    stopped, or behind the execution asking (a later message to the chat, not yet on the cloud
    computer). The job runs on its own past its task's turn, and nothing else stops it."""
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
    while service.post("/coding/status", json={**OWNER, "job_id": job_id}).json()["state"] != (
        "working"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    time.sleep(0.5)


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
    # That no image installs it is checked on a provisioned machine
    # (`infra/cloud-computer/conformance/claude_code_job.py`, `not_in_the_image`).


def test_only_the_repositorys_own_claude_md_loads_none_from_a_folder_above_it() -> None:
    """Claude Code loads the CLAUDE.md of every folder above its working folder as project
    instructions, the home folder's `.claude/CLAUDE.md` (the user's own) among them; on the cloud
    computer only the repository's own load."""
    excluded = outside_the_repository("/data/home/chats/Site (draft)/site")

    assert "/data/home/.claude/CLAUDE.md" in excluded
    assert "/data/home/CLAUDE.md" in excluded and "/CLAUDE.md" in excluded
    assert "/data/home/chats/Site \\(draft\\)/.claude/rules/**" in excluded
    assert not any(path.startswith("/data/home/chats/Site \\(draft\\)/site/") for path in excluded)
