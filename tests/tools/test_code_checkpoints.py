"""Tests for turn-level workspace snapshots and restores using temporary git indexes."""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from atlas.api import code_git_ops
from atlas.tools import code_checkpoints, code_local_exec
from atlas.tools.code_checkpoints import restore_workspace, snapshot_workspace
from tests.waits import HANG_GUARD, quiet_for


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        shell=False,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def _make_repo(root: Path) -> Path:
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "dev@example.com")
    _git(root, "config", "user.name", "Dev")
    (root / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (root / "kept.txt").write_text("v1\n", encoding="utf-8")
    (root / "nested").mkdir()
    (root / "nested" / "file.txt").write_text("nested-v1\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "initial")
    return root.resolve()


def test_snapshot_preserves_real_index_and_staged_changes(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path / "repo")
    (repo / "staged.txt").write_text("staged-content\n", encoding="utf-8")
    _git(repo, "add", "staged.txt")
    (repo / "untracked.txt").write_text("untracked-content\n", encoding="utf-8")

    index_before = (repo / ".git" / "index").read_bytes()
    head_before = _git(repo, "rev-parse", "HEAD")
    staged_before = _git(repo, "diff", "--cached", "--name-only")

    tree_sha = snapshot_workspace(repo)

    assert tree_sha is not None and len(tree_sha) == 40
    assert (repo / ".git" / "index").read_bytes() == index_before
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert _git(repo, "diff", "--cached", "--name-only") == staged_before
    assert _git(repo, "cat-file", "-t", tree_sha) == "tree"


def test_restore_reverts_edits_additions_and_deletions_without_touching_head_or_ignored(
    tmp_path: Path,
) -> None:
    repo = _make_repo(tmp_path / "repo")
    (repo / "untracked_before.txt").write_text("keep-me\n", encoding="utf-8")
    (repo / "kept.txt").write_text("dirty-before-turn\n", encoding="utf-8")

    tree_sha = snapshot_workspace(repo)
    assert tree_sha is not None

    head_before = _git(repo, "rev-parse", "HEAD")
    index_before = (repo / ".git" / "index").read_bytes()

    (repo / "kept.txt").write_text("broken-during-turn\n", encoding="utf-8")
    (repo / "nested" / "file.txt").unlink()
    (repo / "untracked_before.txt").unlink()
    (repo / "brand_new.txt").write_text("should-be-removed\n", encoding="utf-8")
    (repo / "added_dir" / "deep").mkdir(parents=True)
    (repo / "added_dir" / "deep" / "extra.txt").write_text("remove-dir-too\n", encoding="utf-8")
    (repo / "debug.log").write_text("ignored-file-stays\n", encoding="utf-8")

    summary = restore_workspace(repo, tree_sha)

    assert tree_sha[:12] in summary
    assert (repo / "kept.txt").read_text(encoding="utf-8") == "dirty-before-turn\n"
    assert (repo / "nested" / "file.txt").read_text(encoding="utf-8") == "nested-v1\n"
    assert (repo / "untracked_before.txt").read_text(encoding="utf-8") == "keep-me\n"
    assert not (repo / "brand_new.txt").exists()
    assert not (repo / "added_dir").exists()
    assert (repo / "debug.log").read_text(encoding="utf-8") == "ignored-file-stays\n"
    assert _git(repo, "rev-parse", "HEAD") == head_before
    assert (repo / ".git" / "index").read_bytes() == index_before


def test_snapshot_returns_none_for_non_git_folder(tmp_path: Path) -> None:
    plain = tmp_path / "not_a_repo"
    plain.mkdir()
    (plain / "note.txt").write_text("hello\n", encoding="utf-8")

    assert snapshot_workspace(plain) is None


def test_snapshot_and_restore_work_before_first_commit(tmp_path: Path) -> None:
    repo = tmp_path / "unborn"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "draft.txt").write_text("initial\n", encoding="utf-8")

    tree_sha = snapshot_workspace(repo)
    assert tree_sha is not None

    (repo / "draft.txt").write_text("changed\n", encoding="utf-8")
    (repo / "extra.txt").write_text("extra\n", encoding="utf-8")

    restore_workspace(repo, tree_sha)

    assert (repo / "draft.txt").read_text(encoding="utf-8") == "initial\n"
    assert not (repo / "extra.txt").exists()


def test_restore_rejects_invalid_or_unknown_tree_sha(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path / "repo")

    with pytest.raises(ValueError, match="Invalid checkpoint tree SHA"):
        restore_workspace(repo, "not-a-sha")

    with pytest.raises(ValueError, match="not available in git"):
        restore_workspace(repo, "0" * 40)


def _undo(repo: Path, saved: str) -> None:
    restore_workspace(repo, saved)


def _agent_writes(repo: Path, saved: str) -> None:
    code_local_exec.write_file(repo, "kept.txt", content="v1\n")


def _agent_edits(repo: Path, saved: str) -> None:
    request = code_local_exec.EditRequest(old_string="mine", new_string="v1")
    code_local_exec.edit_file(repo, "kept.txt", request)


def _user_reverts(repo: Path, saved: str) -> None:
    code_git_ops.git_action(str(repo), "revert", code_git_ops.GitActionOptions(paths=["kept.txt"]))


@pytest.mark.parametrize("change", [_undo, _agent_writes, _agent_edits, _user_reverts])
def test_atlas_changes_no_file_while_a_checkpoint_is_taken(
    change: Callable[[Path, str], None], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_repo(tmp_path / "repo")
    saved = snapshot_workspace(repo)
    assert saved is not None
    kept = repo / "kept.txt"
    kept.write_text("mine\n", encoding="utf-8")
    taking, go_on = threading.Event(), threading.Event()
    repo_root = code_checkpoints._repo_root  # pyright: ignore[reportPrivateUsage] - holds a checkpoint midway

    def held(workspace: str | Path) -> Path | None:
        if threading.current_thread().name.startswith("checkpoint"):
            taking.set()
            assert go_on.wait(HANG_GUARD)
        return repo_root(workspace)

    monkeypatch.setattr(code_checkpoints, "_repo_root", held)
    with (
        ThreadPoolExecutor(1, thread_name_prefix="checkpoint") as checkpoint,
        ThreadPoolExecutor(1, thread_name_prefix="change") as other,
    ):
        taken = checkpoint.submit(snapshot_workspace, repo)
        assert taking.wait(HANG_GUARD)
        changed = other.submit(change, repo, saved)
        early = not quiet_for(0.5, lambda: kept.read_text(encoding="utf-8") != "mine\n")
        go_on.set()
        tree_sha = taken.result(HANG_GUARD)
        changed.result(HANG_GUARD)

    assert not early
    assert kept.read_text(encoding="utf-8") == "v1\n"
    assert tree_sha is not None
    assert _git(repo, "show", f"{tree_sha}:kept.txt") == "mine"


def test_workspace_diff_snapshot_preserves_unstaged_status_leading_space(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path / "repo")
    (repo / "kept.txt").write_text("v2\n", encoding="utf-8")

    snapshot = code_checkpoints.workspace_diff_snapshot(repo)

    assert snapshot is not None
    assert snapshot.status_short == " M kept.txt"
