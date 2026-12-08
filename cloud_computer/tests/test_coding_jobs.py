"""Coding jobs through the service's routes: Atlas's coding agent (a stand-in for OpenCode's
server, `tests/fake_opencode.py`) works in a repository in the home folder, and the job's receipt
says how it ended, its branch, its commits and its summary, read again after a restart."""

import hashlib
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
from cloud_computer.coding_agents import CodingSetup
from cloud_computer.contracts_coding import ModelRelay
from cloud_computer.keys import hash_of
from cloud_computer.opencode import config
from tests.conftest import KEY

STAND_IN = Path(__file__).parent / "fake_opencode.py"
OWNER = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "folder": "chats/Site"}
RELAY = {"base_url": "https://atlas.example.com/model-relay/dana/v1", "token": "job-token-" * 3}


def _service(data_dir: Path) -> TestClient:
    app = create_app(
        data_dir=data_dir,
        key_hash=hash_of(KEY),
        coding=CodingSetup(agent=STAND_IN, poll=0.05, quiet=1.0),
    )
    return TestClient(app, headers={"Authorization": f"Bearer {KEY}"})


@pytest.fixture
def repository(data_dir: Path) -> Path:
    folder = data_dir / "home" / "chats" / "Site" / "site"
    folder.mkdir(parents=True)
    _git(folder, "init", "-q", "-b", "main")
    (folder / "README.md").write_text("# Site\n")
    _git(folder, "add", "README.md")
    _git(folder, "commit", "-qm", "First")
    return folder


@pytest.fixture
def service(data_dir: Path, repository: Path) -> Iterator[TestClient]:
    os.chmod(STAND_IN, 0o755)
    with _service(data_dir) as client:
        yield client


def _git(folder: Path, *arguments: str) -> str:
    named = {
        "GIT_AUTHOR_NAME": "Dana",
        "GIT_AUTHOR_EMAIL": "dana@example.com",
        "GIT_COMMITTER_NAME": "Dana",
        "GIT_COMMITTER_EMAIL": "dana@example.com",
    }
    return subprocess.run(
        ["git", *arguments],
        cwd=folder,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **named},
    ).stdout


def _start(service: TestClient, job_id: str, prompt: str) -> Any:
    return service.post(
        "/coding/start",
        json={
            **OWNER,
            "job_id": job_id,
            "directory": "site",
            "prompt": prompt,
            "brief": "Commit your work to atlas/" + job_id + ".",
            "work_branch": "atlas/" + job_id,
            "model_relay": RELAY,
        },
    )


def _ended(service: TestClient, job_id: str, owner: dict[str, str] = OWNER) -> dict[str, Any]:
    deadline = time.monotonic() + 20
    while True:
        job = service.post("/coding/status", json={**owner, "job_id": job_id})
        assert job.status_code == 200, job.text
        if job.json()["state"] not in ("starting", "working") or time.monotonic() > deadline:
            return job.json()
        time.sleep(0.05)


def test_a_job_comes_back_with_its_branch_commits_and_summary(
    service: TestClient, repository: Path, data_dir: Path
) -> None:
    started = _start(service, "job-1", "Fix the login bug")

    assert started.status_code == 200, started.text
    assert started.json()["state"] == "starting"
    job = _ended(service, "job-1")
    assert job["state"] == "done", job["error"]
    assert job["branch"] == "atlas/job-1"
    assert [commit["subject"] for commit in job["commits"]] == ["Fix the login bug"]
    assert job["commits"][0]["sha"] == _git(repository, "rev-parse", "HEAD").strip()
    assert "Relay https://atlas.example.com/model-relay/dana/v1; token yes;" in job["summary"]
    assert "agent atlas;" in job["summary"]
    assert (
        'told "You are Atlas\'s coding agent.\\n\\nCommit your work to atlas/job-1."'
        in (job["summary"])
    )
    assert job["ended_at"] is not None
    with _service(data_dir) as restarted:
        assert restarted.post("/coding/status", json={**OWNER, "job_id": "job-1"}).json() == job


def test_no_prompt_of_opencode_s_own_reaches_the_model() -> None:
    relay = ModelRelay(base_url="https://atlas.example.com/model-relay/dana/v1", token="t" * 32)
    agents = config(relay, "Commit your work.")["agents"]

    assert config(relay, "Commit your work.")["default_agent"] == "atlas"
    assert agents["atlas"]["system"] == "You are Atlas's coding agent.\n\nCommit your work."
    for name in ("general", "explore"):
        assert agents[name]["system"].startswith("You are a helper of Atlas's coding agent"), name


