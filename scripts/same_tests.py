"""Whether this checkout collects the same engine tests as another commit, by each test's name and
parameters: moving tests between files (splitting a slow file by topic) changes only their file,
so a test lost or added shows here. The other commit is collected in a worktree of its own.

    uv run python scripts/same_tests.py [ref]      against ref, origin/main by default
"""

from __future__ import annotations

import collections
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def names(ids: Iterable[str]) -> collections.Counter[str]:
    """Each collected test by its name and parameters, without its file."""
    return collections.Counter(line.strip().split("::", 1)[1] for line in ids if "::" in line)


def difference(before: Iterable[str], after: Iterable[str]) -> tuple[list[str], list[str]]:
    """The tests `before` collected that `after` didn't, and the other way round."""
    was, now = names(before), names(after)
    return sorted((was - now).elements()), sorted((now - was).elements())


def collected(root: Path) -> list[str]:
    """Every test id pytest collects under `root`'s tests, on a throwaway home."""
    with tempfile.TemporaryDirectory() as home:
        done = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests",
                "--collect-only",
                "-q",
                "-p",
                "no:cacheprovider",
            ],
            cwd=root,
            capture_output=True,
            text=True,
            env={**os.environ, "ATLAS_HOME": home},
            check=False,
        )
    if done.returncode != 0:
        raise SystemExit(f"collecting {root} failed:\n{done.stdout[-4000:]}{done.stderr[-2000:]}")
    return done.stdout.splitlines()


def main(argv: list[str]) -> int:
    ref = argv[0] if argv else "origin/main"
    with tempfile.TemporaryDirectory() as folder:
        other = Path(folder) / "other"
        subprocess.run(
            ["git", "worktree", "add", "--detach", str(other), ref],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        try:
            before = collected(other)
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(other)], cwd=ROOT, check=True
            )
    lost, added = difference(before, collected(ROOT))
    print(f"{ref}: {sum(names(before).values())} tests; lost {len(lost)}, new {len(added)}")
    for name in lost:
        print("  lost:", name)
    for name in added:
        print("  new:", name)
    return 1 if lost or added else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
