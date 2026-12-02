"""Disposable Linux boot regression: mount bounded profile data before resolving its links."""

import argparse
import os
import secrets
import subprocess
from pathlib import Path

from run import ask, wait_for_service


def run(*arguments: str) -> None:
    subprocess.run(arguments, check=True, timeout=90)


def verify(key: str) -> None:
    assert os.getuid() == 0 and Path("/etc/cloud-computer/conformance").is_file()
    assert not Path("/opt/cloud-computer/hibernation").exists(), "Run before hibernation checks"
    name = "boot-" + secrets.token_hex(8)
    Path("/data/task-leases/ceiling-month").unlink(missing_ok=True)
    owner = {
        "session_id": name,
        "trigger": "chat",
        "task_id": name,
        "epoch": 1,
    }
    ask("/tasks/claim", owner, key, expect=200)
    files = {**owner, "folder": f"chats/{name}"}
    written = {**files, "path": "kept.txt", "content": "Saved before a cold boot"}
    ask("/files/write", written, key, expect=200)
    file = Path("/data/home/chats") / name / "kept.txt"
    assert file.read_text() == "Saved before a cold boot"
    run(
        "systemctl",
        "stop",
        "cloud-computer",
        "cloud-computer-terminal",
        "cloud-computer-control",
        "cloud-computer-release",
        "cloud-computer-data",
    )
    run("umount", "/data/projects")
    # The tasks' folders (their browsers) live on the bounded disk, reached through a link.
    assert Path("/data/tasks").is_symlink() and not Path("/data/tasks").exists()
    run(
        "systemctl",
        "start",
        "cloud-computer-data",
        "cloud-computer-release",
        "cloud-computer-terminal",
        "cloud-computer",
    )
    wait_for_service(key)
    assert Path("/data/tasks").is_dir(), "The bounded disk's link didn't resolve after boot"
    assert ask("/files/lines", {**files, "path": "kept.txt"}, key, expect=200)[1]["lines"] == [
        "Saved before a cold boot"
    ]
    ask("/tasks/delete", owner, key, expect=200)
    # A deleted chat's files stay in the home folder; this check's own go with it.
    file.unlink()
    file.parent.rmdir()
    print(
        "PASS: cold boot mounts bounded profile data before permissions and preserves saved files"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", required=True)
    verify(parser.parse_args().key)
