"""Which of CI's jobs a change runs, by the paths it touches: the test jobs a pull request runs
(`jobs_for`), and the checks a push runs of them before it (`push_plan`).

A change to docs alone (docs, notes, the developer's skills and instructions) runs none of them;
`python-static` checks the docs either way. A change to the engine's side alone skips the
desktop's tests, and one to the desktop alone skips the engine's, unless it touches a desktop file
they read. The formal models' check runs when a model or its tool changes (`formal/`,
`scripts/formal.py`); a change to the code a model describes fails `python-static` until the
model's record is refreshed. Anything else runs every job: a path this file doesn't know, the
merge queue, or a diff it can't read.

A push runs the same plan before it leaves the machine (`push_plan`, which `scripts/check changed`
runs from the pre-push hook and the Stop hook): of each job a pull request would run, the checks
on the change's own files and the test files the change touched, and it says what it leaves to CI
(`left_to_ci`), so the two never keep separate lists of what a change reaches.

Standard library only, so the changes job needs no install.
"""

from __future__ import annotations

import re
from enum import Enum

JOBS = ("python-tests", "desktop", "real-app", "formal", "dst", "mutation")
DOCS = ("docs/", ".scratch/", ".claude/")
INSTRUCTIONS = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
# Looks like docs, but a check reads it.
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
FORMAL = ("formal/", "scripts/formal.py")
DST = ("atlas/", "tests/simulation/", "scripts/run_dst.py")
MUTATION_CRITICAL_PREFIXES = (
    "atlas/tools/action_decision/",
    "atlas/approvals/",
    "atlas/store/lifecycle",
    "atlas/store/money_lifecycles.py",
    "atlas/store/campaign_lifecycles.py",
    "atlas/store/chat_lifecycles.py",
    "atlas/store/proactive_lifecycles.py",
    "atlas/store/approvals.py",
    "atlas/store/vault.py",
    "atlas/store/action_permissions.py",
    "atlas/store/allowances.py",
    "atlas/vault_",
    "atlas/key_file.py",
    "atlas/bearer.py",
    "atlas/local_secrets.py",
    "atlas/authority.py",
    "atlas/text_security.py",
    "atlas/skills/security.py",
    "atlas/credential_values.py",
    "atlas/credential_privacy.py",
)
MUTATION_PATHS = (*MUTATION_CRITICAL_PREFIXES, "scripts/mutate_diff.py")
# On the engine's side, but the desktop's tests read their JSON examples.
EXAMPLES_READ_BY_DESKTOP = ("tests/", "cloud_computer/tests/")
# On the engine's side, but the desktop reads them whole.
READ_BY_DESKTOP = (
    # The OpenCode the Mac installs and the coding skills the app carries.
    "cloud_computer/coding_agent/",
    # The Pi coding agent lockfile Desktop installs on first use.
    "cloud_computer/pi/",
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
    # The engine's sign-in return page stylesheet, which the desktop sign-in relay pins to its CSP
    # (desktop/tests/main/sign-in-relay.test.ts)
    "atlas/sign_in_return.py",
    # Real speech sample read by the capsule waveform tests (desktop/tests/renderer/wave.test.ts)
    "atlas/voice/ask-not.wav",
)
# In the desktop, but the engine's tests read them.
READ_BY_ENGINE = (
    # tests/skills/test_ui_map.py; tests/store/test_routine_suggestions.py's routine templates
    "desktop/src/renderer/app/",
    # The Canvas compiler and its kit, and the kit's exports (tests/skills/test_bundled_skills.py)
    "desktop/canvas/",
    "desktop/src/canvas/",
    # tests/scripts/test_gen_contracts.py
    "desktop/src/contract/generated.ts",
    # The TypeScript and React types the Canvas compiler runs with, which ci.yml installs
    "desktop/package.json",
    "desktop/bun.lock",
    # What the Mac commands' box test loads (held to mac-commands.yml's paths)
    "desktop/src/main/mac-commands/",
    "desktop/src/main/mac-files/off-limits.ts",
    "desktop/src/main/device/asks.ts",
    "desktop/tests/main/mac-commands-box.test.ts",
    "desktop/tests/main/processes.ts",
    # The native helpers' conformance replies, which an engine test loads.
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
        "dst": any(path.startswith(DST) or _unknown(path) for path in code),
        "mutation": any(path.startswith(MUTATION_PATHS) or _unknown(path) for path in code),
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
# python-static's checks of the engine as a whole: a change to these can move their answer.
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
    "scripts/formal_covers.py",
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
