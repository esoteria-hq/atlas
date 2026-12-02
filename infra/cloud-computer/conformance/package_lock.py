"""Verify release installation waits for a real package lock on a disposable stopped guest."""

import argparse
import fcntl
import json
import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path


def verify(provision: Path, source: Path) -> dict[str, object]:
    """Run the public update command under a held dpkg lock; never remove package lock files."""
    if os.geteuid() != 0 or not Path("/etc/cloud-computer/conformance").is_file():
        raise RuntimeError("Requires a root-owned disposable conformance guest")
    for unit in ("cloud-computer", "cloud-computer-terminal"):
        if subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0:
            raise RuntimeError("Stop the service and runner before this installation check")
    started = time.monotonic()
    with (
        Path("/var/lib/dpkg/lock-frontend").open("r+") as lock,
        tempfile.TemporaryFile(mode="w+") as output,
    ):
        fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        process = subprocess.Popen(
            ["bash", str(provision.resolve()), "update", str(source.resolve())],
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        waited = False
        try:
            deadline = time.monotonic() + 90
            while process.poll() is None and time.monotonic() < deadline:
                if b"Waiting for cache lock" in os.pread(output.fileno(), 8 * 1024**2, 0):
                    waited = True
                    break
                time.sleep(0.1)
            fcntl.lockf(lock, fcntl.LOCK_UN)
            status = process.wait(timeout=480)
            transcript = os.pread(output.fileno(), 8 * 1024**2, 0).decode(errors="replace")
            if not waited or status != 0:
                raise AssertionError(f"update waited={waited}, exit={status}\n{transcript[-4000:]}")
            return {
                "wait_observed": waited,
                "exit": status,
                "seconds": round(time.monotonic() - started, 3),
            }
        finally:
            fcntl.lockf(lock, fcntl.LOCK_UN)
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=10)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provision", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    arguments = parser.parse_args()
    print(json.dumps(verify(arguments.provision, arguments.source)))


if __name__ == "__main__":
    main()
