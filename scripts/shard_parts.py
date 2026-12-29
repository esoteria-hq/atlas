"""The engine's test files run as one pytest process per core, side by side, each given only its
part of the files, dealt by their recorded times (tests/durations.json).

uv run python scripts/shard_parts.py [--shard=i/n | tests/<file>...] [pytest options]
"""

from __future__ import annotations

import json
import math
import os
import re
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
# Unpacking LibreOffice, poppler and ffmpeg on a 4-core GitHub runner takes ~25-30 s (~110 CPU-s).
# Pinning tests that may invoke those binaries to a subset of shards lets the remaining shards skip
# the apt install completely while giving the doc-tool shards proportionally less test load.
DOC_TOOLS_SETUP_CPU_S = 110.0
_DOC_TOOLS_RE = re.compile(
    r"(libreoffice|soffice|pdftoppm|pdftotext|pdfinfo|ffmpeg|ffprobe|"
    r"docx_with|pptx_with|pdf_with|xls_with|PublishFile|"
    r"WriteDocument|EditDocument|WriteDeck|EditDeck|UpdateDocument|drive_placing_cases|document_builder|"
    r"document_office|page_render|pptx_qa|video_composite|audio_parts|video_parts|media_fetch|"
    r"file_text|local_meeting_stt|cloud_speech|"
    r"\.(?:docx|pptx|ppt|doc|xls|xlsx|pdf|mp4|mov|webm|mkv|m4a|mp3)\b)",
    re.IGNORECASE,
)


_DOC_TOOLS_CACHE: dict[tuple[Path, int, int], bool] = {}


def needs_doc_tools(path: Path) -> bool:
    """Whether `path` may invoke LibreOffice, poppler, or ffmpeg (conservatively matched)."""
    try:
        stat = path.stat()
    except OSError:
        return False
    key = (path, stat.st_mtime_ns, stat.st_size)
    cached = _DOC_TOOLS_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        found = bool(_DOC_TOOLS_RE.search(path.read_text(errors="ignore")))
    except OSError:
        return False
    _DOC_TOOLS_CACHE[key] = found
    return found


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


def deal_shards(
    names: Sequence[str],
    known: dict[str, float],
    parts: int,
    *,
    root: Path = ROOT,
) -> tuple[list[list[str]], set[int]]:
    """Deal `names` across `parts` CI shards, concentrating files that may need document/media
    rendering binaries into the fewest balanced shards (0..k-1) and handicapping those shards by
    `DOC_TOOLS_SETUP_CPU_S` so every shard finishes in about the same wall time. Returns
    `(shards, doc_tool_shard_indices)`."""
    if parts <= 1:
        has_doc = any(needs_doc_tools(root / name) for name in names)
        return [list(names)], ({0} if has_doc else set())
    doc = [name for name in names if needs_doc_tools(root / name)]
    if not doc:
        return deal(names, known, parts), set()
    doc_set = set(doc)
    other = [name for name in names if name not in doc_set]
    timed = sorted(known[name] for name in names if name in known)
    unknown = timed[len(timed) // 2] if timed else 1.0
    doc_total = sum(known.get(name, unknown) for name in doc)
    all_total = sum(known.get(name, unknown) for name in names)
    per_shard = all_total / parts
    room = max(per_shard - DOC_TOOLS_SETUP_CPU_S, per_shard * 0.4, 1.0)
    doc_count = max(1, min(len(doc), parts, math.ceil(doc_total / room)))
    totals = [0.0] * parts
    dealt: list[list[str]] = [[] for _ in range(parts)]
    for name in sorted(doc, key=lambda name: (-known.get(name, unknown), name)):
        lightest = min(range(doc_count), key=totals.__getitem__)
        totals[lightest] += known.get(name, unknown)
        dealt[lightest].append(name)
    if doc_count < parts:
        for i in range(doc_count):
            totals[i] += DOC_TOOLS_SETUP_CPU_S
    for name in sorted(other, key=lambda name: (-known.get(name, unknown), name)):
        lightest = totals.index(min(totals))
        totals[lightest] += known.get(name, unknown)
        dealt[lightest].append(name)
    return dealt, set(range(doc_count))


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
        files = deal_shards(files, known, int(count))[0][int(index) - 1]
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
