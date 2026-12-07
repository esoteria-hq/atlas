"""Disposable Linux acceptance of the real cgroup fence; never run on a user's computer."""

import argparse
import hashlib
import json
import os
import secrets
import signal
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

from hours import give_back_this_months_hours
from run import ask, task_display, wait_for_service

PYTHON = "/opt/cloud-computer/current/.venv/bin/python"
CONTROL = "/run/cloud-computer-control/control.sock"
IDENTITY = secrets.token_hex(16)
OWNER = {
    "session_id": "hibernate-check",
    "task_id": "hibernate-check-" + secrets.token_hex(8),
    "epoch": 1,
    "trigger": "chat",
}


def control(operation: str, groups: list[str]) -> dict[str, Any]:
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(15)
        connection.connect(CONTROL)
        connection.sendall(
            json.dumps(
                {"operation": operation, "operation_id": IDENTITY, "groups": groups}
            ).encode()
            + b"\n"
        )
        return json.loads(connection.makefile("rb").readline())


def run(*arguments: str) -> None:
    subprocess.run(arguments, check=True, timeout=60)


def unsaved_editor(key: str) -> tuple[Path, dict[str, str]]:
    ask("/tasks/claim", OWNER, key, expect=200)
    ask("/computer/open", {**OWNER, "app": "editor", "path": "work/untitled.txt"}, key, expect=200)
    root, environment = task_display(str(OWNER["task_id"]))
    window = (
        subprocess.check_output(
            ["xdotool", "search", "--sync", "--class", "mousepad"],
            env=environment,
            timeout=20,
        )
        .splitlines()[0]
        .decode()
    )
    subprocess.run(["xdotool", "windowactivate", "--sync", window], env=environment, check=True)
    subprocess.run(
        ["xdotool", "type", "Retained unsaved editor buffer"], env=environment, check=True
    )
    file = root.parent / "work/untitled.txt"
    assert not file.exists(), "Fixture must still be unsaved before the fence"
    return file, environment


def reconcile(key: str, identity: str, tasks: list[dict[str, object]]) -> dict[str, Any]:
    release = Path("/opt/cloud-computer/current/RELEASE")
    marker = {
        "release": release.read_text().strip() if release.exists() else "development",
        "suspend_offset": time.clock_gettime(7) - time.monotonic(),
    }
    Path("/run/cloud-computer-control/release-ready").write_text(json.dumps(marker))
    assert ask("/machine/resume", {}, key, expect=200)[1]["phase"] == "reconciling"
    reconciled = {"operation_id": identity, "tasks": tasks}
    restored = ask("/machine/reconcile", reconciled, key, expect=200)[1]
    assert restored["phase"] == "awake", restored
    return restored


def expire_editor_receipt() -> str:
    identity = f"ui:{OWNER['task_id']}:editor:work/untitled.txt"
    receipt = Path("/data/commands") / (hashlib.sha256(identity.encode()).hexdigest() + ".json")
    record = json.loads(receipt.read_text())
    record["deadline"] = 1
    receipt.write_text(json.dumps(record))
    return identity


def verify_shell_deadline(key: str, work: Path) -> None:
    identity = "ui:untrusted-prefix:" + secrets.token_hex(8)
    request = {**OWNER, "command_id": identity}
    started = {**request, "command": "touch deadline-started; sleep 30"}
    ask("/terminal/start", started, key, expect=200)
    deadline = time.monotonic() + 10
    while not (work / "deadline-started").exists():
        assert time.monotonic() < deadline
        time.sleep(0.1)
    receipt = Path("/data/commands") / (hashlib.sha256(identity.encode()).hexdigest() + ".json")
    record = json.loads(receipt.read_text())
    record["deadline"] = 1
    receipt.write_text(json.dumps(record))
    script = (
        "import socket; s=socket.socket(socket.AF_UNIX); "
        "s.connect('/run/cloud-computer-terminal/terminal.sock'); "
        's.sendall(b\'{"op":"recover"}\\n\'); '
        "assert s.makefile('rb').readline().strip()==b'{}'"
    )
    run("runuser", "-u", "cc-browser", "--", "python3", "-c", script)
    command = ask("/terminal/status", request, key, expect=200)[1]
    assert command["timed_out"] is True, command


