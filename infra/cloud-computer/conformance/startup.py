"""A fresh shared temporary root cannot let root pre-start imports strand the HTTP guard."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from run import wait_for_service


def run(*arguments: str) -> None:
    subprocess.run(arguments, check=True, timeout=90)


def verify(key: str) -> None:
    assert os.getuid() == 0 and Path("/etc/cloud-computer/conformance").is_file()
    temporary = Path(tempfile.mkdtemp(prefix="atlas-guard-startup-", dir="/var/tmp"))
    temporary.chmod(0o1777)
    folder = Path("/etc/systemd/system/cloud-computer.service.d")
    folder.mkdir(exist_ok=True)
    override = folder / (temporary.name + ".conf")
    try:
        override.write_text(f"[Service]\nEnvironment=TMPDIR={temporary}\n")
        run("systemctl", "daemon-reload")
        run("systemctl", "restart", "cloud-computer")
        wait_for_service(key)
        print("PASS: root pre-start and guard start with a fresh shared temporary root")
    finally:
        override.unlink(missing_ok=True)
        run("systemctl", "daemon-reload")
        run("systemctl", "restart", "cloud-computer")
        wait_for_service(key)
        shutil.rmtree(temporary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--key")
    parser.add_argument("--key-stdin", action="store_true")
    arguments = parser.parse_args()
    secret = sys.stdin.read().strip() if arguments.key_stdin else arguments.key
    assert secret
    verify(secret)
