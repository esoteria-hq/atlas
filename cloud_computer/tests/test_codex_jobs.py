"""Coding jobs done by the user's Codex through the service's routes (a stand-in for Codex,
`tests/fake_codex.py`, installed by a stand-in for npm, `tests/fake_npm.py`): installed on first
use from the release's lockfile at the version it pins, signed in once on the machine by the device
sign-in and kept with the command-line logins for later jobs (or signed in for the job alone with
the user's OpenAI API key from their secrets), run as one live session (`codex app-server`) in the
job's repository, steered, interrupted and queued while it works, shown images, on the model the
user named, followed up on the same thread after it ended, stopped, and its trouble (no sign-in, a
refused key, no install) said plainly in the receipt."""

import json
import os
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.codex import HOME_FOLDER
from cloud_computer.coding_agents import CodingSetup
from cloud_computer.keys import hash_of
from cloud_computer.own_agents import Install
from tests.conftest import KEY

TESTS = Path(__file__).parent
OWNER = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "folder": "chats/Site"}
API_KEY = "sk-proj-users-own-openai-key-0123456789"
BRIEF = "Commit your work on your Work branch."
# A one-pixel PNG.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201e2213bc80000000049454e44ae426082"
)


@pytest.fixture
def install(tmp_path: Path) -> Install:
    package = tmp_path / "codex"
    package.mkdir()
    (package / "package.json").write_text('{"dependencies": {"@openai/codex": "x"}}')
    (package / "package-lock.json").write_text(json.dumps(_lockfile()))
    skills = tmp_path / "skills"
    (skills / "systematic-debugging").mkdir(parents=True)
    (skills / "systematic-debugging" / "SKILL.md").write_text("---\nname: x\n---\n")
    for stand_in in ("fake_codex.py", "fake_npm.py"):
        os.chmod(TESTS / stand_in, 0o755)
    return Install(package=package, npm=str(TESTS / "fake_npm.py"), skills=skills)


def _lockfile(*, unreachable: bool = False) -> dict[str, Any]:
    """A lockfile pinning a stand-in version, which the install takes its folder's name from."""
    packages = {
        "": {"dependencies": {"@openai/codex": "9.9.9"}},
        "node_modules/@openai/codex": {"version": "9.9.9"},
    }
    return {
        "lockfileVersion": 3,
        "packages": packages,
        **({"unreachable": True} if unreachable else {}),
    }


def _service(data_dir: Path, install: Install) -> TestClient:
    app = create_app(
        data_dir=data_dir, key_hash=hash_of(KEY), coding=CodingSetup(codex=install, poll=0.05)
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
    service: TestClient,
    job_id: str,
    prompt: str,
    secrets: dict[str, str] | None = None,
    **more: Any,
) -> Any:
    return service.post(
        "/coding/start",
        json={
            **OWNER,
            "job_id": job_id,
            "agent": "codex",
            "directory": "site",
            "prompt": prompt,
            "brief": BRIEF,
            "work_branch": "atlas/" + job_id,
            "secrets": secrets or {},
            **more,
        },
    )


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


def _codex_home(data_dir: Path) -> Path:
    return data_dir / "home" / HOME_FOLDER / "home"


def _signed_in(service: TestClient, data_dir: Path) -> dict[str, Any]:
    """The device sign-in, done: the link and code it showed, and how its command ended."""
    started = service.post(
        "/coding/sign-in", json={**OWNER, "agent": "codex", "command_id": "codex-sign-in"}
    )
    assert started.status_code == 200, started.text
    shown = _command(service, lambda ran: "FAKE-12345" in ran["output"])
    (_codex_home(data_dir) / "fake-device-approved").touch()
    ended = _command(service, lambda ran: ran["status"] != "running")
    return {"shown": shown["output"], **ended}


