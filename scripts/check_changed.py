"""What CI's pull request run would check of this branch's change, the part that fits a push.

`.githooks/pre-push` (hk.pkl) and the Stop hook run this through `scripts/check changed`. The
change is every file that differs from where the branch left `origin/main`, uncommitted and
untracked files included. What it runs is CI's own plan for that change
(`ci_changes.push_plan`): python-static's checks on the changed files, and of each other job the
pull request would run, its static checks and the test files the change touched, with those
`affected_tests` adds when they are a handful. It then says what it left to CI
(`ci_changes.left_to_ci`). Every check runs, all at once, each one's output shown as it ends, so
one push shows every failure.

The desktop's checks run the Bun on PATH, else the pinned one `scripts/install-bun.mjs` put in
~/.bun/bin; with neither they fail, saying that command.

One run goes at a time across every worktree of the clone (a lock in its shared git folder), so
several agents pushing at once don't fill the Mac.

    scripts/check changed [--base=<commit>]    compare with <commit> instead of origin/main
"""

from __future__ import annotations

import argparse
import fcntl
import os
import shutil
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import affected_tests
import check_changes
import check_docs
import ci_changes
import desktop_packages
from ci_changes import TESTS, Check

# More test files than this beyond the ones the change touched are left to CI.
AFFECTED_LIMIT = 5
# A test check with more files than this is left to CI: a test file takes 4 s at the median
# (tests/durations.json), so 20 keep a push under two minutes, and a branch changing more is a
# sweep the Mac shouldn't run on every push.
TESTS_LIMIT = 20
DESKTOP_CHECKS = (Check.DESKTOP_STATIC, Check.DESKTOP_TESTS)


def plan(changed: list[str], typed: tuple[str, ...]) -> dict[Check, list[str]]:
    """Each check the change runs, with the changed files it runs on, in the order they report."""
    return ci_changes.push_plan(changed, typed)


