#!/usr/bin/env python3
"""Root-CLI recovery budgets stay bounded within a boot and restart after a cold boot."""

import json
import os
import subprocess
import sys
from pathlib import Path

CONTROL = Path("/var/lib/cloud-computer-control")


def verify(python: str) -> None:
    """Use only a synthetic root journal, with the resume timer stopped or namespace isolated."""
    assert os.getuid() == 0 and Path("/etc/cloud-computer/conformance").is_file()
    state = CONTROL / "state.json"
    journal = CONTROL / "resume-attempts.json"
    saved = journal.read_bytes() if journal.exists() else None
    held = state.read_bytes()
    identity = json.loads(held)["operation_id"]
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    assert not Path("/run/cloud-computer-control/release-ready").exists()

    def invoke(action: str, expected: int = 0) -> dict[str, object]:
        result = subprocess.run(
            [python, "-m", "cloud_computer.resume_gate", action],
            capture_output=True,
            timeout=30,
        )
        assert result.returncode == expected, (result.returncode, result.stderr.decode())
        assert state.read_bytes() == held
        assert not Path("/run/cloud-computer-control/release-ready").exists()
        return json.loads(journal.read_text())

    def exhausted(boot_id: str | None) -> None:
        record: dict[str, object] = {
            "operation_id": identity,
            "attempts": 5,
            "failed": True,
        }
        if boot_id is not None:
            record["boot_id"] = boot_id
        journal.write_text(json.dumps(record))
        journal.chmod(0o600)

    try:
        exhausted(boot)
        invoke("begin", 2)
        invoke("begin", 2)
        exhausted("previous-kernel-boot")
        fresh = invoke("begin")
        assert fresh["boot_id"] == boot and fresh["attempts"] == 1
        assert fresh["failed"] is False
        for _ in range(4):
            invoke("failed")
            invoke("begin")
        invoke("failed")
        assert invoke("begin", 2)["attempts"] == 5
        exhausted(None)
        assert invoke("begin")["attempts"] == 1
        assert invoke("begin")["attempts"] == 2
    finally:
        if saved is None:
            journal.unlink(missing_ok=True)
        else:
            journal.write_bytes(saved)
    print("PASS: same-boot retries are bounded; cold/legacy boot budgets reset once, still held")


if __name__ == "__main__":
    verify(sys.argv[1] if len(sys.argv) > 1 else "/opt/cloud-computer/current/.venv/bin/python")