def test_opencode_s_built_in_skills_that_work_outside_the_job_are_turned_off() -> None:
    relay = ModelRelay(base_url="https://atlas.example.com/model-relay/dana/v1", token="t" * 32)

    # `report` files an issue on OpenCode's GitHub with gh; OpenCode offers it by default.
    assert config(relay, "")["policies"] == [
        {"action": "skill.use", "resource": skill, "effect": "deny"}
        for skill in ("report", "opencode", "browser")
    ]


def test_a_job_gives_the_coding_agent_its_coding_skills(service: TestClient) -> None:
    assert _start(service, "job-7", "Fix the login bug").status_code == 200

    job = _ended(service, "job-7")

    assert "skills /opt/cloud-computer/current/coding_agent/skills;" in job["summary"]


def test_the_transcript_says_what_the_coding_agent_did(service: TestClient) -> None:
    assert _start(service, "job-2", "Add a footer").status_code == 200
    _ended(service, "job-2")

    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-2"})

    assert transcript.status_code == 200, transcript.text
    entries = transcript.json()["entries"]
    assert [entry["role"] for entry in entries] == ["user", "assistant"]
    assert entries[0]["text"] == "Add a footer"
    assert entries[1]["tools"][0]["tool"] == "shell"
    assert entries[1]["tools"][0]["title"] == (
        "cd . && echo done > change-1.txt && git add change-1.txt && git commit -qm 'Add a footer'"
    )
    assert entries[1]["text"].startswith("Committed")


def test_the_coding_agents_temporary_files_live_in_the_jobs_own_folder(
    service: TestClient,
) -> None:
    """OpenCode tells its model to prefer `$TMPDIR/opencode` over /tmp."""
    assert _start(service, "job-tmp", "Add a footer").status_code == 200
    job = _ended(service, "job-tmp")

    assert job["state"] == "done", job["error"]
    assert "/coding-jobs/job-tmp.tmp (made)." in job["summary"]


def test_cancelling_stops_the_job(service: TestClient) -> None:
    assert _start(service, "job-3", "SLOW rewrite everything").status_code == 200
    deadline = time.monotonic() + 20
    while service.post("/coding/status", json={**OWNER, "job_id": "job-3"}).json()["state"] != (
        "working"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)

    cancelled = service.post("/coding/cancel", json={**OWNER, "job_id": "job-3"})

    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "stopped"
    time.sleep(0.3)
    assert _ended(service, "job-3")["state"] == "stopped"


