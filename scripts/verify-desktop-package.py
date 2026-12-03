"""Launch a packaged Atlas in isolation and verify the actual version, commit, helper and coding
skills. Linux has no native helper yet (desktop/native/contract.md), so its package carries none."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

HELPERLESS = {"linux"}


def verify(executable: Path, version: str, commit: str) -> None:
    with tempfile.TemporaryDirectory(prefix="atlas-package-") as temporary:
        report = Path(temporary) / "running.json"
        subprocess.run(
            [str(executable.resolve()), "--atlas-package-smoke", str(report)],
            check=True,
            timeout=60,
        )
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