def typed_folders(root: Path) -> tuple[str, ...]:
    try:
        settings = tomllib.loads((root / "pyproject.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return ()
    include = settings.get("tool", {}).get("pyright", {}).get("include", [])
    return tuple(f"{folder.rstrip('/')}/" for folder in include)


@dataclass(frozen=True)
class Change:
    root: Path
    base: str
    files: list[str]
    # The Bun the desktop's checks run, once its packages are bun.lock's (`ready_desktop`).
    bun: Path | None = None

    def existing(self, prefix: str = "") -> list[str]:
        """The files still there, relative to `prefix` (a folder ending in '/')."""
        return [path.removeprefix(prefix) for path in self.files if (self.root / path).exists()]


# A check's answer: whether it passed, and what it said.
Ran = tuple[bool, str]


def _run(command: list[str], cwd: Path, env: dict[str, str] | None = None) -> Ran:
    done = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    return done.returncode == 0, done.stdout


def found_bun() -> Path | None:
    """The Bun the desktop's checks run: the one on PATH, else the one the repo pins, where
    scripts/install-bun.mjs puts it (~/.bun/bin), which a fresh shell may not have on PATH."""
    on_path = shutil.which("bun")
    if on_path:
        return Path(on_path)
    pinned = Path.home() / ".bun" / "bin" / ("bun.exe" if sys.platform == "win32" else "bun")
    return pinned if os.access(pinned, os.X_OK) else None


def _said(problems: list[str]) -> Ran:
    return not problems, "".join(f"{problem}\n" for problem in problems)


def _change_rules(change: Change) -> Ran:
    return _said(check_changes.problems(change.root, change.base) or [])


def _docs(change: Change) -> Ran:
    files = check_docs.repo_files(change.root)
    return _said(check_docs.changed_problems(change.root, files, change.files))


def _python(*tool: str) -> Callable[[Change], Ran]:
    def run(change: Change) -> Ran:
        files = change.existing()
        return _run([sys.executable, "-m", *tool, *files], change.root) if files else (True, "")

    return run


def _whole(*command: str) -> Callable[[Change], Ran]:
    """A check of the engine as a whole, which the change's files can move the answer of."""

    def run(change: Change) -> Ran:
        return _run([sys.executable, *command], change.root)

    return run


def _imports(change: Change) -> Ran:
    """`lint-imports`, the script beside the Python running this (its module has no `-m` entry)."""
    return _run([str(Path(sys.executable).parent / "lint-imports")], change.root)


def _formal(change: Change) -> Ran:
    """A changed model still passes and catches its breaks (TLC, through `scripts/formal.py`)."""
    return _run([sys.executable, "scripts/formal.py", "check"], change.root)


def _python_tests(change: Change) -> Ran:
    files = sorted(change.existing())
    if len(files) > 1:
        return _run(
            [sys.executable, "scripts/shard_parts.py", *files, "-q", "--verify-test-files"],
            change.root,
        )
    return _run(["scripts/test.sh", *files, "-q"], change.root) if files else (True, "")


def _desktop(*arguments: str, files: bool = True) -> Callable[[Change], Ran]:
    """A desktop check: Bun with `arguments`, and the change's desktop files when `files`."""

    def run(change: Change) -> Ran:
        named = change.existing("desktop/")
        if files and not named:
            return True, ""
        if change.bun is None:
            return (
                False,
                "bun is missing: node scripts/install-bun.mjs (it installs to ~/.bun/bin)\n",
            )
        # The scripts Bun runs call `bun` by name, so they find this one too.
        path = os.pathsep.join([str(change.bun.parent), os.environ.get("PATH", "")])
        command = [str(change.bun), *arguments, *(named if files else [])]
        return _run(command, change.root / "desktop", {**os.environ, "PATH": path})

    return run


RUNS: dict[Check, Callable[[Change], Ran]] = {
    Check.CHANGE_RULES: _change_rules,
    Check.DOCS: _docs,
    Check.PYTHON_FORMAT: _python("ruff", "format", "--check", "--force-exclude"),
    Check.PYTHON_LINT: _python("ruff", "check", "--force-exclude"),
    # As CI's Linux runner sees the code: a Mac-only name (fcntl.F_GETPATH) passes on the Mac.
    Check.TYPES: _python("pyright", "--pythonplatform", "Linux"),
    Check.IMPORTS: _imports,
    Check.BACKGROUND_TASKS: _whole("scripts/check_background_tasks.py"),
    Check.CLOCK_READS: _whole("scripts/check_clock_reads.py"),
    Check.FORMAL_COVERS: _whole("scripts/formal.py", "covers"),
    Check.FORMAL: _formal,
    # What CI's desktop-static job runs: types, lint, format, tokens, brand and Markdown.
    Check.DESKTOP_STATIC: _desktop("run", "--silent", "checks", files=False),
    Check.PYTHON_TESTS: _python_tests,
    Check.DESKTOP_TESTS: _desktop("run", "--silent", "test"),
}


def ready_desktop(root: Path) -> tuple[Path | None, str]:
    """The Bun the desktop's checks run, with its packages made bun.lock's first, so the checks
    running at once never install side by side; none, saying why, when that fails."""
    bun = found_bun()
    if bun is None:
        return None, "bun is missing: node scripts/install-bun.mjs (it installs to ~/.bun/bin)"
    if not desktop_packages.install(root / "desktop", bun):
        return None, "the desktop's packages didn't install from bun.lock"
    return bun, ""


def changed_files(repo: check_changes.Repo, base: str) -> list[str]:
    """Every path that differs from `base`, committed or not, untracked files included."""
    paths = repo.git("diff", "--name-only", "--no-renames", base).splitlines()
    paths += repo.git("ls-files", "--others", "--exclude-standard").splitlines()
    return list(dict.fromkeys(paths))


def with_tests(checks: dict[Check, list[str]], root: Path, base: str) -> dict[Check, list[str]]:
    """`checks` with the tests that mention what the change removed when they are a handful, and
    without a test check past TESTS_LIMIT files. What it leaves out it prints, for CI."""
    named = {path for check in TESTS for path in checks.get(check, [])}
    extra = [path for path in affected_tests.affected(root, base) if path not in named]
    chosen = {check: list(files) for check, files in checks.items()}
    if len(extra) > AFFECTED_LIMIT:
        _left_to_ci(f"{len(extra)} more tests mention what this change removed", extra)
        extra = []
    for path in extra:
        check = Check.PYTHON_TESTS if path.endswith(".py") else Check.DESKTOP_TESTS
        chosen.setdefault(check, []).append(path)
    for check in TESTS:
        if len(chosen.get(check, [])) > TESTS_LIMIT:
            files = chosen.pop(check)
            _left_to_ci(f"{len(files)} {check.value} changed, more than a push runs", files)
    return {check: chosen[check] for check in Check if check in chosen}


def _left_to_ci(why: str, files: list[str]) -> None:
    print(f"== {why}; CI runs them:")
    print("\n".join(files))


def lock_path(root: Path) -> Path:
    common = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return (root / common).resolve() / "atlas-check-changed.lock"


@contextmanager
def holding(lock: Path, who: str) -> Generator[None]:
    """Hold the clone's check lock, saying what waits on it; the OS frees it if the holder dies."""
    with lock.open("a+") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            file.seek(0)
            print(
                f"check changed: waiting for {file.read().strip() or 'another check'}", flush=True
            )
            fcntl.flock(file, fcntl.LOCK_EX)
        file.seek(0)
        file.truncate()
        file.write(who)
        file.flush()
        try:
            yield
        finally:
            file.truncate(0)
            fcntl.flock(file, fcntl.LOCK_UN)


def _timed(check: Check, change: Change) -> tuple[Check, Ran, float]:
    started = time.monotonic()
    ran = RUNS[check](change)
    return check, ran, time.monotonic() - started


def run_all(checks: dict[Check, list[str]], root: Path, base: str) -> list[str]:
    """Every check at once, each one's output printed as it ends; the ones that failed."""
    bun, why = (None, "")
    if any(check in checks for check in DESKTOP_CHECKS):
        bun, why = ready_desktop(root)
        if why:
            print(why)
    failed: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, len(checks))) as pool:
        running = [
            pool.submit(_timed, check, Change(root, base, files, bun))
            for check, files in checks.items()
        ]
        for done in as_completed(running):
            check, (passed, said), took = done.result()
            print(f"== {check.value}: {'passed' if passed else 'FAILED'} in {took:.1f} s")
            print(said, end="", flush=True)
            if not passed:
                failed.append(check.value)
    return [check.value for check in checks if check.value in failed]


def main() -> int:
    parser = argparse.ArgumentParser(description="CI's checks of this change, as a push runs them.")
    parser.add_argument("--base", help="the commit to compare with (default: origin/main's)")
    args = parser.parse_args()
    root = Path.cwd()
    repo = check_changes.Repo(root)
    base = args.base or repo.base()
    if base is None:
        print("check changed: no origin/main and no parent to compare with; nothing checked")
        return 0
    with holding(lock_path(root), f"the check of {root} (pid {os.getpid()})"):
        changed = changed_files(repo, base)
        checks = plan(changed, typed_folders(root))
        if checks:
            checks = with_tests(checks, root, base)
        failed = run_all(checks, root, base)
    left = ci_changes.left_to_ci(changed)
    if left:
        print(f"check changed: CI also runs {'; '.join(left)}")
    if failed:
        print(f"check changed: failed: {', '.join(failed)}. Fix them, then push again.")
        return 1
    print(f"check changed: passed ({', '.join(check.value for check in checks) or 'no changes'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
