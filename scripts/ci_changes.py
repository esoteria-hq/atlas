"""The test jobs a pull request's change can affect, for ci.yml's `changes` job.

A change to docs alone (docs, notes, the developer's skills and instructions) runs none of them;
`python-static` checks the docs either way. A change to the engine's side alone skips the
desktop's tests, and one to the desktop alone skips the engine's, unless it touches a desktop file
they read. The formal models' check runs when a model or its tool changes (`formal/`,
`scripts/formal.py`); a change to the code a model describes fails `python-static` until the
model's record is refreshed. Anything else runs every job: a path this file doesn't know, the
merge queue, or a diff it can't read.

On a pull request the engine's test shards run only the test files the change can reach
(scripts/selected_tests.py); the merge queue runs every file. A merge candidate runs the cloud
computer's suite, the Mac commands check and the desktop's tests on Windows and on a Mac only when
its change, against the queue's base, reaches their files (`SUITES`, the paths their own
workflows run on for a pull request), or when that change can't be read.

A push runs the same plan before it leaves the machine (`push_plan`, which `scripts/check changed`
runs from the pre-push hook and the Stop hook): of each job a pull request would run, the checks
on the change's own files and the test files the change touched, and it says what it leaves to CI
(`left_to_ci`), so the two never keep separate lists of what a change reaches.

    python3 scripts/ci_changes.py    writes `<job>=true|false` for each job and suite, and the
                                     engine test shards as `python-tests-shards`, to
                                     $GITHUB_OUTPUT (a merge candidate's base from MERGE_BASE)

Standard library only, so the job needs no install. CI's pull request checkout is the merge
commit fetched two deep, so the change is the merge against its first parent.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from enum import Enum
from fnmatch import fnmatch
from pathlib import Path

JOBS = ("python-tests", "desktop", "real-app", "formal")
# The suites a merge candidate runs only when its change reaches them: the paths each one's own
# workflow runs on for a pull request (cloud-computer.yml, mac-commands.yml, windows-desktop.yml,
# mac-desktop.yml), a folder by its trailing slash, a file whole and a pattern by GitHub's `**`,
# any characters.
# The desktop's suite on a PC and on a Mac: the desktop's own files and those its tests read. A PC
# also runs it for the line endings Git gives it (.gitattributes).
DESKTOP_SUITE = (
    "desktop/",
    "cloud_computer/coding_agent/",
    "cloud_computer/tests/fake_opencode.py",
    "atlas/devices/off_limits.json",
    "atlas/harness/codex_program.py",
    "atlas/harness/plan_installs.py",
    "atlas/api/mcp_app_cards.py",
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
        "desktop/tests/main/mac-commands-box.test.ts",
        "desktop/tests/main/coding-jobs-box.test.ts",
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
}
DOCS = ("docs/", ".scratch/", ".claude/")
INSTRUCTIONS = ("AGENTS.md", "CLAUDE.md")
# Looks like docs, but a check reads it: the engine's tests run verify-atlas's scripts and check
# the notices name each bundled skill's licence source; Atlas ships its bundled skills; the
# desktop's lint formats every markdown file under desktop/.
NOT_DOCS = (".claude/skills/verify-atlas/", "THIRD_PARTY_NOTICES.md", "skills/", "desktop/")
ENGINE_SIDE = (
    ".claude/skills/verify-atlas/",
    "atlas/",
    "formal/",
    "skills/",
    "config/",
    "tests/",
    "cloud_computer/",
    "infra/server/",
    "infra/cloud-computer/",
    "THIRD_PARTY_NOTICES.md",
)
# The formal models and the tool that checks them (scripts/formal.py).
FORMAL = ("formal/", "scripts/formal.py")
# On the engine's side, but the desktop's tests read their JSON examples.
EXAMPLES_READ_BY_DESKTOP = ("tests/", "cloud_computer/tests/")
# On the engine's side, but the desktop reads them whole.
READ_BY_DESKTOP = (
    # The OpenCode the Mac installs (coding-jobs/opencode-install.ts) and the coding skills the
    # app carries, so a weekly coding agent update runs the desktop's coding job tests
    "cloud_computer/coding_agent/",
    # The OpenCode the desktop's coding job tests run (desktop/tests/main/coding-jobs-mac.ts)
    "cloud_computer/tests/fake_opencode.py",
    # The places off-limits the Mac's Files shares with the engine (mac-files/off-limits.ts)
    "atlas/devices/off_limits.json",
    # The Codex the engine's switches were proven on, which the desktop pins
    # (desktop/tests/main/self-hosting-plans.test.ts)
    "atlas/harness/codex_program.py",
    # The engine's copy of the desktop's pinned builds, for Atlas on another computer
    # (desktop/tests/main/self-hosting-plans.test.ts)
    "atlas/harness/plan_installs.py",
    # The engine's words for a refused MCP app change, which the view's foot reads the same way
    # (desktop/tests/renderer/view-foot.test.tsx)
    "atlas/api/mcp_app_cards.py",
)
# In the desktop, but the engine's tests read them.
READ_BY_ENGINE = (
    # tests/skills/test_ui_map.py; tests/store/test_routine_suggestions.py's routine templates
    "desktop/src/renderer/app/",
    # The Canvas compiler and its kit (atlas/paths.py), and the kit's exports
    # (tests/skills/test_bundled_skills.py)
    "desktop/canvas/",
    "desktop/src/canvas/",
    # tests/scripts/test_gen_contracts.py
    "desktop/src/contract/generated.ts",
    # The TypeScript and React types the Canvas compiler runs with, which ci.yml installs
    "desktop/package.json",
    "desktop/bun.lock",
    # What the Mac commands' box test loads, which tests/scripts/test_ci_workflows.py holds to
    # mac-commands.yml's paths
    "desktop/src/main/mac-commands/",
    "desktop/src/main/mac-files/off-limits.ts",
    "desktop/src/main/device/asks.ts",
    "desktop/tests/main/mac-commands-box.test.ts",
    "desktop/tests/main/processes.ts",
    # The native helpers' conformance replies, which an engine test loads
    # (tests/test_helper_conformance_survives_a_slow_helper.py)
    "desktop/native/conformance/",
)


def is_docs(path: str) -> bool:
    if path.startswith(NOT_DOCS):
        return False
    name = path.rsplit("/", 1)[-1]
    return (
        path.startswith(DOCS) or ("/" not in path and name.endswith(".md")) or name in INSTRUCTIONS
    )


def is_engine_side(path: str) -> bool:
    read_by_desktop = path.startswith(READ_BY_DESKTOP) or (
        path.endswith(".json") and path.startswith(EXAMPLES_READ_BY_DESKTOP)
    )
    return path.startswith(ENGINE_SIDE) and not read_by_desktop


def is_desktop_only(path: str) -> bool:
    return path.startswith("desktop/") and not path.startswith(READ_BY_ENGINE)


def _unknown(path: str) -> bool:
    installer = path == "scripts/install.sh" or path.startswith("scripts/install-unix/")
    return not installer and not path.startswith(("desktop/", *ENGINE_SIDE))


def jobs_for(changed: list[str]) -> dict[str, bool]:
    """Whether each job runs for a change to `changed`; no files at all runs every job."""
    if not changed:
        return dict.fromkeys(JOBS, True)
    code = [path for path in changed if not is_docs(path)]
    return {
        "python-tests": any(not is_desktop_only(path) for path in code),
        "desktop": any(not is_engine_side(path) for path in code),
        "real-app": bool(code),
        "formal": any(path.startswith(FORMAL) or _unknown(path) for path in code),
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


class Check(Enum):
    """What a push runs of the jobs a change would run, in the order they report."""

    CHANGE_RULES = "change rules"
    DOCS = "docs"
    PYTHON_FORMAT = "python format"
    PYTHON_LINT = "python lint"
    TYPES = "types"
    IMPORTS = "module boundaries"
    BACKGROUND_TASKS = "background tasks"
    CLOCK_READS = "clock reads"
    FORMAL_COVERS = "formal models' code"
    FORMAL = "formal models"
    DESKTOP_STATIC = "desktop checks"
    PYTHON_TESTS = "python tests"
    DESKTOP_TESTS = "desktop tests"


TESTS = (Check.PYTHON_TESTS, Check.DESKTOP_TESTS)
# python-static's checks of the engine as a whole (`lint-imports`, check_background_tasks.py,
# check_clock_reads.py): a change to these can move their answer.
ENGINE_WHOLE = (
    "atlas/",
    "pyproject.toml",
    "scripts/check_background_tasks.py",
    "scripts/check_clock_reads.py",
)
# The code the formal models describe (scripts/formal.py `covers`), and the models with their tool.
FORMAL_COVERED = (
    "atlas/",
    "desktop/src/shared/",
    "desktop/src/renderer/store/sent-once.ts",
    "formal/",
    "scripts/formal.py",
)
PYTHON_TEST = re.compile(r"^tests/(.+/)?test_[^/]*\.py$")
DESKTOP_TEST = re.compile(r"^desktop/tests/.*\.test\.tsx?$")


def push_plan(changed: list[str], typed: tuple[str, ...]) -> dict[Check, list[str]]:
    """Each check a push runs on a change to `changed`, with the files it runs on: python-static's
    checks (every change runs that job) on the changed files, and of each other job the pull
    request would run (`jobs_for`), its static checks and the test files the change touched.
    `typed` is the folders pyright checks. A change to nothing runs nothing."""
    if not changed:
        return {}
    jobs = jobs_for(changed)
    python = [path for path in changed if path.endswith(".py")]
    found: dict[Check, list[str]] = {Check.CHANGE_RULES: changed, Check.DOCS: changed}
    found[Check.PYTHON_FORMAT] = found[Check.PYTHON_LINT] = python
    found[Check.TYPES] = [path for path in python if path.startswith(typed)]
    found[Check.IMPORTS] = found[Check.BACKGROUND_TASKS] = found[Check.CLOCK_READS] = [
        path for path in changed if path.startswith(ENGINE_WHOLE)
    ]
    found[Check.FORMAL_COVERS] = [path for path in changed if path.startswith(FORMAL_COVERED)]
    if jobs["formal"]:
        found[Check.FORMAL] = [path for path in changed if path.startswith(FORMAL)]
    if jobs["desktop"]:
        found[Check.DESKTOP_STATIC] = [path for path in changed if path.startswith("desktop/")]
        found[Check.DESKTOP_TESTS] = [path for path in changed if DESKTOP_TEST.match(path)]
    if jobs["python-tests"]:
        found[Check.PYTHON_TESTS] = [path for path in changed if PYTHON_TEST.match(path)]
    return {check: found[check] for check in Check if found.get(check)}


def left_to_ci(changed: list[str]) -> list[str]:
    """What the pull request's run checks of a change to `changed` that a push leaves to it."""
    if not changed:
        return []
    jobs = jobs_for(changed)
    left: list[str] = []
    if jobs["python-tests"]:
        left.append("the engine test files this change reaches (scripts/selected_tests.py)")
    if jobs["desktop"]:
        left += ["the desktop's whole test suite", "the desktop's preview and website builds"]
    if jobs["formal"] and not any(path.startswith(FORMAL) for path in changed):
        left.append("the formal models' TLC and Lean checks")
    if jobs["real-app"]:
        left.append("the real app's smoke drive")
    return left


def _changed() -> list[str] | None:
    """The pull request's changed files, or None when every job should run. A moved file is
    listed at both its old and its new path, so a move can't hide where it came from."""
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
    """What a pull request or a merge candidate changes, the candidate against the queue's base
    (MERGE_BASE); None when it can't be read, or on any other event."""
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
    # Imported here: selected_tests reads this module's paths, so it loads once this one has.
    from selected_tests import shards_for

    changed = _changed()
    jobs: dict[str, bool] = jobs_for(changed) if changed is not None else dict.fromkeys(JOBS, True)
    shards = shards_for(changed, Path.cwd()) if jobs["python-tests"] else []
    write_outputs({**jobs, **suites_for(_candidates_change())}, shards)


if __name__ == "__main__":
    main()
