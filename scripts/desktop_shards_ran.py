"""The desktop's test shards together ran every desktop test file, each once.

Each shard of `scripts/check desktop-tests --shard=i/n` writes JUnit for its files (TEST_JUNIT_DIR),
which CI keeps. A file no shard ran would pass silently: this reads every shard's results and
fails naming each test file that ran in none, or in more than one, against the files the desktop's
runner covers (`node desktop/scripts/test.mjs --list`).

    python3 scripts/desktop_shards_ran.py <folder holding every shard's JUnit>
"""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[1] / "desktop"


def covered(desktop: Path = DESKTOP) -> list[str]:
    """The test files a whole run covers, as paths from desktop/."""
    listed = subprocess.run(
        ["node", "scripts/test.mjs", "--list"],
        cwd=desktop,
        check=True,
        capture_output=True,
        text=True,
    )
    return listed.stdout.split()


def ran(results: Path) -> Counter[str]:
    """How many times each file ran across the JUnit files under `results`: a file is a top-level
    suite (its describe blocks are suites nested in it)."""
    files: Counter[str] = Counter()
    for report in sorted(results.rglob("*.xml")):
        for suite in ET.parse(report).getroot().findall("testsuite"):
            files[suite.get("file") or suite.get("name") or ""] += 1
    return files


def problems(expected: list[str], files: Counter[str]) -> list[str]:
    found = [f"{name} ran in no shard" for name in expected if not files[name]]
    found += [f"{name} ran {files[name]} times" for name in expected if files[name] > 1]
    found += [
        f"{name} ran but isn't a test file the runner covers"
        for name in files
        if name not in expected
    ]
    return found


def main() -> int:
    results = Path(sys.argv[1])
    expected = covered()
    files = ran(results)
    found = problems(expected, files)
    for problem in found:
        print(problem)
    shards = len({report.parent for report in results.rglob("*.xml")})
    if found:
        print(f"desktop test shards: {len(found)} problems across {shards} shards")
        return 1
    every = f"all {len(expected)} test files ran, each once"
    print(f"desktop test shards: {every}, across {shards} shards")
    return 0


if __name__ == "__main__":
    sys.exit(main())
