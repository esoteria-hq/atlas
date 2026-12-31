"""The test jobs a pull request's change can affect, for ci.yml's `changes` job: which jobs run
(`ci_jobs.jobs_for`), the engine test shards, and the suites a merge candidate runs.

On a pull request the engine's test shards run only the test files the change can reach
(scripts/selected_tests.py); the merge queue runs every file. A merge candidate runs the cloud
computer's suite, the Mac commands check and the desktop's tests on Windows and on a Mac only when
its change, against the queue's base, reaches their files (`SUITES`, the paths their own
workflows run on for a pull request), or when that change can't be read.

    python3 scripts/ci_changes.py    writes `<job>=true|false` for each job and suite, and the
                                     engine test shards as `python-tests-shards`, to
                                     $GITHUB_OUTPUT (a merge candidate's base from MERGE_BASE)

Standard library only, so the job needs no install. CI's pull request checkout is the merge
commit fetched two deep, so the change is the merge against its first parent.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path

from ci_jobs import JOBS, jobs_for
from selected_tests import shards_for

# The suites a merge candidate runs only when its change reaches them: the paths each one's own
# workflow runs on for a pull request (cloud-computer.yml, mac-commands.yml, windows-desktop.yml,
# mac-desktop.yml), a folder by its trailing slash, a file whole and a pattern by GitHub's `**`,
# any characters.
# The desktop's suite on a PC and on a Mac: the desktop's own files and those its tests read. A PC
# also runs it for the line endings Git gives it (.gitattributes).
DESKTOP_SUITE = (
    "desktop/",
    "cloud_computer/coding_agent/",
    "cloud_computer/pi/",
    "cloud_computer/tests/fake_opencode.py",
    "atlas/devices/off_limits.json",
    "atlas/harness/codex_program.py",
    "atlas/harness/plan_installs.py",
    "atlas/api/mcp_app_cards.py",
    "atlas/sign_in_return.py",
    "atlas/voice/ask-not.wav",
    "tests/**.json",
    "cloud_computer/tests/**.json",
    "evals/skill_picking/cases.json",
    "scripts/desktop-developer-mode",
    "scripts/install-bun.mjs",
    "scripts/package-desktop.mjs",
    "scripts/install.sh",
    "scripts/install-unix/",
    ".github/actions/desktop-packages/",
    ".github/workflows/ci.yml",
)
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
        "desktop/src/shared/narrow.ts",
        "desktop/tests/main/mac-commands-box.test.ts",
        "desktop/tests/main/coding-jobs-box.test.ts",
        "desktop/tests/main/coding-jobs-box-project.test.ts",
        "desktop/tests/main/coding-jobs-mac.ts",
        "desktop/tests/main/processes.ts",
        ".github/workflows/mac-commands.yml",
    ),
    "windows-desktop": (
        *DESKTOP_SUITE,
        ".github/workflows/windows-desktop.yml",
        ".gitattributes",
    ),
    "mac-desktop": (*DESKTOP_SUITE, ".github/workflows/mac-desktop.yml"),
    "native-helpers": (
        "desktop/native/",
        ".github/workflows/helpers.yml",
        ".github/workflows/ci.yml",
    ),
}


def suites_for(changed: list[str] | None) -> dict[str, bool]:
    """Whether a merge candidate runs each suite for a change to `changed`; a change that can't
    be read (None) runs every suite."""
    if changed is None:
        return dict.fromkeys(SUITES, True)
    return {
        suite: any(
            path == place
            or (place.endswith("/") and path.startswith(place))
            or ("**" in place and fnmatch(path, place))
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


def other_jobs_for(jobs: dict[str, bool]) -> int:
    """How many Linux jobs besides the engine test shards ci.yml sends to our machine:
    python-static (always), the eight desktop jobs, real-app, the four formal shards, dst, and
    mutation."""
    return (
        1
        + (8 if jobs.get("desktop") else 0)
        + (1 if jobs.get("real-app") else 0)
        + (4 if jobs.get("formal") else 0)
        + (1 if jobs.get("dst") else 0)
        + (1 if jobs.get("mutation") else 0)
    )


def write_outputs(jobs: dict[str, bool], shards: list[dict[str, str]]) -> None:
    """Each job's answer and the engine test shards; the engine's tests run only when a shard
    is planned, since a job's matrix can't be empty."""
    jobs = {**jobs, "python-tests": jobs["python-tests"] and bool(shards)}
    for job, runs in jobs.items():
        print(f"{job}: {'runs' if runs else 'skipped, the change cannot affect it'}")
    lines = "".join(f"{job}={str(runs).lower()}\n" for job, runs in jobs.items())
    lines += f"other-jobs={other_jobs_for(jobs)}\n"
    lines += f"python-tests-shards={json.dumps(shards)}\n"
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a") as file:
            file.write(lines)
    else:
        sys.stdout.write(lines)


def main() -> None:
    changed = _changed()
    candidate = _candidates_change()
    jobs: dict[str, bool] = jobs_for(changed) if changed is not None else dict.fromkeys(JOBS, True)
    # On merge_group, python-static still runs `scripts/formal.py covers`, which fails if any
    # covered code changed without updating its model; skip re-running TLC/Lean and diff-scoped
    # mutation testing when neither their files nor unknown infrastructure files changed.
    if changed is None and candidate is not None:
        candidate_jobs = jobs_for(candidate)
        jobs["formal"] = candidate_jobs["formal"]
        jobs["mutation"] = candidate_jobs["mutation"]
    shards = shards_for(changed, Path.cwd()) if jobs["python-tests"] else []
    write_outputs({**jobs, **suites_for(candidate)}, shards)


if __name__ == "__main__":
    main()
