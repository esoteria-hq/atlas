"""Unit tests for isolated git worktree creation and cleanup for Atlas Code Task subagents."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from atlas.tools.code_worktree_tasks import create_task_worktree, finalize_task_worktree


def _init_repo(root: Path) -> str:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Atlas Dev"], cwd=root, check=True)
    (root / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=root, check=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return head.stdout.strip()


def _branch_exists(root: Path, branch: str) -> bool:
    check = subprocess.run(
        ["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
        cwd=root,
        check=False,
    )
    return check.returncode == 0


def test_create_and_auto_clean_unchanged_worktree(tmp_path: Path) -> None:
    repo = tmp_path / "widget"
    base_head = _init_repo(repo)

    wt = create_task_worktree(repo, "Refactor Auth Flow!", "abcdef1234567890")

    wt_path = Path(wt.worktree_path)
    assert wt.parent_workspace == str(repo.resolve())
    assert wt.base_head == base_head
    assert wt.branch == "atlas/task-refactor-auth-flow-abcdef12"
    assert wt_path.parent == (tmp_path / ".atlas-worktrees").resolve()
    assert wt_path.name == "widget-refactor-auth-flow-abcdef12"
    assert (wt_path / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert _branch_exists(repo, wt.branch)

    outcome = finalize_task_worktree(wt.parent_workspace, wt.worktree_path, wt.branch, wt.base_head)

    assert outcome.changed is False
    assert outcome.cleaned is True
    assert "No changes made" in outcome.summary
    assert not wt_path.exists()
    assert not _branch_exists(repo, wt.branch)


def test_finalize_preserves_worktree_with_uncommitted_edits(tmp_path: Path) -> None:
    repo = tmp_path / "widget"
    _init_repo(repo)
    wt = create_task_worktree(repo, "Fix parser", "112233445566")
    wt_path = Path(wt.worktree_path)
    (wt_path / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    (wt_path / "extra.py").write_text("NEW = True\n", encoding="utf-8")

    outcome = finalize_task_worktree(wt.parent_workspace, wt.worktree_path, wt.branch, wt.base_head)

    assert outcome.changed is True
    assert outcome.cleaned is False
    assert "app.py" in outcome.summary
    assert "extra.py" in outcome.summary
    assert wt_path.exists()
    assert _branch_exists(repo, wt.branch)
    assert (repo / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert not (repo / "extra.py").exists()


def test_finalize_preserves_worktree_with_new_commits(tmp_path: Path) -> None:
    repo = tmp_path / "widget"
    _init_repo(repo)
    wt = create_task_worktree(repo, "Add endpoint", "998877665544")
    wt_path = Path(wt.worktree_path)
    (wt_path / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=wt_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "update value"], cwd=wt_path, check=True)

    outcome = finalize_task_worktree(wt.parent_workspace, wt.worktree_path, wt.branch, wt.base_head)

    assert outcome.changed is True
    assert outcome.cleaned is False
    assert "1 commit ahead of base" in outcome.summary
    assert wt_path.exists()
    assert _branch_exists(repo, wt.branch)
    assert (repo / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"


def test_create_task_worktree_rejects_non_git_folder(tmp_path: Path) -> None:
    plain = tmp_path / "not-a-repo"
    plain.mkdir()

    with pytest.raises(ValueError, match="not inside a git repository"):
        create_task_worktree(plain, "Edit", "deadbeef")


def test_finalize_preserves_worktree_when_git_status_fails(tmp_path: Path) -> None:
    repo = tmp_path / "widget"
    _init_repo(repo)
    wt = create_task_worktree(repo, "Corrupt index", "deadbeef1234")
    wt_path = Path(wt.worktree_path)
    (wt_path / "app.py").write_text("VALUE = 777\n", encoding="utf-8")
    gitdir_line = (wt_path / ".git").read_text(encoding="utf-8").strip()
    gitdir = Path(gitdir_line.removeprefix("gitdir:").strip())
    (gitdir / "index").write_bytes(b"corrupt-index-bytes")

    outcome = finalize_task_worktree(wt.parent_workspace, wt.worktree_path, wt.branch, wt.base_head)

    assert outcome.changed is True
    assert outcome.cleaned is False
    assert "Could not verify worktree status" in outcome.summary
    assert wt_path.exists()
    assert (wt_path / "app.py").read_text(encoding="utf-8") == "VALUE = 777\n"
    assert _branch_exists(repo, wt.branch)


def test_finalize_keeps_branch_and_reports_uncleaned_when_remove_fails(tmp_path: Path) -> None:
    repo = tmp_path / "widget"
    _init_repo(repo)
    wt = create_task_worktree(repo, "Locked worktree", "cafebabe5678")
    wt_path = Path(wt.worktree_path)
    subprocess.run(["git", "worktree", "lock", str(wt_path)], cwd=repo, check=True)

    outcome = finalize_task_worktree(wt.parent_workspace, wt.worktree_path, wt.branch, wt.base_head)

    assert outcome.cleaned is False
    assert wt_path.exists()
    assert _branch_exists(repo, wt.branch)
