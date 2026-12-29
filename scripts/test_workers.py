"""How many processes `scripts/test.sh` runs the tests it is given in: one, or several when the
files' recorded times (tests/durations.json) say one would keep whoever ran them waiting.

python3 scripts/test_workers.py <test files or folders> [pytest options]    prints the number
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from shard_parts import ROOT, cores, recorded, test_files

# In seconds as CI records them, a third or less of what a busy developer machine takes. Below the
# first, starting more processes costs about what they save.
WORTH_SPLITTING = 6.0
SECONDS_EACH = 2.0
# Eight finished no sooner than four on a busy 32-core machine; each one loads the whole engine.
MOST = 4
# A run that chose its own processes, or that reads the keyboard, prints as it goes, times its
# files or picks single tests, stays as it was asked for.
AS_ASKED = re.compile(
    r"-n.*|--(numprocesses|dist|maxprocesses|shard|record-durations|pdb|trace|capture=no"
    r"|collect-only|co|lf|last-failed|sw|stepwise|fixtures|help|version)(=.*)?"
    r"|-[qvxl]*s[qvxl]*|-[kmh].*|(-p)?no:xdist|.*::.*"
)


def seconds(paths: Sequence[str], known: dict[str, float]) -> float:
    """What the test files in `paths`, folders walked, took when last recorded; a file with no
    time counts as nothing, so a new one never splits a run by a guess."""
    files: set[str] = set()
    for path in paths:
        whole = ROOT / path
        files |= set(_under(whole)) if whole.is_dir() else {Path(path).as_posix()}
    return sum(known.get(name, 0.0) for name in files)


def _under(folder: Path) -> list[str]:
    resolved = folder.resolve()
    if not resolved.is_relative_to(ROOT):
        return []
    inside = resolved.relative_to(ROOT).as_posix()
    return [name for name in test_files(ROOT / "tests") if name.startswith(f"{inside}/")]


def workers(argv: Sequence[str], known: dict[str, float], cores: int) -> int:
    """The processes for the run `argv` asks for on a machine with `cores`."""
    if any(AS_ASKED.fullmatch(arg) for arg in argv):
        return 1
    paths = [arg for arg in argv if not arg.startswith("-")]
    expected = seconds(paths or ["tests"], known)
    if expected < WORTH_SPLITTING:
        return 1
    return max(1, min(MOST, cores // 2, round(expected / SECONDS_EACH)))


def main(argv: Sequence[str]) -> int:
    # A part of a run already dealt over the cores (scripts/shard_parts.py).
    if "ATLAS_TEST_SHARD_DIR" in os.environ:
        print(1)
        return 0
    print(workers(argv, recorded(), cores()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
