"""The test jobs a pull request's change can affect, for ci.yml's `changes` job.

python3 scripts/ci_changes.py    writes `<job>=true|false` for each job and suite, and the
engine test shards as `python-tests-shards`, to $GITHUB_OUTPUT (a merge candidate's base from
MERGE_BASE)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from ci_jobs import JOBS, jobs_for
from selected_tests import shards_for

# The suites a merge candidate runs only when its change reaches them, as their workflows say.
SUITES = {
    "cloud-computer": (
        "cloud_computer/",
        "infra/cloud-computer/",
        "scripts/check",
        ".github/workflows/cloud-computer.yml",
    ),
    "mac-commands": (
        "desktop/src/main/mac-commands/",
        "desktop/src/main/coding-jobs/box.ts",
        "desktop/src/main/mac-files/off-limits.ts",
        "atlas/devices/off_limits.json",
        "desktop/src/main/device/asks.ts",
        "desktop/tests/main/mac-commands-box.test.ts",
        "desktop/tests/main/coding-jobs-box.test.ts",
        "desktop/tests/main/coding-jobs-mac.ts",
        "desktop/tests/main/processes.ts",
        ".github/workflows/mac-commands.yml",
    ),
}


def suites_for(changed: list[str] | None) -> dict[str, bool]:
    """Whether a merge candidate runs each suite for a change to `changed`; a change that can't
    be read (None) runs every suite."""
    if changed is None:
        return dict.fromkeys(SUITES, True)
    return {
        suite: any(
            path == place or (place.endswith("/") and path.startswith(place))
            for path in changed
            for place in places
        )
        for suite, places in SUITES.items()
    }


def _changed() -> list[str] | None:
    if os.environ.get("GITHUB_EVENT_NAME") != "pull_request":
        return None
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "HEAD^1", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print(f"ci_changes: can't read the change, so every job runs: {result.stderr.strip()}")
        return None
    return result.stdout.splitlines()


def _candidates_change() -> list[str] | None:
    if os.environ.get("GITHUB_EVENT_NAME") == "pull_request":
        return _changed()
    base = os.environ.get("MERGE_BASE", "")
    if os.environ.get("GITHUB_EVENT_NAME") != "merge_group" or not base:
        return None
    # The checkout holds two commits; the base can be further back when the queue stacks several.
    subprocess.run(
        ["git", "fetch", "--quiet", "--depth=1", "origin", base], capture_output=True, check=False
    )
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", base, "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        reason = result.stderr.strip()
        print(f"ci_changes: can't read the candidate's change, so every suite runs: {reason}")
        return None
    return result.stdout.splitlines()


def write_outputs(jobs: dict[str, bool], shards: list[dict[str, str]]) -> None:
    """Each job's answer and the engine test shards; the engine's tests run only when a shard
    is planned, since a job's matrix can't be empty."""
    jobs = {**jobs, "python-tests": jobs["python-tests"] and bool(shards)}
    for job, runs in jobs.items():
        print(f"{job}: {'runs' if runs else 'skipped, the change cannot affect it'}")
    lines = "".join(f"{job}={str(runs).lower()}\n" for job, runs in jobs.items())
    lines += f"python-tests-shards={json.dumps(shards)}\n"
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a") as file:
            file.write(lines)
    else:
        sys.stdout.write(lines)


def main() -> None:
    changed = _changed()
    jobs: dict[str, bool] = jobs_for(changed) if changed is not None else dict.fromkeys(JOBS, True)
    shards = shards_for(changed, Path.cwd()) if jobs["python-tests"] else []
    write_outputs({**jobs, **suites_for(_candidates_change())}, shards)


if __name__ == "__main__":
    main()
