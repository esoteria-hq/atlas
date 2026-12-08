"""Launch a packaged Atlas in isolation and verify the actual version, commit, helper and coding
skills, and that it never runs as Node. Linux has no native helper yet (desktop/native/contract.md),
so its package carries none."""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

HELPERLESS = {"linux"}


def verify(executable: Path, version: str, commit: str) -> None:
    with tempfile.TemporaryDirectory(prefix="atlas-package-") as temporary:
        report = Path(temporary) / "running.json"
        # A release's fuses ignore ELECTRON_RUN_AS_NODE; with Electron's own, Node runs instead,
        # refuses the option and writes no report.
        ran = subprocess.run(
            [str(executable.resolve()), "--atlas-package-smoke", str(report)],
            env=os.environ | {"ELECTRON_RUN_AS_NODE": "1"},
            timeout=60,
        )
        if not report.exists():
            raise ValueError(
                f"packaged app runs as Node (exit {ran.returncode}): its fuses are Electron's own"
            )
        ran.check_returncode()
        actual = json.loads(report.read_text())
        if (
            actual["version"] != version
            or actual["identityVersion"] != version
            or actual["build"] != commit
            or actual["helper"] is not (actual.get("platform") not in HELPERLESS)
            or actual["codingSkills"] is not True
        ):
            raise ValueError(f"packaged app does not match requested release: {actual}")
        carries = (
            "its coding skills"
            if actual.get("platform") in HELPERLESS
            else "its helper and coding skills"
        )
        print(f"packaged Atlas {version} runs commit {commit} with {carries}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    verify(args.executable, args.version, args.commit)
