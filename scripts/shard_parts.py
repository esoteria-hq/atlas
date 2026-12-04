"""The engine's test files run as one pytest process per core, side by side, each given only its
part of the files, so each imports and collects only what it runs (an xdist worker collected every
file of its shard, a cost that grew with the workers). Files are dealt by their recorded times
(tests/durations.json): the slowest first, each to the part with the least time so far, which is
how `--shard` deals a shard's files too. Each line a part prints is streamed as it comes, after
its part's number; the run fails when any part failed.

    uv run python scripts/shard_parts.py [--shard=i/n | tests/<file>...] [pytest options]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DURATIONS = ROOT / "tests" / "durations.json"
# pytest's "no tests ran": a part of files that hold only skipped or no tests.
NO_TESTS = 5


def recorded() -> dict[str, float]:
    """Each test file's seconds in the run that last recorded it."""
    return json.loads(DURATIONS.read_text()) if DURATIONS.is_file() else {}


def record(seconds: dict[str, float]) -> None:
    """Add each test file's seconds in this run to the recorded times. The file is written whole
    beside itself and renamed over the old one, so a process reading it meanwhile, as a shard's
    processes do while others end, finds the old times or the new, never an empty file."""
    # Only CI's Linux shards record times, so the test run on Windows never needs fcntl.
    import fcntl

    # Locked on the folder, as the file is replaced: a shard's processes each add their own files'
    # times as they end, one at a time.
    folder = os.open(DURATIONS.parent, os.O_RDONLY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX)
        kept = recorded()
        kept.update({name: round(total, 2) for name, total in seconds.items()})
        written = DURATIONS.with_name(f"{DURATIONS.name}.new")
        written.write_text(json.dumps(dict(sorted(kept.items())), indent=0) + "\n")
        os.replace(written, DURATIONS)
    finally:
        os.close(folder)


def test_files(tests: Path) -> list[str]:
    """Every test file under `tests`, by its path from the repository's root."""
    root = tests.parent
    return sorted(path.relative_to(root).as_posix() for path in tests.rglob("test_*.py"))


def deal(names: Sequence[str], known: dict[str, float], parts: int) -> list[list[str]]:
    """`names` in `parts` parts of about equal recorded time: the slowest file first, each to the
    part with the least time so far; a file with no time counts as a middling one."""
    timed = sorted(known[name] for name in names if name in known)
    unknown = timed[len(timed) // 2] if timed else 1.0
    totals = [0.0] * parts
    dealt: list[list[str]] = [[] for _ in range(parts)]
    for name in sorted(names, key=lambda name: (-known.get(name, unknown), name)):
        lightest = totals.index(min(totals))
        totals[lightest] += known.get(name, unknown)
        dealt[lightest].append(name)
    return dealt


def run(parts: Sequence[Sequence[str]], options: Sequence[str], command: Sequence[str]) -> bool:
    """Run `command` with each part's files and `options`, all at once, streaming each line after
    its part's number; whether every part passed."""
    said = threading.Lock()

    def stream(number: int, process: subprocess.Popen[str]) -> None:
        assert process.stdout is not None
        for line in process.stdout:
            with said:
                sys.stdout.write(f"[{number}] {line}")
                sys.stdout.flush()

    with tempfile.TemporaryDirectory(prefix="atlas-test-shard-") as shared:
        env = os.environ | {"ATLAS_TEST_SHARD_DIR": shared}
        started = [
            subprocess.Popen(
                [*command, *files, *options],
                cwd=ROOT,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            for files in parts
        ]
        readers = [
            threading.Thread(target=stream, args=(number, process))
            for number, process in enumerate(started, 1)
        ]
        for reader in readers:
            reader.start()
        codes = [process.wait() for process in started]
        for reader in readers:
            reader.join()
    for number, (files, code) in enumerate(zip(parts, codes, strict=True), 1):
        ended = "passed" if code in (0, NO_TESTS) else f"failed ({code})"
        print(f"== part {number}: {len(files)} files, {ended}")
    return all(code in (0, NO_TESTS) for code in codes)


def plan(
    argv: Sequence[str], cores: int, known: dict[str, float]
) -> tuple[list[list[str]], list[str]]:
    """The parts `argv` asks for, at most one per core, dealt by the times `known`, and the pytest
    options for each: the test files it names, or shard i of n of every test file
    (`--shard=i/n`), or every test file."""
    shard = next((arg.removeprefix("--shard=") for arg in argv if arg.startswith("--shard=")), "")
    named = [arg for arg in argv if arg.startswith("tests/")]
    options = [arg for arg in argv if not arg.startswith(("--shard=", "tests/"))]
    files = named or test_files(ROOT / "tests")
    if shard and not named:
        index, _, count = shard.partition("/")
        files = deal(files, known, int(count))[int(index) - 1]
    dealt = deal(files, known, max(1, min(cores, len(files))))
    # In path order, as `pytest tests/` walks them: a folder pytest's arguments left and came back
    # to loses its conftest's fixtures for the files after (`rpc` not found in tests/api).
    return [sorted(part) for part in dealt if part], options


def cores() -> int:
    """The cores this process may run on: on our CI machine a runner slot is held to its own
    (infra/ci-runner/setup.sh), and the machine's count would start a process per core of all."""
    allowed = getattr(os, "sched_getaffinity", None)
    return len(allowed(0)) if allowed else os.cpu_count() or 1


def main(argv: Sequence[str]) -> int:
    parts, options = plan(argv, cores(), recorded())
    files = sum(len(part) for part in parts)
    print(f"== {files} test files in {len(parts)} processes side by side", flush=True)
    return 0 if run(parts, options, ("scripts/test.sh",)) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
