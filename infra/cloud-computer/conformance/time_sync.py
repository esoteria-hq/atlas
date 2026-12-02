"""Root CLI conformance: a resumed clock needs fresh measurements and fails closed without them."""

import argparse
import os
import subprocess
import tempfile
from pathlib import Path

CHRONYC = """#!/usr/bin/python3
import json, sys
from pathlib import Path
folder = Path(__file__).parent
file = folder / "clock.json"
state = json.loads(file.read_text())
command, *arguments = sys.argv[1:]
if command == "online":
    state["online"] = True
elif command == "makestep" and len(arguments) == 2:
    state["armed"] = True
elif command == "burst" and state.get("online") and not state.get("unreachable"):
    state["fresh"] = True
elif command == "waitsync":
    sys.exit(0 if state.get("fresh") and state.get("armed") else 1)
file.write_text(json.dumps(state))
"""


def verify(python: str) -> None:
    marker = Path("/etc/cloud-computer/conformance")
    saved = marker.with_suffix(".time-sync-check")
    renamed = marker.exists()
    if renamed:
        assert not saved.exists()
        marker.rename(saved)
    try:
        with tempfile.TemporaryDirectory(prefix="atlas-time-sync-") as temporary:
            folder = Path(temporary)
            command = folder / "chronyc"
            command.write_text(CHRONYC)
            command.chmod(0o700)
            for unreachable in (False, True):
                (folder / "clock.json").write_text('{"unreachable": true}' if unreachable else "{}")
                result = subprocess.run(
                    [python, "-m", "cloud_computer.resume_gate", "time"],
                    env={**os.environ, "PATH": str(folder) + ":" + os.environ["PATH"]},
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                )
                assert (result.returncode != 0) == unreachable, result.stderr
    finally:
        if renamed:
            saved.rename(marker)
    print("PASS: resumed clock takes fresh measurements and unavailable time stays held")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", default="/opt/cloud-computer/current/.venv/bin/python")
    verify(parser.parse_args().python)