def verify(key: str) -> None:
    assert Path("/etc/cloud-computer/conformance").is_file(), "Requires a disposable test machine"
    assert os.getuid() == 0
    run("systemctl", "stop", "cloud-computer", "cloud-computer-terminal")
    Path("/opt/cloud-computer/hibernation").touch()
    give_back_this_months_hours()
    run("systemctl", "start", "cloud-computer-control", "cloud-computer-terminal", "cloud-computer")
    wait_for_service(key)
    ask("/tasks/claim", OWNER, key, expect=200)
    ask("/browser/navigate", {**OWNER, "url": "https://example.com"}, key, expect=200)
    ask("/browser/release", OWNER, key, expect=200)
    editor_file, editor_environment = unsaved_editor(key)
    editor_command = expire_editor_receipt()
    group = hashlib.sha256(str(OWNER["task_id"]).encode()).hexdigest()
    counter = Path("/data/home") / f".{OWNER['task_id']}-counter"
    process = subprocess.Popen(
        [
            "runuser",
            "-u",
            "cc-terminal",
            "--",
            PYTHON,
            "-m",
            "cloud_computer.workload_launch",
            group,
            "/bin/sh",
            "-c",
            f"while :; do date +%s%N > {counter}; sleep .1; done",
        ],
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 15
        while not counter.exists():
            assert time.monotonic() < deadline
            time.sleep(0.1)
        deadline = time.monotonic() + 15
        while True:
            hibernate = {"mode": "hibernate", "operation_id": IDENTITY, "idle_for": 0}
            prepared = ask("/machine/prepare-sleep", hibernate, key, expect=200)[1]
            if prepared["prepared"]:
                break
            assert time.monotonic() < deadline, "The test editor never drained for hibernation"
            time.sleep(0.1)
        before = counter.read_text()
        time.sleep(0.5)
        assert counter.read_text() == before, "Untrusted workload ran behind the sleep fence"
        ask("/browser/snapshot", OWNER, key, expect=503)
        reconcile(key, IDENTITY, [{"task_id": OWNER["task_id"], "epoch": 1, "state": "retained"}])
        ask("/tasks/claim", OWNER, key, expect=200)
        asked = {**OWNER, "command_id": editor_command}
        editor = ask("/terminal/status", asked, key, expect=200)[1]
        assert editor["status"] == "running", "A retained native app was expired as a shell command"
        time.sleep(0.5)
        assert counter.read_text() != before, "Reconciled workload did not thaw"
        subprocess.run(["xdotool", "key", "ctrl+s"], env=editor_environment, check=True)
        deadline = time.monotonic() + 10
        while not editor_file.exists():
            assert time.monotonic() < deadline
            time.sleep(0.1)
        assert editor_file.read_text().strip() == "Retained unsaved editor buffer"
        verify_shell_deadline(key, editor_file.parent)
        ask("/tasks/claim", OWNER, key, expect=200)
        ask("/browser/snapshot", OWNER, key, expect=200)
        ask("/browser/release", OWNER, key, expect=200)
        deadline = time.monotonic() + 15
        while float(str(ask("/activity", None, key)[1]["idle_for"])) <= 0:
            assert time.monotonic() < deadline, "Cancelled GUI stayed busy"
            time.sleep(0.1)
    finally:
        control("kill", [group])
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=15)
        counter.unlink(missing_ok=True)
    print("PASS: kernel fence, retained Chrome/editor buffer, held recovery and safe thaw")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True)
    verify(parser.parse_args().key)
