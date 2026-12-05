"""Keeps CI fast: a job or a named check over its budget fails (.github/ci-budgets.json).

    python3 scripts/ci_budgets.py jobs
        ci.yml's check job: each finished job on our machine in this attempt (GITHUB_RUN_ID,
        GITHUB_RUN_ATTEMPT, through `gh api`) against its budget for setup, running and total;
        fails naming each job over its budget or missing completed timing data. A job a rerun
        carried over from an earlier attempt answers by GitHub's step times alone.
    python3 scripts/ci_budgets.py time "<check>" -- <command>...
        runs the command and says how long it took; on CI (CI=true) a check named in the
        budgets fails when its CPU time was over its budget, though the command passed.

Setup is a job's start to its first checking step (ci_times.CHECKING_STEP), running its checking
steps, total its start to its end; the wait for a runner counts for none of them. A shard's job
answers to its job's one budget (`desktop (3/4)` to `desktop (shard)`), and one on our own
machine to its own (`python-tests (3/8 own)` to `python-tests (own shard)`). A job with no budget
fails too, so a new job gets one. Standard library and the gh CLI only, so the check job needs no
install.
"""

from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from ci_times import CHECKING_STEP, job_kind
from own_runners import LABEL

BUDGETS = Path(__file__).resolve().parents[1] / ".github" / "ci-budgets.json"
PARTS = ("setup", "running", "total")
NS_PER_SECOND = 10**9

type Job = dict[str, Any]


@dataclass(frozen=True)
class RunnerTiming:
    records: dict[str, str]
    run: str
    attempt: str
    sha: str
    source_sha: str


def load(path: Path = BUDGETS) -> dict[str, Any]:
    return json.loads(path.read_text())


def _seconds(start: str, end: str) -> float:
    at = [datetime.fromisoformat(stamp.replace("Z", "+00:00")) for stamp in (start, end)]
    return (at[1] - at[0]).total_seconds()


def parts(job: Job) -> dict[str, float] | None:
    """A finished job's setup, running and total, or None when it checked nothing (skipped, or it
    failed in setup, which its own failure already reports)."""
    listed: list[dict[str, str]] = job.get("steps") or []
    steps = [s for s in listed if s.get("started_at") and s.get("completed_at")]
    checking = [s for s in steps if CHECKING_STEP.search(s["name"])]
    if not checking or not job.get("started_at") or not job.get("completed_at"):
        return None
    first = min(s["started_at"] for s in checking)
    last = max(s["completed_at"] for s in checking)
    return {
        "setup": _seconds(job["started_at"], first),
        "running": _seconds(first, last),
        "total": _seconds(job["started_at"], job["completed_at"]),
    }


def budget_name(job: str) -> str:
    return job_kind(job)


def _epoch_ns(stamp: str) -> int:
    elapsed = datetime.fromisoformat(stamp) - datetime(1970, 1, 1, tzinfo=UTC)
    return (elapsed.days * 86400 + elapsed.seconds) * NS_PER_SECOND + elapsed.microseconds * 1000


def _runner_parts(job: Job, timing: RunnerTiming, record: str) -> dict[str, float]:
    """Use a same-job record that encloses the check, keeping GitHub's full job duration."""
    check, attempt, sha, *markers = record.split()
    if (
        check != str(job["id"])
        or attempt != timing.attempt
        or attempt != str(job["run_attempt"])
        or sha != timing.sha
        or timing.source_sha != job["head_sha"]
        or timing.run != str(job["run_id"])
        or job["status"] != "completed"
        or job["conclusion"] != "success"
    ):
        raise ValueError("runner timing belongs to a different job, attempt or commit")
    before, before_tick, entered, entered_tick, after, after_tick = map(int, markers)
    started, ended = (_epoch_ns(job[key]) for key in ("started_at", "completed_at"))
    if not (
        0 < started <= before <= entered <= after and 0 < before_tick <= entered_tick <= after_tick
    ):
        raise ValueError("runner timing stamps are out of order")
    if after // NS_PER_SECOND > ended // NS_PER_SECOND:
        raise ValueError("runner timing ends after the completed job")
    return {
        "setup": (entered - started + NS_PER_SECOND - 1) // NS_PER_SECOND,
        "running": (max(after - before, after_tick - before_tick) + NS_PER_SECOND - 1)
        // NS_PER_SECOND,
        "total": (ended - started) / NS_PER_SECOND,
    }


