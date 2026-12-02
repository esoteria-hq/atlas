"""An agent can't push past the pre-push checks: a Claude Code hook refuses the ways round."""

import json
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / ".claude/hooks/push-keeps-its-checks.sh"


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def clone(tmp_path: Path, hooks_on: bool = True) -> Path:
    """A clone that carries the pre-push hook, switched on or not."""
    git(tmp_path, "init", "-q", "-b", "main")
    hook = tmp_path / ".githooks/pre-push"
    hook.parent.mkdir()
    hook.write_text("#!/bin/sh\n")
    if hooks_on:
        git(tmp_path, "config", "core.hooksPath", ".githooks")
    return tmp_path


def run(command: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}
    return subprocess.run(
        [str(HOOK)], input=json.dumps(payload), capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize(
    "command",
    [
        "git push origin x --no-verify",
        "git push --no-verify",
        "git push --no-veri origin x",
        "git -C /tmp/w push --no-verify -u origin x",
        "git add -A && git push --no-verify",
        "git -c core.hooksPath=/dev/null push origin x",
        "git config core.hooksPath /dev/null",
        "git config --unset core.hooksPath",
        "git config hk.skipHook pre-push",
        "git config --global hk.skipSteps the-checks",
        "git -c hk.skipHook=pre-push push origin x",
    ],
)
def test_a_command_that_skips_the_checks_is_refused(tmp_path: Path, command: str) -> None:
    result = run(command, clone(tmp_path))
    assert result.returncode == 2, result.stderr
    assert "pre-push" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "git push origin x",
        "git push -n origin x",
        "git push --dry-run -u origin x",
        "git push --no-verbose origin x",
        "git config core.hooksPath .githooks",
        "git config --get core.hooksPath",
        "git commit --no-verify -m wip",
        "git config --get hk.skipHook",
        "ls -la",
    ],
)
def test_a_push_that_keeps_the_checks_goes_ahead(tmp_path: Path, command: str) -> None:
    result = run(command, clone(tmp_path))
    assert result.returncode == 0, result.stderr


def test_a_clone_whose_hooks_path_is_its_own_folder_written_whole_still_pushes(
    tmp_path: Path,
) -> None:
    # Claude Code writes the relative `.githooks` out as a full path whenever it makes a worktree
    # (seen 2026-11-17); the full path to this clone's own `.githooks` runs the same hook.
    root = clone(tmp_path)
    whole = str((root / ".githooks").resolve())
    git(root, "config", "core.hooksPath", whole)
    assert run("git push origin x", root).returncode == 0
    assert run(f"git config core.hooksPath {whole}", root).returncode == 0


def test_a_full_hooks_path_to_any_other_folder_is_still_refused(tmp_path: Path) -> None:
    (tmp_path / "clone").mkdir()
    root = clone(tmp_path / "clone")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    assert run(f"git config core.hooksPath {elsewhere}", root).returncode == 2
    git(root, "config", "core.hooksPath", str(elsewhere))
    result = run("git push origin x", root)
    assert result.returncode == 2
    assert "git config core.hooksPath .githooks" in result.stderr


def test_a_push_from_a_clone_whose_hooks_are_off_is_refused_with_the_fix(tmp_path: Path) -> None:
    result = run("git push origin x", clone(tmp_path, hooks_on=False))
    assert result.returncode == 2
    assert "git config core.hooksPath .githooks" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "git stash push -u -m wip-tag",
        "git -C /tmp/w stash push -m wip-tag",
        "git stash push --no-verify",
    ],
)
def test_a_stash_push_is_not_a_push(tmp_path: Path, command: str) -> None:
    # Agents set work aside with `git stash push -u -m <tag>`: no remote, no hook.
    assert run(command, clone(tmp_path, hooks_on=False)).returncode == 0


def test_a_push_from_a_repo_without_the_hook_goes_ahead(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    assert run("git push origin x", tmp_path).returncode == 0