def _command(service: TestClient, until: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    deadline = time.monotonic() + 20
    while True:
        ran = service.post("/terminal/status", json={**OWNER, "command_id": "codex-sign-in"})
        assert ran.status_code == 200, ran.text
        if until(ran.json()):
            return ran.json()
        assert time.monotonic() < deadline, ran.json()
        time.sleep(0.05)


def test_codex_is_installed_on_first_use_and_comes_back_with_its_commits(
    service: TestClient, repository: Path, data_dir: Path
) -> None:
    secrets = {"OPENAI_API_KEY": API_KEY, "OPENAI_BASE_URL": "http://11.0.0.92:8787/v1"}
    started = _start(service, "job-1", "Fix the login bug", secrets)

    assert started.status_code == 200, started.text
    assert started.json()["state"] == "starting"
    job = _ended(service, "job-1")
    assert job["state"] == "done", job["error"]
    assert job["trouble"] is None
    assert job["branch"] == "atlas/job-1"
    assert [commit["subject"] for commit in job["commits"]] == ["Fix the login bug"]
    assert job["work"] is not None
    # The user's key reached it, the brief came as its developer instructions and no AGENTS.md
    # was written into the repository; the coding skills are its user skills. The base address
    # reached it too, and came as one of the user's secrets, so what the job says hides it.
    assert "signed in by key; brief True" in job["summary"]
    assert "skills systematic-debugging; base [REDACTED]" in job["summary"]
    assert "AGENTS.md False" in job["summary"]
    assert not (repository / "AGENTS.md").exists()
    assert (data_dir / "home" / HOME_FOLDER / "9.9.9" / "node_modules/.bin/codex").exists()
    # The key signed it in for the job alone: no sign-in was kept.
    assert not (_codex_home(data_dir) / "auth.json").exists()
    assert _installs(data_dir) == 1
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-1"}).json()
    assert any(t["tool"] == "exec_command" for e in transcript["entries"] for t in e["tools"])

    assert _start(service, "job-2", "Add a footer", {"OPENAI_API_KEY": API_KEY}).status_code == 200
    assert _ended(service, "job-2")["state"] == "done"
    assert _installs(data_dir) == 1


def test_the_key_that_signs_codex_in_never_lands_on_disk(
    service: TestClient, data_dir: Path
) -> None:
    started = _start(service, "job-key", "Fix the login bug", {"OPENAI_API_KEY": API_KEY})

    assert started.status_code == 200, started.text
    job = _ended(service, "job-key")
    assert job["state"] == "done", job["error"]
    assert "signed in by key" in job["summary"]
    snapshots = list((_codex_home(data_dir) / "shell_snapshots").glob("*.sh"))
    assert snapshots, "Codex copied no environment to disk"
    holding = [
        str(path.relative_to(data_dir))
        for path in data_dir.rglob("*")
        if path.is_file() and API_KEY.encode() in path.read_bytes()
    ]
    assert holding == []


def test_with_no_sign_in_and_no_key_the_job_fails_as_not_signed_in(service: TestClient) -> None:
    assert _start(service, "job-3", "Fix it").status_code == 200

    job = _ended(service, "job-3")

    assert (job["state"], job["trouble"]) == ("failed", "not_signed_in")
    assert "isn't signed in" in job["error"]


def test_the_device_sign_in_is_kept_for_later_jobs_and_preferred_over_a_key(
    service: TestClient, data_dir: Path
) -> None:
    signed_in = _signed_in(service, data_dir)

    assert "https://auth.openai.com/codex/device" in signed_in["shown"]
    assert (signed_in["status"], signed_in["exit_code"]) == ("completed", 0)
    assert "Successfully logged in" in signed_in["output"]
    # Kept with the command-line logins (the home folder's .local), the machine's alone.
    kept = _codex_home(data_dir)
    assert (kept / "auth.json").is_file()
    assert kept.stat().st_mode & 0o077 == 0

    assert _start(service, "job-4", "Fix the login bug").status_code == 200
    job = _ended(service, "job-4")
    assert job["state"] == "done", job["error"]
    assert "signed in by sign_in dana" in job["summary"]

    with_key = _start(service, "job-5", "Add a footer", {"OPENAI_API_KEY": API_KEY})
    assert with_key.status_code == 200
    assert "signed in by sign_in dana" in _ended(service, "job-5")["summary"]

    again = service.post(
        "/coding/sign-in", json={**OWNER, "agent": "codex", "command_id": "codex-sign-in-2"}
    )
    assert again.status_code == 200, again.text
    ran = service.post("/terminal/status", json={**OWNER, "command_id": "codex-sign-in-2"})
    deadline = time.monotonic() + 10
    while ran.json()["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.05)
        ran = service.post("/terminal/status", json={**OWNER, "command_id": "codex-sign-in-2"})
    assert "already signed in" in ran.json()["output"]


def test_a_follow_up_after_the_end_takes_the_same_thread_up_again(
    service: TestClient, data_dir: Path
) -> None:
    _signed_in(service, data_dir)
    assert _start(service, "job-6", "Fix the login bug").status_code == 200
    first = _ended(service, "job-6")
    thread = first["summary"].split("thread ")[1].split(";")[0]

    replied = service.post(
        "/coding/reply", json={**OWNER, "job_id": "job-6", "text": "Also fix the footer"}
    )

    assert replied.status_code == 200, replied.text
    job = _ended(service, "job-6")
    assert job["state"] == "done", job["error"]
    assert f"thread {thread}; resumed True" in job["summary"]
    assert [c["subject"] for c in job["commits"]] == ["Fix the login bug", "Also fix the footer"]


def test_an_interrupt_stops_the_turn_and_the_same_process_takes_the_follow_up(
    service: TestClient,
) -> None:
    secrets = {"OPENAI_API_KEY": API_KEY}
    assert _start(service, "job-7", "SLOW rewrite everything", secrets).status_code == 200
    _working(service, "job-7")

    _reply(service, "job-7", "Stop that and just fix the footer", "interrupt")

    job = _ended(service, "job-7")
    assert job["state"] == "done", job["error"]
    assert job["summary"].startswith("Committed Stop that and just fix the footer")
    # The thread went on in the same process: nothing was resumed.
    assert "resumed False" in job["summary"]
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-7"}).json()
    told = [entry["text"] for entry in transcript["entries"] if entry["role"] == "user"]
    assert told == ["SLOW rewrite everything", "Stop that and just fix the footer"]


def test_a_follow_up_kept_when_codex_dies_takes_the_thread_up_again_and_is_told(
    service: TestClient, data_dir: Path
) -> None:
    secrets = {"OPENAI_API_KEY": API_KEY}
    assert _start(service, "job-13", "CRASH rewrite everything", secrets).status_code == 200
    _working(service, "job-13")
    _reply(service, "job-13", "Add a footer", "queue")

    (data_dir / "home" / "fake-crash").touch()

    job = _ended(service, "job-13")
    assert job["state"] == "done", job["error"]
    assert [c["subject"] for c in job["commits"]] == ["Add a footer"]
    assert job["summary"].startswith("Committed Add a footer")
    assert "resumed True" in job["summary"]
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-13"}).json()
    told = [entry["text"] for entry in transcript["entries"] if entry["role"] == "user"]
    assert told == ["CRASH rewrite everything", "Add a footer"]


def test_codex_dying_during_a_follow_up_is_no_done(service: TestClient, data_dir: Path) -> None:
    secrets = {"OPENAI_API_KEY": API_KEY}
    assert _start(service, "job-14", "SLOW rewrite everything", secrets).status_code == 200
    _working(service, "job-14")
    (data_dir / "home" / "fake-crash").touch()
    _reply(service, "job-14", "CRASH add a footer", "queue")
    _reply(service, "job-14", "Just fix the login", "steer")

    job = _ended(service, "job-14")

    # The steered turn completed before the follow-up it died on: the job didn't finish.
    assert job["state"] == "failed"
    assert job["error"] and "Committed Just fix the login" not in job["summary"]


def test_a_steer_joins_the_running_turn_and_a_queued_follow_up_waits_for_it(
    service: TestClient,
) -> None:
    secrets = {"OPENAI_API_KEY": API_KEY}
    assert _start(service, "job-11", "SLOW rewrite everything", secrets).status_code == 200
    _working(service, "job-11")

    _reply(service, "job-11", "Add a footer", "queue")
    _reply(service, "job-11", "Just fix the login", "steer")

    job = _ended(service, "job-11")
    assert job["state"] == "done", job["error"]
    assert [c["subject"] for c in job["commits"]] == ["Just fix the login", "Add a footer"]
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-11"}).json()
    finals = [e["text"] for e in transcript["entries"] if e["text"].startswith("Committed")]
    assert "steered True" in finals[0] and "steered False" in finals[1]


def test_images_go_as_images_and_a_named_model_is_its_model(
    service: TestClient, data_dir: Path, repository: Path
) -> None:
    (data_dir / "home" / "chats" / "Site" / "shot.png").write_bytes(PNG)
    secrets = {"OPENAI_API_KEY": API_KEY}

    started = _start(
        service, "job-12", "Fix what it shows", secrets, model="gpt-5.5", images=["shot.png"]
    )

    assert started.status_code == 200, started.text
    job = _ended(service, "job-12")
    assert job["state"] == "done", job["error"]
    assert "model gpt-5.5; images 1" in job["summary"]
    assert (repository / "uploads" / "shot.png").read_bytes() == PNG


def test_cancelling_stops_codex(service: TestClient) -> None:
    secrets = {"OPENAI_API_KEY": API_KEY}
    assert _start(service, "job-8", "SLOW rewrite everything", secrets).status_code == 200
    _working(service, "job-8")

    cancelled = service.post("/coding/cancel", json={**OWNER, "job_id": "job-8"})

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "stopped"
    assert _ended(service, "job-8")["state"] == "stopped"


def test_a_refused_key_fails_the_job_at_once_saying_so(service: TestClient) -> None:
    refused = {"OPENAI_API_KEY": "sk-proj-refused-key-0123456789"}
    assert _start(service, "job-9", "Fix it", refused).status_code == 200

    job = _ended(service, "job-9", within=10)

    assert (job["state"], job["trouble"]) == ("failed", "bad_key")
    assert "401" in job["error"]


def test_an_install_that_fails_says_codex_is_not_installed(
    data_dir: Path, repository: Path, install: Install
) -> None:
    (install.package / "package-lock.json").write_text(json.dumps(_lockfile(unreachable=True)))
    with _service(data_dir, install) as service:
        assert _start(service, "job-10", "Fix it", {"OPENAI_API_KEY": API_KEY}).status_code == 200

        job = _ended(service, "job-10")

    assert (job["state"], job["trouble"]) == ("failed", "not_installed")
    assert job["commits"] == []


def _reply(service: TestClient, job_id: str, text: str, mode: str) -> Any:
    replied = service.post(
        "/coding/reply", json={**OWNER, "job_id": job_id, "text": text, "mode": mode}
    )
    assert replied.status_code == 200, replied.text
    return replied.json()


def _working(service: TestClient, job_id: str) -> None:
    deadline = time.monotonic() + 10
    while service.post("/coding/status", json={**OWNER, "job_id": job_id}).json()["state"] != (
        "working"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    time.sleep(0.5)


def test_the_release_pins_codex() -> None:
    project = TESTS.parent
    lock = json.loads((project / "codex" / "package-lock.json").read_text())
    package = json.loads((project / "codex" / "package.json").read_text())
    version = Install(project / "codex").version
    pinned = {"@openai/codex": version}

    assert package["dependencies"] == lock["packages"][""]["dependencies"] == pinned
    installed = {name: each for name, each in lock["packages"].items() if name}
    assert "node_modules/@openai/codex-linux-x64" in installed
    for each in installed.values():
        assert each["version"].startswith(version)
        assert each["integrity"].startswith("sha512-")
        assert each["license"] == "Apache-2.0"
    # That no image installs it is checked on a provisioned machine
    # (`infra/cloud-computer/conformance/codex_job.py`, `not_in_the_image`).
