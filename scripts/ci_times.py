"""How long CI's jobs take, split into waiting, setup and running, and what a run costs: the
numbers each CI-speed PR quotes from real runs before and after its change (Linear ESO-292).

Waiting is a job's creation to its start (a machine to run on); setup is its start to its first
checking step; running is its checking steps; after is what follows them (uploads, clean-up).
A PR's result is its run's creation to its last job's end.

    uv run python scripts/ci_times.py                      the last 150 ci.yml runs
    uv run python scripts/ci_times.py --branch <branch>    one PR's runs, to compare with main's
    uv run python scripts/ci_times.py --runs 50 --workflow server.yml --save runs.json
    uv run python scripts/ci_times.py --load runs.json     report again without fetching
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from own_runners import OWN

# The steps that check something; every step before them is setup. A new checking step in a
# workflow is named here, or its job reads as all setup and no running.
CHECKING_STEP = re.compile(
    r"scripts/check|smoke\.sh|conformance/in-docker\.sh|ci_changes\.py|formal\.py|every job passed"
    r"|bun run test tests/main/mac-commands-box\.test\.ts|desktop/native/conformance/"
)
# Blacksmith's x64 price: a 2 vCPU runner is $0.004 a minute, billed by the started minute.
DOLLARS_PER_VCPU_MINUTE = 0.002
VCPUS = re.compile(r"blacksmith-(\d+)vcpu-.+")
# A shard of a job: `(3/8)`, or a pull request's `(1/2 selected)` (scripts/selected_tests.py),
# either on our own machine (`(3/8 own)`, scripts/own_runners.py).
SHARD = re.compile(rf"\(\d+/\d+(?: selected)?(?P<own>{OWN})?\)")


def job_kind(job: str) -> str:
    """A job's name with its shard's place left out: `python-tests (shard)`, or on our own
    machine, which answers to its own budget, `python-tests (own shard)`."""
    return SHARD.sub(lambda found: "(own shard)" if found["own"] else "(shard)", job)


type Run = dict[str, Any]
type Job = dict[str, Any]


@dataclass(frozen=True)
class Split:
    waiting: float
    setup: float
    running: float
    after: float


def _time(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _seconds(start: str, end: str) -> float:
    return (_time(end) - _time(start)).total_seconds()


def split(job: Job) -> Split | None:
    """None for a job that never checked anything (skipped, cancelled, a setup failure) and for a
    re-run attempt, whose creation time comes after the first attempt's start."""
    steps = [s for s in job["steps"] if s["started_at"] and s["completed_at"]]
    checking = [s for s in steps if CHECKING_STEP.search(s["name"])]
    if not checking or not job["started_at"] or not job["completed_at"]:
        return None
    waiting = _seconds(job["created_at"], job["started_at"])
    if waiting < 0:
        return None
    first = min(s["started_at"] for s in checking)
    last = max(s["completed_at"] for s in checking)
    return Split(
        waiting=waiting,
        setup=_seconds(job["started_at"], first),
        running=_seconds(first, last),
        after=_seconds(last, job["completed_at"]),
    )


def billed_vcpu_minutes(job: Job) -> int:
    """Compute minutes for sized Blacksmith jobs, rounded up per job."""
    if not job["started_at"] or not job["completed_at"]:
        return 0
    size = next((match for label in job["labels"] if (match := VCPUS.fullmatch(label))), None)
    if size is None:
        return 0
    return math.ceil(_seconds(job["started_at"], job["completed_at"]) / 60) * int(size[1])


