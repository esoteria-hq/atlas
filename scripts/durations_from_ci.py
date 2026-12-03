"""Refresh tests/durations.json from a CI run: each `python-tests` job records its own files'
times (`--record-durations`) and keeps the file as an artifact, and this takes each file's time
from the job that ran it. `--shard` deals files to the jobs by these times, and a file with none
counts as a middling one, so a refresh keeps the jobs even as tests are added. The desktop's
test shards keep their JUnit, and desktop/tests/bun-durations.json, which `bun test --shard`
deals the desktop's files by, takes each file's time from it the same way.

test-times.yml runs it on every push to main for that commit's queue run, and keeps what it
writes for the next runs to deal by (scripts/shard_times.py). By hand, it refreshes the committed
files those runs fall back to.

    uv run python scripts/durations_from_ci.py <run id>    a green ci run of the merge queue,
                                                           the latest (main takes its commit)
"""

from __future__ import annotations

import fnmatch
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path

import own_runners
import shard_times

ROOT = Path(__file__).resolve().parent.parent
DURATIONS = ROOT / "tests" / "durations.json"
DESKTOP_DURATIONS = ROOT / "desktop" / "tests" / "bun-durations.json"
# ci.yml's python-tests jobs keep their recorded times under these names, one per shard, and
# those of a shard on our own machine under the second (scripts/own_runners.py).
ARTIFACTS = "engine-test-times-*"
OWN_ARTIFACTS = f"engine-test-times-{own_runners.OWN_SHARD}"
# ci.yml's desktop test shards keep their JUnit under these.
DESKTOP_ARTIFACTS = "desktop-test-results-*"
# The times the run's shards were dealt by, which `changes` handed them (scripts/shard_times.py).
DEALT = shard_times.ARTIFACT


def merged(base: dict[str, float], shards: Sequence[dict[str, float]]) -> dict[str, float]:
    """`base` with each file's time from the shard that recorded it: a shard writes the whole
    file, and only its own files' times differ from the base it started from."""
    times = dict(base)
    for shard in shards:
        times.update({name: secs for name, secs in shard.items() if base.get(name) != secs})
    return times


def on_blacksmiths_scale(base: dict[str, float], shard: dict[str, float]) -> dict[str, float]:
    """A shard's times from our own machine as Blacksmith would have taken them: each file it
    ran, by how much longer its files with a time in `base` took than `base` said. The base is
    on Blacksmith's scale, so the times kept stay on it, wherever a run's shards ran."""
    ran = {name: secs for name, secs in shard.items() if base.get(name) != secs}
    known = [name for name in ran if base.get(name)]
    took, said = sum(ran[name] for name in known), sum(base[name] for name in known)
    if not took or not said:
        return shard
    return shard | {name: round(secs * said / took, 3) for name, secs in ran.items()}


def write(path: Path, times: dict[str, float]) -> None:
    """As `--record-durations` writes it (scripts/shard_parts.py's `record`)."""
    path.write_text(json.dumps(dict(sorted(times.items())), indent=0) + "\n")


def desktop_times(folder: Path) -> dict[str, int]:
    """Each desktop test file's time in milliseconds from the shards' JUnit under `folder`: a
    file is a top-level suite, its describe blocks suites nested in it."""
    times: dict[str, int] = {}
    for report in sorted(folder.rglob("*.xml")):
        for suite in ET.parse(report).getroot().findall("testsuite"):
            times[suite.get("file") or ""] = round(float(suite.get("time") or 0) * 1000)
    return times


def write_desktop(path: Path, times: dict[str, int]) -> None:
    """As `bun test --timings` reads it."""
    files = dict(sorted(times.items()))
    path.write_text(json.dumps({"version": 1, "files": files}, indent=2) + "\n")


def started_from(dealt: Path, commit: str) -> dict[str, float]:
    """The engine's times the run's shards started from, each writing its own over them: those
    the run's `changes` handed its shards (`dealt`, scripts/shard_times.py), when it dealt by a
    full run's, else the commit's committed tests/durations.json."""
    started = next(dealt.glob(f"*/{shard_times.ENGINE}"), None) if dealt.is_dir() else None
    if started is not None:
        return json.loads(started.read_text())
    return json.loads(_output("git", "show", f"{commit}:tests/durations.json"))


def _output(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True, cwd=ROOT).stdout


def main(argv: Sequence[str] | None = None) -> None:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) != 1:
        sys.exit("usage: durations_from_ci.py <ci run id>")
    run = arguments[0]
    found = json.loads(_output("gh", "run", "view", run, "--json", "headSha,conclusion"))
    if found["conclusion"] != "success":
        # A failed shard keeps no times, and its files would keep their old ones unsaid.
        sys.exit(f"durations_from_ci: run {run} ended {found['conclusion']}; take a green one")
    commit = found["headSha"]
    kept = _output(
        "gh",
        "api",
        f"repos/{{owner}}/{{repo}}/actions/runs/{run}/artifacts?per_page=100",
        "--jq",
        ".artifacts[].name",
    ).split()
    with tempfile.TemporaryDirectory() as folder:
        engine, desktop = Path(folder) / "engine", Path(folder) / "desktop"
        dealt = Path(folder) / "dealt"
        for pattern, into in ((ARTIFACTS, engine), (DESKTOP_ARTIFACTS, desktop), (DEALT, dealt)):
            if fnmatch.filter(kept, pattern):
                subprocess.run(
                    ["gh", "run", "download", run, "--pattern", pattern, "--dir", str(into)],
                    check=True,
                )
        # Each artifact downloads into a folder of its name.
        recorded = {
            path.parent.name: json.loads(path.read_text()) for path in engine.glob("*/*.json")
        }
        times = desktop_times(desktop) if desktop.is_dir() else {}
        base = started_from(dealt, commit) if recorded else {}
    shards = [
        on_blacksmiths_scale(base, shard) if name.startswith(OWN_ARTIFACTS) else shard
        for name, shard in sorted(recorded.items())
    ]
    if not shards and not times:
        sys.exit(
            f"durations_from_ci: run {run} kept no {ARTIFACTS} or {DESKTOP_ARTIFACTS} artifacts"
        )
    if shards:
        write(DURATIONS, merged(base, shards))
        print(f"tests/durations.json: the times of {len(shards)} shards of run {run}")
    if times:
        # CI checks the desktop's shards ran every test file once, so the run's times are whole.
        write_desktop(DESKTOP_DURATIONS, times)
        print(f"desktop/tests/bun-durations.json: {len(times)} files' times from run {run}")


if __name__ == "__main__":
    main()
