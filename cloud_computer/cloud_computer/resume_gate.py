"""Root's bounded, durable required-release recovery attempts and trusted wall clock check."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from cloud_computer.machine_recovery import Recovery
from cloud_computer.workload_keeper import verified_release

JOURNAL = Path("/var/lib/cloud-computer-control/resume-attempts.json")
STATE = JOURNAL.with_name("state.json")


def update(action: str) -> None:
    """Root-only hook journal: five attempts per operation per boot, then held until --retry.

    The successful attempt clears failure; changed operations receive a fresh budget.
    """
    if os.getuid() != 0:
        raise PermissionError("Only root checks resume readiness")
    identity = json.loads(STATE.read_text())["operation_id"]
    record: dict[str, Any] = json.loads(JOURNAL.read_text()) if JOURNAL.is_file() else {}
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if record.get("operation_id") != identity or record.get("boot_id") != boot or action == "retry":
        record = {"operation_id": identity, "boot_id": boot, "attempts": 0, "failed": False}
    if action == "begin":
        if (
            record.get("complete")
            and verified_release()
            == Path("/opt/cloud-computer/current/RELEASE").read_text().strip()
        ):
            raise SystemExit(2)
        if record["attempts"] >= 5:
            record["failed"] = True
            Recovery.write_state(JOURNAL, json.dumps(record))
            raise SystemExit(2)
        record["attempts"] += 1
        record["complete"] = False
    elif action == "failed":
        record["failed"] = record["attempts"] >= 5
    elif action == "complete":
        record["failed"] = False
        record["complete"] = True
    elif action != "retry":
        raise ValueError("Unknown recovery journal action")
    Recovery.write_state(JOURNAL, json.dumps(record))


def synchronize_time() -> None:
    """Hold production recovery unless the image's AWS Time Sync chrony source converges."""
    if Path("/etc/cloud-computer/conformance").is_file():
        return
    for command in (
        ["chronyc", "online"],
        ["chronyc", "makestep", "0.1", "1"],
        ["chronyc", "burst", "1/2"],
        ["chronyc", "waitsync", "20", "0.1", "0", "2"],
    ):
        subprocess.run(command, check=True, timeout=45, capture_output=True)


if __name__ == "__main__":
    synchronize_time() if sys.argv[1] == "time" else update(sys.argv[1])
