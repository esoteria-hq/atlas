"""Keeps CI fast: a job or a named check over its budget fails (.github/ci-budgets.json).

    python3 scripts/ci_budgets.py jobs
        ci.yml's check job: each finished job on our machine in this attempt (GITHUB_RUN_ID,
        GITHUB_RUN_ATTEMPT, through `gh api`) against its budget for setup, running and total;
        fails naming each job over, its time and its budget.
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
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from ci_times import CHECKING_STEP, job_kind
from own_runners import LABEL

BUDGETS = Path(__file__).resolve().parents[1] / ".github" / "ci-budgets.json"
PARTS = ("setup", "running", "total")

type Job = dict[str, Any]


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


def over(jobs: Sequence[Job], budgets: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Each job's times beside its budget, and each job over its budget (or with none)."""
    lines: list[str] = []
    problems: list[str] = []
    for job in sorted(jobs, key=lambda j: j["name"]):
        if LABEL not in job["labels"]:
            continue
        name = budget_name(job["name"])
        if name in budgets.get("unbudgeted", {}):
            continue
        took = parts(job)
        if took is None:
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
    return lines, problems


def missing_merge_checks(jobs: Sequence[Job], sha: str) -> list[str]:
    """Conformance checks without a successful test step on the current merge candidate."""
    expected: dict[str, tuple[str, ...]] = {
        f"cloud-computer / service ({part})": (f"Run scripts/check cloud-computer --shard={part}",)
        for part in ("1/3", "2/3", "3/3")
    }
    expected.update(
        {
            "cloud-computer / conformance": ("Run infra/cloud-computer/conformance/in-docker.sh",),
            "mac-commands / box": (
                "Run bun run test tests/main/mac-commands-box.test.ts "
                "tests/main/coding-jobs-box.test.ts",
            ),
            "native-helpers / mac": (
                "Run python3 desktop/native/conformance/run.py "
                "desktop/native/mac/.build/universal/atlas-helper",
                "Run python3 desktop/native/conformance/mac_shortcut_events.py",
                "Run python3 desktop/native/conformance/mac_capture_context.py",
                "Run python3 desktop/native/conformance/mac_browser_controls.py",
                "Run python3 desktop/native/conformance/mac_selection_copy.py",
            ),
            "native-helpers / windows": (
                "Run python desktop/native/conformance/run.py "
                "desktop/native/windows/bin/publish/atlas-helper.exe",
                "Run dotnet run --project "
                "desktop/native/conformance/windows-shortcuts/AtlasShortcutChecks.csproj",
            ),
        }
    )
    passed: set[str] = set()
    for job in jobs:
        name = job["name"]
        if name not in expected or job.get("head_sha") != sha or job.get("conclusion") != "success":
            continue
        steps = {
            step["name"] for step in job.get("steps", []) if step.get("conclusion") == "success"
        }
        if steps.issuperset(expected[name]):
            passed.add(name)
    return sorted(expected.keys() - passed)


def _run_jobs() -> list[Job]:
    path = (
        f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        f"/attempts/{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}/jobs?per_page=100"
    )
    found = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=True)
    return json.loads(found.stdout)["jobs"]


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
    budgets = load()
    if argv[:1] == ["jobs"]:
        jobs = _run_jobs()
        lines, problems = over(jobs, budgets)
        print("\n".join(lines))
        for problem in problems:
            print(f"ci budgets: {problem}")
        missing = []
        if os.environ.get("GITHUB_EVENT_NAME") == "merge_group":
            sha = os.environ["GITHUB_SHA"]
            missing = missing_merge_checks(jobs, sha)
            for name in missing:
                print(f"ci: {name} has no passing test result for {sha}")
            if not missing:
                print(f"ci: verified cloud-computer and native conformance at {sha}")
        return int(bool(problems or missing))
    if argv[:1] == ["time"] and len(argv) > 3 and argv[2] == "--":
        return timed(argv[1], argv[3:], budgets)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