def over(
    jobs: Sequence[Job], budgets: dict[str, Any], *, timing: RunnerTiming | None = None
) -> tuple[list[str], list[str]]:
    """Each job's times beside its budget, and each job over its budget (or with none)."""
    lines: list[str] = []
    problems: list[str] = []
    unmatched: set[str] = set(timing.records) if timing else set()
    for job in sorted(jobs, key=lambda j: j["name"]):
        if LABEL not in job["labels"]:
            continue
        name = budget_name(job["name"])
        if name in budgets.get("unbudgeted", {}):
            continue
        took = parts(job)
        check = str(job.get("id"))
        record = timing.records.get(check) if timing else None
        if timing and record and job.get("conclusion") == "success":
            unmatched.discard(check)
            try:
                runner = _runner_parts(job, timing, record)
            except (ValueError, KeyError, TypeError) as error:
                lines.append(f"{job['name']}: cannot use runner timing: {error}")
            else:
                lines.append(f"{job['name']}: runner measured {runner}; GitHub measured {took}")
                if took is None:
                    took = runner
        if took is None:
            if job.get("conclusion") == "success" or job.get("status") in {
                "queued",
                "waiting",
                "pending",
                "requested",
                "in_progress",
            }:
                problems.append(f"{job['name']}: no completed timing data for its checking steps")
            continue
        budget = budgets["jobs"].get(name)
        if budget is None:
            problems.append(f"{job['name']}: no budget in .github/ci-budgets.json; add one")
            continue
        lines.append(
            f"{job['name']}: "
            + ", ".join(f"{part} {took[part]:.0f}/{budget[part]} s" for part in PARTS)
        )
        problems += [
            f"{job['name']}: {part} took {took[part]:.0f} s, over its budget of {budget[part]} s"
            for part in PARTS
            if took[part] > budget[part]
        ]
    problems.extend(
        f"job {check}: runner timing has no successful owned job in this attempt"
        for check in sorted(unmatched)
    )
    return lines, problems


def _runner_timing(env: Mapping[str, str]) -> RunnerTiming | None:
    records: dict[str, str] = {}
    carried_over: set[str] = set()
    for key, raw in env.items():
        if not key.startswith("CI_TIMINGS_") or not raw:
            continue
        outputs: object = json.loads(raw)
        if outputs is None:
            continue
        if not isinstance(outputs, dict):
            raise ValueError(f"{key} did not contain job outputs")
        for name, record in cast(dict[str, object], outputs).items():
            if not (name == "timing" or name.startswith("timing-")) or not record:
                continue
            if not isinstance(record, str):
                raise ValueError(f"{key} contained invalid runner timing")
            check, attempt, *_ = [*record.split(), ""]
            if not check.isdecimal() or check in records or check in carried_over:
                raise ValueError(f"{key} contained an invalid or repeated job ID")
            if not attempt.isdecimal() or int(attempt) > int(env["GITHUB_RUN_ATTEMPT"]):
                raise ValueError(f"{key} contained runner timing from an invalid or later attempt")
            if int(attempt) < int(env["GITHUB_RUN_ATTEMPT"]):
                # A rerun lists this carried-over job under a new ID, timed by its own steps.
                carried_over.add(check)
            else:
                records[check] = record
    if not records:
        return None
    return RunnerTiming(
        records,
        env["GITHUB_RUN_ID"],
        env["GITHUB_RUN_ATTEMPT"],
        env["GITHUB_SHA"],
        env.get("CI_SOURCE_SHA", env["GITHUB_SHA"]),
    )


def _run_jobs() -> list[Job]:
    path = (
        f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        f"/attempts/{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}/jobs?per_page=100"
    )
    found = subprocess.run(["gh", "api", path], stdout=subprocess.PIPE, text=True, check=True)
    response = json.loads(found.stdout)
    jobs = response["jobs"]
    if not jobs or len(jobs) != response["total_count"]:
        sys.exit("ci budgets: GitHub returned an empty or incomplete job list for this attempt")
    return jobs


def check_budget(name: str, budgets: dict[str, Any]) -> float | None:
    found: float | dict[str, float] | None = budgets["checks"].get(name)
    return found["budget"] if isinstance(found, dict) else found


def cpu_seconds() -> float:
    """The CPU time, user and system, of every child process this one has waited for."""
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return used.ru_utime + used.ru_stime


def timed(name: str, command: Sequence[str], budgets: dict[str, Any]) -> int:
    """Runs `command`, says how long it took, and on CI fails a named check whose CPU time (its
    process and the ones it waited for) is over its budget. CPU time, not the clock's: a slow
    runner, or checks running beside it, make a check wait longer without making it cost more."""
    started, cpu = time.monotonic(), cpu_seconds()
    code = subprocess.run(list(command), check=False).returncode
    took, cost = time.monotonic() - started, cpu_seconds() - cpu
    budget = check_budget(name, budgets)
    if budget is None:
        return code
    print(f"== {name}: {cost:.1f} s of CPU of its {budget} s budget, in {took:.1f} s")
    if os.environ.get("CI") == "true" and cost > budget:
        print(f"ci budgets: {name} took {cost:.1f} s of CPU, over its budget of {budget} s")
        return code or 1
    return code


def main(argv: Sequence[str]) -> int:
    if argv == ["stamp"]:
        print(f"stamp={time.time_ns()} {time.monotonic_ns()}")
        return 0
    budgets = load()
    if argv[:1] == ["jobs"]:
        jobs = _run_jobs()
        try:
            timing = _runner_timing(os.environ)
        except (ValueError, KeyError) as error:
            sys.exit(f"ci budgets: {error}")
        lines, problems = over(jobs, budgets, timing=timing)
        print("\n".join(lines))
        for problem in problems:
            print(f"ci budgets: {problem}")
        return int(bool(problems))
    if argv[:1] == ["time"] and len(argv) > 3 and argv[2] == "--":
        return timed(argv[1], argv[3:], budgets)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