def percentile(values: Sequence[float], p: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return math.nan
    at = (len(ordered) - 1) * p / 100
    low = int(at)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (at - low)


def _counted(runs: Iterable[Run]) -> list[Run]:
    """Runs that ran their checks to an end: a draft's skipped run and a cancelled one say
    nothing about how long a result takes."""
    return [r for r in runs if r["conclusion"] in ("success", "failure")]


def _spread(values: Sequence[float]) -> str:
    return f"{percentile(values, 50):5.0f}/{percentile(values, 95):5.0f}"


def _result_seconds(run: Run) -> float | None:
    ends = [j["completed_at"] for j in run["jobs"] if j["completed_at"]]
    return _seconds(run["created_at"], max(ends)) if ends else None


def report(runs: Sequence[Run], days: float) -> list[str]:
    """The report's lines for runs over `days` days: result time per event, each job kind's
    buckets at p50/p95, and the cost a run and a month."""
    counted = _counted(runs)
    lines: list[str] = []
    for event, label in (
        ("pull_request", "PR result"),
        ("push", "main result"),
        ("merge_group", "queue result"),
    ):
        times = [
            t for r in counted if r["event"] == event and (t := _result_seconds(r)) is not None
        ]
        if times:
            p50, p95 = percentile(times, 50), percentile(times, 95)
            lines.append(f"{label}: p50 {p50:.0f} s, p95 {p95:.0f} s ({len(times)} runs)")
    kinds: dict[tuple[str, str], list[Split]] = {}
    for job in (j for r in counted for j in r["jobs"]):
        if (found := split(job)) is not None:
            labels = ", ".join(sorted(job["labels"])) or "(unlabeled)"
            kinds.setdefault((job_kind(job["name"]), labels), []).append(found)
    heads = " | ".join(f"{b:>11}" for b in ("waiting", "setup", "running", "after"))
    lines.append(f"{'job':30} {'runner labels':29} {'n':>4} | {heads}  (p50/p95 s)")
    for (kind, labels), splits in sorted(
        kinds.items(), key=lambda item: -percentile([s.running for s in item[1]], 50)
    ):
        buckets = (
            _spread([getattr(s, b) for s in splits])
            for b in ("waiting", "setup", "running", "after")
        )
        lines.append(f"{kind:30} {labels:29} {len(splits):4} | " + " | ".join(buckets))
    if counted:
        minutes = sum(billed_vcpu_minutes(j) for r in counted for j in r["jobs"])
        per_run = minutes * DOLLARS_PER_VCPU_MINUTE / len(counted)
        month = minutes * DOLLARS_PER_VCPU_MINUTE * 30 / days if days else math.nan
        lines.append(
            f"Blacksmith compute: ${per_run:.2f} a run, ${month:.0f} a month at this sample's rate"
        )
    return lines


def _gh(path: str) -> Any:
    found = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True)
    return json.loads(found.stdout)


def _with_jobs(run: Run) -> Run:
    jobs: list[Job] = []
    page = 1
    while True:
        found = _gh(
            f"repos/{{owner}}/{{repo}}/actions/runs/{run['id']}/jobs?per_page=100&page={page}&filter=latest"
        )
        jobs += found["jobs"]
        if len(jobs) >= found["total_count"] or not found["jobs"]:
            return run | {"jobs": jobs}
        page += 1


def fetch(workflow: str, count: int, branch: str | None) -> list[Run]:
    runs: list[Run] = []
    page = 1
    query = f"&branch={branch}" if branch else ""
    while len(runs) < count:
        found = _gh(
            f"repos/{{owner}}/{{repo}}/actions/workflows/{workflow}/runs?per_page=100&page={page}&status=completed{query}"
        )
        if not found["workflow_runs"]:
            break
        runs += found["workflow_runs"]
        page += 1
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(_with_jobs, runs[:count]))


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="How long CI's jobs take, and what a run costs.")
    parser.add_argument("--workflow", default="ci.yml")
    parser.add_argument("--runs", type=int, default=150)
    parser.add_argument("--branch")
    parser.add_argument("--save", type=Path, help="keep the fetched runs as JSON")
    parser.add_argument("--load", type=Path, help="report on runs a --save kept")
    arguments = parser.parse_args(argv)
    if arguments.load:
        runs = json.loads(arguments.load.read_text())
    else:
        runs = fetch(arguments.workflow, arguments.runs, arguments.branch)
    if arguments.save:
        arguments.save.write_text(json.dumps(runs))
    created = [_time(r["created_at"]) for r in runs]
    days = (max(created) - min(created)).total_seconds() / 86400 if created else 0.0
    print(f"{len(runs)} runs over {days:.1f} days")
    print("\n".join(report(runs, days)))


if __name__ == "__main__":
    main()
