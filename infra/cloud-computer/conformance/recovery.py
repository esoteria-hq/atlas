"""Disposable installed-Linux acceptance of cold restore, guard crash and bounded recovery."""

import argparse
import grp
import hashlib
import json
import os
import pwd
import secrets
import subprocess
import time
from pathlib import Path
from typing import cast

from hibernation import CONTROL as CONTROL_SOCKET
from hibernation import reconcile
from resume_attempts import verify as verify_attempts
from run import ask

PYTHON = "/opt/cloud-computer/current/.venv/bin/python"
DATA = Path("/data")
CONTROL = Path("/var/lib/cloud-computer-control")


def run(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(arguments, check=check, capture_output=True, timeout=90)


def wait_held_service(key: str) -> None:
    deadline = time.monotonic() + 60
    while True:
        try:
            if ask("/activity", None, key)[0] == 200:
                return
        except OSError:
            pass
        assert time.monotonic() < deadline, "The held service did not start"
        time.sleep(0.1)


def restore_disk(key: str) -> None:
    retained, removed = (
        "restore-kept-" + secrets.token_hex(4),
        "restore-removed-" + secrets.token_hex(4),
    )
    owner = {"session_id": "restore", "trigger": "chat", "task_id": retained, "epoch": 1}
    for task_id in (retained, removed):
        task = {**owner, "task_id": task_id}
        ask("/tasks/claim", task, key, expect=200)
        written = {**task, "path": "work/saved.txt", "content": task_id}
        ask("/files/write", written, key, expect=200)
    run("systemctl", "stop", "cloud-computer", "cloud-computer-terminal", "cloud-computer-control")
    owners = {"browser": 52001, "terminal": 52002, "shared": 52003}
    saved = DATA / "tasks" / hashlib.sha256(retained.encode()).hexdigest() / "work/saved.txt"
    os.chown(DATA / "browser-profile", owners["browser"], owners["shared"])
    os.chown(DATA / "work", owners["terminal"], owners["shared"])
    os.chown(saved, owners["terminal"], owners["shared"])
    (CONTROL / "source-owners.json").write_text(json.dumps(owners))
    task: dict[str, object] = {
        "task_id": retained,
        "epoch": 2,
        "state": "retained",
    }
    identity = secrets.token_hex(16)
    plan: dict[str, object] = {"operation_id": identity, "tasks": [task]}
    file = Path("/tmp/conformance-restore-plan.json")
    file.write_text(json.dumps(plan))
    assert (DATA / "tasks").is_symlink(), "Exercise the existing bounded storage layout"
    # A command may leave a link in the CLI logins; it never stops a restore, nor is followed.
    planted = DATA / "cli-logins" / "planted-link"
    planted.unlink(missing_ok=True)
    planted.symlink_to("/etc/shadow")
    os.chown(planted, owners["terminal"], owners["terminal"], follow_symlinks=False)
    for _ in range(2):
        result = run(PYTHON, "-m", "cloud_computer.restore_data", str(file), check=False)
        assert result.returncode == 0, result.stderr.decode()
    removed_folder = DATA / "tasks" / hashlib.sha256(removed.encode()).hexdigest()
    assert not removed_folder.exists(), "Historical deleted task data returned"
    assert planted.is_symlink() and Path("/etc/shadow").stat().st_uid == 0
    planted.unlink()
    run("systemctl", "start", "cloud-computer-control", "cloud-computer-terminal", "cloud-computer")
    wait_held_service(key)
    ask("/tasks/claim", {**owner, "epoch": 2}, key, expect=503)
    reconcile(key, identity, [task])
    ask("/tasks/claim", owner, key, expect=409)
    owner["epoch"] = 2
    ask("/tasks/claim", owner, key, expect=200)
    lines = ask("/files/lines", {**owner, "path": "work/saved.txt"}, key, expect=200)[1]["lines"]
    assert lines == [retained], lines
    ask("/tasks/claim", {**owner, "task_id": removed, "epoch": 3}, key, expect=409)
    assert saved.stat().st_uid == pwd.getpwnam("cc-terminal").pw_uid
    assert saved.stat().st_gid == grp.getgrnam("cc-shared").gr_gid
    assert (DATA / "browser-profile").stat().st_uid == pwd.getpwnam("cc-browser").pw_uid
    print(
        "PASS: bounded-storage cold restore, current epochs, deletion, UID/GID migration and retry,"
        " a link a command left in the CLI logins neither stopping it nor followed"
    )


def crash_guard(key: str) -> None:
    task_id = "guard-crash-" + secrets.token_hex(4)
    owner = {"session_id": "crash", "trigger": "chat", "task_id": task_id, "epoch": 1}
    ask("/tasks/claim", owner, key, expect=200)
    ask("/browser/navigate", {**owner, "url": "https://example.com"}, key, expect=200)
    ask("/browser/release", owner, key, expect=200)
    group = hashlib.sha256(task_id.encode()).hexdigest()
    root = Path("/sys/fs/cgroup") / (
        "atlas-cloud-workloads-" + Path("/etc/machine-id").read_text().strip()
    )
    assert "populated 1" in (root / group / "cgroup.events").read_text()
    run("systemctl", "kill", "--kill-who=main", "--signal=KILL", "cloud-computer")
    wait_held_service(key)
    assert "populated 0" in (root / group / "cgroup.events").read_text(), "Orphan Chrome survived"
    recovery = ask("/machine/recovery", None, key, expect=200)[1]
    assert recovery["phase"] == "prepared", recovery
    ask("/tasks/claim", owner, key, expect=503)
    for _ in range(5):
        run(PYTHON, "-m", "cloud_computer.resume_gate", "begin")
        run(PYTHON, "-m", "cloud_computer.resume_gate", "failed")
    assert run(PYTHON, "-m", "cloud_computer.resume_gate", "begin", check=False).returncode == 2
    assert ask("/machine/resume", {}, key, expect=200)[1]["phase"] == "failed"
    verify_attempts(PYTHON)
    ask("/tasks/claim", owner, key, expect=503)
    run(PYTHON, "-m", "cloud_computer.resume_gate", "retry")
    tasks: list[dict[str, object]] = [
        {
            "task_id": identity,
            "epoch": 1 if identity == task_id else 100,
            "state": "retained" if identity == task_id else "deleted",
        }
        for identity in cast(list[str], recovery["task_ids"])
    ]
    restored = reconcile(key, str(recovery["operation_id"]), tasks)
    assert restored["restore"] == "cold"
    ask("/tasks/claim", owner, key, expect=200)
    ask("/browser/snapshot", owner, key, expect=200)
    print("PASS: guard crash kills orphans, holds authority and bounds failed wake attempts")


def crash_runner() -> None:
    identity = secrets.token_hex(32)
    file = DATA / "work" / ("runner-crash-" + identity)
    process = subprocess.Popen(
        [
            "runuser",
            "-u",
            "cc-terminal",
            "--",
            PYTHON,
            "-m",
            "cloud_computer.workload_launch",
            identity,
            "/bin/sh",
            "-c",
            f"while :; do date +%s%N > {file}; sleep .1; done",
        ]
    )
    try:
        deadline = time.monotonic() + 15
        while not file.exists():
            assert time.monotonic() < deadline
            time.sleep(0.1)
        before = run(
            "systemctl", "show", "--value", "-p", "MainPID", "cloud-computer-terminal"
        ).stdout
        run("systemctl", "kill", "--kill-who=main", "--signal=KILL", "cloud-computer-terminal")
        while True:
            after = run(
                "systemctl", "show", "--value", "-p", "MainPID", "cloud-computer-terminal"
            ).stdout
            if after.strip() not in {b"0", before.strip()}:
                break
            assert time.monotonic() < deadline
            time.sleep(0.1)
        marker = file.read_text()
        time.sleep(0.3)
        assert file.read_text() == marker, "An orphan terminal writer survived its executor restart"
    finally:
        import socket

        with socket.socket(socket.AF_UNIX) as peer:
            peer.connect(CONTROL_SOCKET)
            peer.sendall(
                json.dumps(
                    {
                        "operation": "kill",
                        "operation_id": secrets.token_hex(16),
                        "groups": [identity],
                    }
                ).encode()
                + b"\n"
            )
            peer.makefile("rb").readline()
        process.wait(timeout=10)
    print("PASS: terminal-only crash drains orphan writers before the new runner generation")


def verify(key: str) -> None:
    assert Path("/etc/cloud-computer/conformance").is_file(), "Disposable synthetic machine only"
    assert os.getuid() == 0
    restore_disk(key)
    run("systemctl", "stop", "cloud-computer-resume.timer", "cloud-computer-resume.service")
    try:
        crash_guard(key)
    finally:
        run("systemctl", "start", "cloud-computer-resume.timer")
    crash_runner()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True)
    verify(parser.parse_args().key)