def test_a_reply_after_the_end_carries_on_the_same_job(
    service: TestClient, repository: Path
) -> None:
    assert _start(service, "job-4", "Fix the header").status_code == 200
    assert _ended(service, "job-4")["state"] == "done"

    replied = service.post(
        "/coding/reply",
        json={**OWNER, "job_id": "job-4", "text": "Also fix the footer", "model_relay": RELAY},
    )

    assert replied.status_code == 200, replied.text
    job = _ended(service, "job-4")
    assert job["state"] == "done"
    assert [commit["subject"] for commit in job["commits"]] == [
        "Fix the header",
        "Also fix the footer",
    ]
    transcript = service.post("/coding/transcript", json={**OWNER, "job_id": "job-4"}).json()
    assert [entry["role"] for entry in transcript["entries"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]


def test_a_done_job_keeps_its_work_branch_as_a_bundle_for_the_engine_to_push(
    service: TestClient, repository: Path, data_dir: Path
) -> None:
    start = _git(repository, "rev-parse", "HEAD").strip()
    assert _start(service, "job-8", "Fix the login bug").status_code == 200

    job = _ended(service, "job-8")

    work = job["work"]
    assert work["path"] == "~/coding-jobs/job-8.work.bundle"
    assert work["tip"] == _git(repository, "rev-parse", "atlas/job-8").strip()
    asked = {"task_id": OWNER["task_id"], "folder": OWNER["folder"], "path": work["path"]}
    read = service.post("/files/read", json={**asked, "expected_digest": work["digest"]})
    assert read.status_code == 200, read.text
    assert hashlib.sha256(read.content).hexdigest() == work["digest"]
    bundle = data_dir / "home" / "coding-jobs" / "job-8.work.bundle"
    assert bundle.read_bytes() == read.content
    assert _git(repository, "bundle", "list-heads", str(bundle)).split() == [
        work["tip"],
        "refs/heads/atlas/job-8",
    ]
    assert start in _git(repository, "bundle", "verify", str(bundle))


def test_the_screenshots_its_summary_names_come_back_with_the_job(
    service: TestClient, repository: Path
) -> None:
    (repository / "atlas-artifacts").mkdir()
    (repository / "atlas-artifacts" / "unnamed.png").write_bytes(b"\x89PNG old")
    assert _start(service, "job-15", "Fix the header\nSHOT header.png").status_code == 200

    job = _ended(service, "job-15")

    assert job["state"] == "done", job["error"]
    shot = (repository / "atlas-artifacts" / "header.png").read_bytes()
    assert job["artifacts"] == [
        {
            "path": "~/chats/Site/site/atlas-artifacts/header.png",
            "digest": hashlib.sha256(shot).hexdigest(),
            "kind": "image",
            "bytes": len(shot),
        }
    ]
    assert job["changes"] == {"added": 1, "removed": 0, "files": 1}
    [kept] = job["artifacts"]
    asked = {"task_id": OWNER["task_id"], "folder": OWNER["folder"], "path": kept["path"]}
    read = service.post("/files/read", json={**asked, "expected_digest": kept["digest"]})
    assert read.status_code == 200, read.text
    assert read.content == shot
    ignored = _git(repository, "check-ignore", "atlas-artifacts/header.png").strip()
    assert ignored == "atlas-artifacts/header.png"


def test_the_screenshots_earlier_turns_named_stay_with_the_job_once_each_until_they_are_gone(
    service: TestClient, repository: Path
) -> None:
    (repository / "atlas-artifacts").mkdir()
    (repository / "atlas-artifacts" / "unnamed.png").write_bytes(b"\x89PNG old")

    def turn(text: str) -> list[str]:
        follow_up = {**OWNER, "job_id": "job-15", "text": text, "model_relay": RELAY}
        assert service.post("/coding/reply", json=follow_up).status_code == 200
        return shots(_ended(service, "job-15"))

    def shots(job: dict[str, Any]) -> list[str]:
        assert job["state"] == "done", job["error"]
        return [each["path"].rsplit("/", 1)[-1] for each in job["artifacts"]]

    assert _start(service, "job-15", "Fix the header\nSHOT header.png").status_code == 200
    first = shots(_ended(service, "job-15"))
    second = turn("Fix the footer\nSHOT footer.png")
    third = turn("Fix the header again\nSHOT header.png")
    (repository / "atlas-artifacts" / "footer.png").unlink()
    fourth = turn("Tidy up")

    assert first == ["header.png"]
    assert second == ["header.png", "footer.png"]
    assert third == ["footer.png", "header.png"]
    assert fourth == ["header.png"]


def test_a_job_keeps_the_twelve_newest_pictures_its_summary_names_in_the_order_they_were_saved(
    service: TestClient, repository: Path
) -> None:
    folder = repository / "atlas-artifacts"
    folder.mkdir()
    names = [f"shot-{letter}.png" for letter in "abcdefghijklm"]
    for older, name in enumerate(names):
        (folder / name).write_bytes(b"\x89PNG shot")
        saved = (1_000_000 - older) * 1_000_000_000
        os.utime(folder / name, ns=(saved, saved))

    assert _start(service, "job-22", "Show them\nSAY " + " ".join(names)).status_code == 200
    job = _ended(service, "job-22")

    assert job["state"] == "done", job["error"]
    assert [each["path"].rsplit("/", 1)[-1] for each in job["artifacts"]] == [
        f"shot-{letter}.png" for letter in "lkjihgfedcba"
    ]


@pytest.mark.parametrize("lease", ["held", "lapsed", "stopped", "later"])
def test_a_jobs_work_and_artifacts_are_read_by_its_owner_whatever_its_tasks_lease(
    service: TestClient, repository: Path, lease: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    (repository / "atlas-artifacts").mkdir()
    assert _start(service, "job-16", "Fix the header\nSHOT header.png").status_code == 200
    job = _ended(service, "job-16")
    assert job["state"] == "done", job["error"]
    task = {"session_id": "chat-1", "trigger": "chat", "task_id": "task-1", "epoch": 1}
    assert service.post("/tasks/claim", json=task).status_code == 200
    if lease == "lapsed":
        later = time.time() + 3600
        monkeypatch.setattr("cloud_computer.leases.time.time", lambda: later)
    elif lease == "stopped":
        assert service.post("/tasks/stop", json=task).status_code == 200
    elif lease == "later":
        task["epoch"] = 2

    for kept in (job["work"], *job["artifacts"]):
        asked = {**OWNER, **task, "job_id": "job-16", "path": kept["path"]}
        read = service.post("/coding/file", json={**asked, "expected_digest": kept["digest"]})

        assert read.status_code == 200, read.text
        assert hashlib.sha256(read.content).hexdigest() == kept["digest"]


def test_only_a_jobs_own_work_and_artifacts_are_read_as_its_files(
    service: TestClient, repository: Path
) -> None:
    (repository / "atlas-artifacts").mkdir()
    assert _start(service, "job-17", "Fix the header\nSHOT header.png").status_code == 200
    job = _ended(service, "job-17")
    work = {"path": job["work"]["path"], "expected_digest": job["work"]["digest"]}

    readme = (repository / "README.md").read_bytes()
    other_file = service.post(
        "/coding/file",
        json={
            **OWNER,
            "job_id": "job-17",
            "path": "~/chats/Site/site/README.md",
            "expected_digest": hashlib.sha256(readme).hexdigest(),
        },
    )
    other_task = service.post(
        "/coding/file", json={**OWNER, "task_id": "task-2", "job_id": "job-17", **work}
    )
    changed = service.post(
        "/coding/file", json={**OWNER, "job_id": "job-17", **work, "expected_digest": "0" * 64}
    )

    assert other_file.status_code == 404, other_file.text
    assert other_task.status_code == 404, other_task.text
    assert changed.status_code == 409, changed.text


def test_a_working_jobs_status_carries_its_change_counts_and_every_artifact_saved_so_far(
    service: TestClient, repository: Path
) -> None:
    (repository / "atlas-artifacts").mkdir()
    (repository / "atlas-artifacts" / "earlier.png").write_bytes(b"\x89PNG earlier")
    assert _start(service, "job-21", "Fix the header\nSHOT header.png").status_code == 200
    queued = {**OWNER, "job_id": "job-21", "text": "SLOW then tidy up", "mode": "queue"}
    assert service.post("/coding/reply", json=queued).status_code == 200

    deadline = time.monotonic() + 20
    while not (job := service.post("/coding/status", json={**OWNER, "job_id": "job-21"}).json())[
        "changes"
    ]:
        assert time.monotonic() < deadline, job
        time.sleep(0.05)

    assert job["state"] == "working"
    assert job["changes"] == {"added": 1, "removed": 0, "files": 1}
    assert [(each["path"].rsplit("/", 1)[-1], each["kind"]) for each in job["artifacts"]] == [
        ("earlier.png", "image"),
        ("header.png", "image"),
    ]
    service.post("/coding/cancel", json={**OWNER, "job_id": "job-21"})


def test_a_job_with_no_commits_on_its_work_branch_has_no_work(
    service: TestClient, repository: Path
) -> None:
    started = service.post(
        "/coding/start",
        json={
            **OWNER,
            "job_id": "job-9",
            "directory": "site",
            "prompt": "Look",
            "model_relay": RELAY,
        },
    )
    assert started.status_code == 200, started.text

    assert _ended(service, "job-9")["work"] is None


def test_a_job_belongs_to_the_task_that_started_it(service: TestClient) -> None:
    assert _start(service, "job-5", "Fix the login bug").status_code == 200

    other = service.post("/coding/status", json={**OWNER, "task_id": "task-2", "job_id": "job-5"})
    again = _start(service, "job-5", "Something else")

    assert other.status_code == 404
    assert again.status_code == 409
    _ended(service, "job-5")


def test_a_repository_outside_the_home_folder_is_refused(service: TestClient) -> None:
    refused = service.post(
        "/coding/start",
        json={
            **OWNER,
            "job_id": "job-6",
            "directory": "/etc",
            "prompt": "Look around",
            "model_relay": RELAY,
        },
    )

    assert refused.status_code == 404


def _lines(file: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in file.read_text().splitlines()]


def test_an_ended_jobs_full_transcript_is_written_to_the_home_folder(
    service: TestClient, data_dir: Path
) -> None:
    assert _start(service, "job-12", "Add a footer").status_code == 200

    job = _ended(service, "job-12")

    assert job["transcript"] == "~/coding-jobs/job-12.transcript.jsonl"
    said = _lines(data_dir / "home" / "coding-jobs" / "job-12.transcript.jsonl")
    assert [line["role"] for line in said] == ["user", "assistant"]
    assert said[0]["text"] == "Add a footer"
    [tool] = said[1]["tools"]
    assert (tool["tool"], tool["status"], tool["title"]) == (
        "shell",
        "completed",
        "Commit the change",
    )
    assert "git commit" in tool["input"]
    assert said[-1]["text"].startswith("Committed")


def test_dump_writes_a_working_jobs_transcript_so_far(service: TestClient, data_dir: Path) -> None:
    assert _start(service, "job-13", "SLOW rewrite everything").status_code == 200
    deadline = time.monotonic() + 20
    while service.post("/coding/status", json={**OWNER, "job_id": "job-13"}).json()["state"] != (
        "working"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)

    dumped = service.post("/coding/dump", json={**OWNER, "job_id": "job-13"})

    assert dumped.status_code == 200, dumped.text
    assert dumped.json()["path"] == "~/coding-jobs/job-13.transcript.jsonl"
    file = data_dir / "home" / "coding-jobs" / "job-13.transcript.jsonl"
    assert dumped.json()["bytes"] == file.stat().st_size
    assert [line["text"] for line in _lines(file)] == ["SLOW rewrite everything"]
    service.post("/coding/cancel", json={**OWNER, "job_id": "job-13"})


PNG = bytes.fromhex("89504e470d0a1a0a") + b"\0" * 64


def _attaching(job_id: str, **attached: list[str]) -> dict[str, Any]:
    return {
        **OWNER,
        "job_id": job_id,
        "directory": "site",
        "prompt": "Make the page look like the mock",
        "work_branch": "atlas/" + job_id,
        "model_relay": RELAY,
        **attached,
    }


def test_images_and_files_reach_the_coding_agent_in_its_repository(
    service: TestClient, repository: Path, data_dir: Path
) -> None:
    home = data_dir / "home"
    (home / "shots").mkdir()
    (home / "shots" / "mock.png").write_bytes(PNG)
    (home / "chats" / "Site" / "error.log").write_text("TypeError at line 3\n")

    started = service.post(
        "/coding/start",
        json=_attaching(
            "job-14", images=[str(home / "shots" / "mock.png")], files=["~/chats/Site/error.log"]
        ),
    )

    assert started.status_code == 200, started.text
    job = _ended(service, "job-14")
    assert job["state"] == "done", job["error"]
    assert (repository / "uploads" / "mock.png").read_bytes() == PNG
    assert (repository / "uploads" / "error.log").read_text() == "TypeError at line 3\n"
    assert f"file mock.png file://{repository / 'uploads' / 'mock.png'}." in job["summary"]
    [asked, _] = _lines(home / "coding-jobs" / "job-14.transcript.jsonl")
    assert "uploads/mock.png" in asked["text"]
    assert "uploads/error.log" in asked["text"]
    assert _git(repository, "check-ignore", "uploads/error.log").strip() == "uploads/error.log"


def test_a_follow_up_hands_the_coding_agent_files_too(
    service: TestClient, repository: Path, data_dir: Path
) -> None:
    assert _start(service, "job-15", "Fix the header").status_code == 200
    _ended(service, "job-15")
    (data_dir / "home" / "spec.md").write_text("# Footer\n")

    replied = service.post(
        "/coding/reply",
        json={
            **OWNER,
            "job_id": "job-15",
            "text": "Build the footer in the spec",
            "files": ["~/spec.md"],
            "model_relay": RELAY,
        },
    )

    assert replied.status_code == 200, replied.text
    _ended(service, "job-15")
    assert (repository / "uploads" / "spec.md").read_text() == "# Footer\n"
    asked = _lines(data_dir / "home" / "coding-jobs" / "job-15.transcript.jsonl")[-2]
    assert asked["text"].startswith("Build the footer in the spec")
    assert "uploads/spec.md" in asked["text"]


@pytest.mark.parametrize(
    ("named", "size", "why"),
    [
        ("files", {".env": 10}, ".env"),
        ("files", {"prod.env": 10}, ".env"),
        ("files", {"dump.sql": 25_000_001}, "25 MB"),
        ("files", {"a.log": 24_000_000, "b.log": 23_000_000}, "46 MB"),
        ("files", {"tool.bin": 10}, "binary"),
        ("images", {"notes.txt": 10}, "isn't an image"),
    ],
)
def test_an_attachment_past_the_limits_is_refused_and_nothing_starts(
    service: TestClient,
    repository: Path,
    data_dir: Path,
    named: str,
    size: dict[str, int],
    why: str,
) -> None:
    for name, length in size.items():
        content = b"\x00\x01binary" if name.endswith(".bin") else b"x"
        (data_dir / "home" / name).write_bytes((content * length)[:length])

    refused = service.post(
        "/coding/start", json=_attaching("job-16", **{named: [f"~/{name}" for name in size]})
    )

    assert refused.status_code == 400, refused.text
    assert why in refused.json()["error"]
    assert service.post("/coding/status", json={**OWNER, "job_id": "job-16"}).status_code == 404
    assert not (repository / "uploads").exists()


def _working(service: TestClient, job_id: str) -> None:
    deadline = time.monotonic() + 20
    while service.post("/coding/status", json={**OWNER, "job_id": job_id}).json()["state"] != (
        "working"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)


def _reply(service: TestClient, job_id: str, text: str, mode: str) -> None:
    replied = service.post(
        "/coding/reply", json={**OWNER, "job_id": job_id, "text": text, "mode": mode}
    )
    assert replied.status_code == 200, replied.text
    assert replied.json()["state"] == "working"


def test_a_steer_reaches_the_running_turn_which_changes_course_without_starting_again(
    service: TestClient, data_dir: Path
) -> None:
    assert _start(service, "job-17", "SLOW rewrite everything").status_code == 200
    _working(service, "job-17")

    _reply(service, "job-17", "Leave the rest, fix the header", "steer")

    job = _ended(service, "job-17")
    assert job["state"] == "done", job["error"]
    assert [commit["subject"] for commit in job["commits"]] == ["Leave the rest, fix the header"]
    said = _lines(data_dir / "home" / "coding-jobs" / "job-17.transcript.jsonl")
    assert [line["role"] for line in said] == ["user", "user", "assistant"]
    assert "error" not in said[-1]


def test_a_queued_follow_up_waits_for_the_running_reply_then_goes_on_in_the_same_turn(
    service: TestClient,
) -> None:
    assert _start(service, "job-18", "SLOW rewrite everything").status_code == 200
    _working(service, "job-18")
    _reply(service, "job-18", "Then add a footer", "queue")
    time.sleep(0.3)
    waiting = service.post("/coding/status", json={**OWNER, "job_id": "job-18"}).json()
    assert (waiting["state"], waiting["commits"]) == ("working", [])

    _reply(service, "job-18", "Leave the rest, fix the header", "steer")

    job = _ended(service, "job-18")
    assert job["state"] == "done", job["error"]
    assert [commit["subject"] for commit in job["commits"]] == [
        "Leave the rest, fix the header",
        "Then add a footer",
    ]


def test_an_interrupting_follow_up_stops_the_running_turn_and_takes_its_place(
    service: TestClient, data_dir: Path
) -> None:
    assert _start(service, "job-19", "SLOW rewrite everything").status_code == 200
    _working(service, "job-19")

    _reply(service, "job-19", "Stop that, fix the header", "interrupt")

    job = _ended(service, "job-19")
    assert job["state"] == "done", job["error"]
    assert [commit["subject"] for commit in job["commits"]] == ["Stop that, fix the header"]
    said = _lines(data_dir / "home" / "coding-jobs" / "job-19.transcript.jsonl")
    assert [line["text"] for line in said if line["role"] == "user"] == [
        "SLOW rewrite everything",
        "Stop that, fix the header",
    ]


def test_a_turn_opencode_ends_failed_ends_the_job_failed_with_its_error(
    service: TestClient,
) -> None:
    assert _start(service, "job-20", "FAIL to reach the model").status_code == 200

    job = _ended(service, "job-20")

    assert job["state"] == "failed"
    assert "ECONNREFUSED" in str(job["error"])


def test_a_later_task_of_the_chat_takes_over_an_ended_job_with_its_follow_up(
    service: TestClient,
) -> None:
    assert _start(service, "job-10", "Fix the header").status_code == 200
    assert _ended(service, "job-10")["state"] == "done"
    later = {**OWNER, "task_id": "task-2"}

    replied = service.post(
        "/coding/reply",
        json={
            **later,
            "job_id": "job-10",
            "text": "Also fix the footer",
            "model_relay": RELAY,
            "from_task_id": "task-1",
        },
    )

    assert replied.status_code == 200, replied.text
    job = _ended(service, "job-10", later)
    assert job["state"] == "done"
    assert [commit["subject"] for commit in job["commits"]] == [
        "Fix the header",
        "Also fix the footer",
    ]
    assert service.post("/coding/status", json={**OWNER, "job_id": "job-10"}).status_code == 404


def test_only_an_ended_job_of_the_same_chat_is_taken_over(service: TestClient) -> None:
    assert _start(service, "job-11", "SLOW rewrite everything").status_code == 200
    taken = {"job_id": "job-11", "text": "More", "model_relay": RELAY, "from_task_id": "task-1"}

    working = service.post("/coding/reply", json={**OWNER, **taken, "task_id": "task-2"})
    elsewhere = service.post(
        "/coding/reply", json={**OWNER, **taken, "session_id": "chat-2", "task_id": "task-2"}
    )

    assert working.status_code == 409, working.text
    assert elsewhere.status_code == 404, elsewhere.text
    service.post("/coding/cancel", json={**OWNER, "job_id": "job-11"})


def test_a_routines_next_run_takes_over_the_job_an_earlier_run_launched_naming_its_session(
    service: TestClient,
) -> None:
    assert _start(service, "job-12", "Fix the header").status_code == 200
    assert _ended(service, "job-12")["state"] == "done"
    next_run = {**OWNER, "session_id": "run-2", "task_id": "task-2"}
    taken = {"job_id": "job-12", "text": "Fix CI", "model_relay": RELAY, "from_task_id": "task-1"}

    unnamed = service.post("/coding/reply", json={**next_run, **taken})
    wrong = service.post("/coding/reply", json={**next_run, **taken, "from_session_id": "run-9"})
    named = service.post(
        "/coding/reply", json={**next_run, **taken, "from_session_id": OWNER["session_id"]}
    )

    assert (unnamed.status_code, wrong.status_code) == (404, 404)
    assert named.status_code == 200, named.text
    assert _ended(service, "job-12", next_run)["state"] == "done"
    assert service.post("/coding/status", json={**OWNER, "job_id": "job-12"}).status_code == 404


def test_opencode_config_uses_anthropic_package_for_messages_wire() -> None:
    from cloud_computer import opencode
    from cloud_computer.contracts_coding import ModelRelay

    relay = ModelRelay(
        base_url="https://atlas.example/model-relay/dana/v1",
        token="a" * 32,
        wire="messages",
    )
    configured = opencode.config(relay, "")
    assert configured["providers"][opencode.PROVIDER]["package"] == "aisdk:@ai-sdk/anthropic"


def test_opencode_ask_raises_opencode_down_on_non_json_body() -> None:
    import asyncio
    import socket

    from aiohttp import web

    from cloud_computer.opencode import OpenCode, OpenCodeDown

    async def scenario() -> None:
        async def broken(_request: web.Request) -> web.Response:
            return web.Response(text="not-json", status=200)

        app = web.Application()
        app.router.add_get("/api/session/active", broken)
        runner = web.AppRunner(app)
        await runner.setup()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
        site = web.SockSite(runner, sock)
        await site.start()
        try:
            with pytest.raises(OpenCodeDown):
                await OpenCode(port, "secret", "/tmp").settled("ses-1")
        finally:
            await runner.cleanup()

    asyncio.run(scenario())


def test_starting_an_own_agent_with_an_atlas_job_id_is_refused_without_shadowing(
    service: TestClient,
) -> None:
    assert _start(service, "job-collide", "Fix the header").status_code == 200
    assert _ended(service, "job-collide")["state"] == "done"

    duplicate = service.post(
        "/coding/start",
        json={
            **OWNER,
            "job_id": "job-collide",
            "agent": "claude_code",
            "directory": "site",
            "prompt": "Shadow the atlas job",
            "work_branch": "atlas/job-collide",
            "secrets": {"ANTHROPIC_API_KEY": "sk-ant-test-key"},
        },
    )

    assert duplicate.status_code == 409, duplicate.text
    status = service.post("/coding/status", json={**OWNER, "job_id": "job-collide"})
    assert status.status_code == 200 and status.json()["state"] == "done"
