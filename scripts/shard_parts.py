"""The engine's test files run as one pytest process per core, side by side, each given only its
part of the files, dealt by their recorded times (tests/durations.json).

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
# Cap default local pytest workers so concurrent agent worktrees don't thrash CPU/RAM (32 workers
# reach ~25-36 GB RSS on a 32-core dev host). CI runners keep every core in their slot.
LOCAL_MAX_WORKERS = 8


def recorded() -> dict[str, float]:
    """Each test file's seconds in the run that last recorded it."""
    return json.loads(DURATIONS.read_text()) if DURATIONS.is_file() else {}


def record(seconds: dict[str, float]) -> None:
    """Add each test file's seconds in this run to the recorded times. The file is written whole
    beside itself and renamed over the old one, so a process reading it meanwhile, as a shard's
    processes do while others end, finds the old times or the new, never an empty file."""
    # Only CI's Linux shards record times, so the test run on Windows never needs fcntl.
    import fcntl

    # Locked on the folder, as the file is replaced: each process adds its times in turn.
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
        started: list[subprocess.Popen[str]] = []
        for number, files in enumerate(parts, 1):
            args = [*files, *options]
            # The default pytest-current symlink is shared by every pytest under this account.
            if not any(arg.partition("=")[0] == "--basetemp" for arg in args):
                args.append(f"--basetemp={Path(shared) / str(number)}")
            started.append(
                subprocess.Popen(
                    [*command, *args],
                    cwd=ROOT,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                )
            )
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
    # In path order, as `pytest tests/` walks them: pytest loses a revisited folder's fixtures.
    return [sorted(part) for part in dealt if part], options


def cores() -> int:
    """The cores this process may run on: on our CI machine a runner slot is held to its own
    (infra/ci-runner/setup.sh), and the machine's count would start a process per core of all."""
    allowed = getattr(os, "sched_getaffinity", None)
    return len(allowed(0)) if allowed else os.cpu_count() or 1


def workers() -> int:
    """How many test processes `main` starts: ATLAS_TEST_WORKERS when set, every slot core on CI,
    or at most LOCAL_MAX_WORKERS on a shared local machine."""
    available = cores()
    raw = os.environ.get("ATLAS_TEST_WORKERS", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return min(int(raw), available)
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        return available
    return min(available, LOCAL_MAX_WORKERS)


def main(argv: Sequence[str]) -> int:
    parts, options = plan(argv, workers(), recorded())
    files = sum(len(part) for part in parts)
    print(f"== {files} test files in {len(parts)} processes side by side", flush=True)
    return 0 if run(parts, options, ("scripts/test.sh",)) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
