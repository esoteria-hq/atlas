"""Tests for turn-level workspace snapshots and restores using temporary git indexes."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import BinaryIO

import pytest

from atlas import paths
from atlas.api import code_git_ops
from atlas.tools import code_checkpoint_index, code_checkpoints, code_local_exec
from atlas.tools.code_checkpoints import restore_workspace, snapshot_workspace
from tests.waits import HANG_GUARD, quiet_for


@pytest.fixture(autouse=True)
def _own_git_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No git settings but the test's own: a git-lfs set up for the whole computer would run in
    place of a test's filter."""
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    environment = paths.program_environment
    monkeypatch.setattr(
        paths, "program_environment", lambda: {**environment(), "GIT_CONFIG_NOSYSTEM": "1"}
    )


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


def _full_read(repo: Path, scratch: Path) -> str:
    """The tree of every file read afresh: `HEAD` in a new index, then `git add -A`."""
    env = {**os.environ, "GIT_INDEX_FILE": str(scratch), "GIT_CONFIG_COUNT": "0"}
    for args in (["read-tree", "HEAD"], ["add", "-A"], ["write-tree"]):
        done = subprocess.run(
            ["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True
        )
    return done.stdout.strip()


def _commit(repo: Path, message: str = "more") -> None:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)


def _settle(repo: Path) -> None:
    """Give every file an old time that the repository's index has on record."""
    for path in repo.rglob("*"):
        if ".git" not in path.parts and path.is_file():
            os.utime(path, (1_700_000_000, 1_700_000_000))
    _git(repo, "update-index", "-q", "--refresh")
    _index_written_later(repo)


def _index_written_later(repo: Path) -> None:
    """Date the index after the files it records, as it is once a second has passed."""
    later = time.time() + 60
    os.utime(repo / ".git" / "index", (later, later))


def _rewrite_keeping_its_time(path: Path, content: bytes) -> None:
    before = path.stat()
    assert len(content) == before.st_size
    time.sleep(1.1)
    path.write_bytes(content)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


def _assume_unchanged(repo: Path) -> None:
    _git(repo, "update-index", "--assume-unchanged", "kept.txt")
    _index_written_later(repo)
    (repo / "kept.txt").write_text("hidden edit\n", encoding="utf-8")


def _skip_worktree(repo: Path) -> None:
    _git(repo, "update-index", "--skip-worktree", "kept.txt")
    _index_written_later(repo)
    (repo / "kept.txt").write_text("hidden edit\n", encoding="utf-8")


def _same_second_and_size(repo: Path) -> None:
    (repo / "kept.txt").write_text("v2\n", encoding="utf-8")
    _git(repo, "add", "kept.txt")
    _git(repo, "commit", "-q", "-m", "v2")
    (repo / "kept.txt").write_text("v3\n", encoding="utf-8")


def _old_time_put_back(repo: Path) -> None:
    _git(repo, "config", "core.trustctime", "false")
    _rewrite_keeping_its_time(repo / "kept.txt", b"v9\n")


def _old_time_put_back_minimal_stat(repo: Path) -> None:
    _git(repo, "config", "core.checkStat", "minimal")
    _rewrite_keeping_its_time(repo / "kept.txt", b"v9\n")


def _old_time_put_back_within_the_second(repo: Path) -> None:
    kept = repo / "kept.txt"
    _settle(repo)
    recorded = kept.stat()
    os.utime(repo / ".git" / "index", (recorded.st_ctime, recorded.st_ctime))
    kept.write_bytes(b"v9\n")
    os.utime(kept, ns=(recorded.st_atime_ns, recorded.st_mtime_ns))


def _use_lfs_filter(repo: Path, clean: str) -> None:
    _git(repo, "config", "filter.lfs.clean", clean)
    _git(repo, "config", "filter.lfs.smudge", "cat")


def _old_time_put_back_before_a_later_git_write(repo: Path) -> None:
    _old_time_put_back_within_the_second(repo)
    (repo / "later.txt").write_text("later\n", encoding="utf-8")
    _git(repo, "add", "later.txt")
    _index_written_later(repo)


def _submodule(repo: Path) -> None:
    inner = _make_repo(repo / "inner")
    _commit(repo)
    (inner / "kept.txt").write_text("moved on\n", encoding="utf-8")
    _commit(inner)


def _autocrlf(repo: Path) -> None:
    (repo / "dos.txt").write_bytes(b"one\r\n")
    _commit(repo)
    _git(repo, "config", "core.autocrlf", "input")
    _settle(repo)


def _shrinking_filter_dropped(repo: Path) -> None:
    _use_lfs_filter(repo, "cut -c1-3")
    (repo / ".gitattributes").write_text("*.bin filter=lfs\n", encoding="utf-8")
    (repo / "big.bin").write_text("the whole file\n", encoding="utf-8")
    _commit(repo)
    _settle(repo)
    (repo / ".gitattributes").write_text("\n", encoding="utf-8")
    _commit(repo)
    _index_written_later(repo)


def _same_size_filter_dropped(repo: Path) -> None:
    _git(repo, "config", "filter.upper.clean", "tr a-z A-Z")
    (repo / ".gitattributes").write_text("*.up filter=upper\n", encoding="utf-8")
    (repo / "word.up").write_text("word\n", encoding="utf-8")
    _commit(repo)
    _settle(repo)
    (repo / ".gitattributes").write_text("\n", encoding="utf-8")
    _commit(repo)
    _index_written_later(repo)


def _line_ending_rule_added(repo: Path) -> None:
    (repo / "dos.txt").write_bytes(b"one\r\ntwo\r\n")
    _commit(repo)
    _settle(repo)
    (repo / "nested" / ".gitattributes").write_text("* text\n", encoding="utf-8")
    (repo / ".gitattributes").write_text("*.txt text\n", encoding="utf-8")


def _tracked_but_ignored(repo: Path) -> None:
    (repo / "tracked.log").write_text("1\n", encoding="utf-8")
    (repo / "staged.log").write_text("1\n", encoding="utf-8")
    _git(repo, "add", "-f", "tracked.log")
    _git(repo, "commit", "-q", "-m", "log")
    _git(repo, "add", "-f", "staged.log")
    (repo / "tracked.log").write_text("22\n", encoding="utf-8")


def _intent_to_add(repo: Path) -> None:
    (repo / "later.txt").write_text("later\n", encoding="utf-8")
    _git(repo, "add", "-N", "later.txt")


def _conflict(repo: Path) -> None:
    _git(repo, "checkout", "-q", "-b", "other")
    (repo / "kept.txt").write_text("theirs\n", encoding="utf-8")
    _commit(repo)
    _git(repo, "checkout", "-q", "main")
    (repo / "kept.txt").write_text("ours\n", encoding="utf-8")
    _commit(repo)
    subprocess.run(["git", "merge", "-q", "other"], cwd=repo, check=False, capture_output=True)
    assert "UU kept.txt" in _git(repo, "status", "--short")


def _sparse(repo: Path) -> None:
    (repo / "outside").mkdir()
    (repo / "outside" / "far.txt").write_text("far\n", encoding="utf-8")
    _commit(repo)
    _git(repo, "sparse-checkout", "set", "nested")
    (repo / "nested" / "file.txt").write_text("edit\n", encoding="utf-8")


def _split_index(repo: Path) -> None:
    _git(repo, "config", "core.splitIndex", "true")
    _git(repo, "update-index", "--split-index")
    (repo / "kept.txt").write_text("edit\n", encoding="utf-8")


def _split_index_lost(repo: Path) -> None:
    _git(repo, "config", "core.splitIndex", "true")
    _missing_index(repo)


def _corrupt_index(repo: Path) -> None:
    (repo / ".git" / "index").write_bytes(b"not an index")


def _missing_index(repo: Path) -> None:
    (repo / ".git" / "index").unlink()


@pytest.mark.parametrize(
    "disturb",
    [
        _assume_unchanged,
        _skip_worktree,
        _same_second_and_size,
        _old_time_put_back,
        _old_time_put_back_minimal_stat,
        _old_time_put_back_within_the_second,
        _old_time_put_back_before_a_later_git_write,
        _submodule,
        _autocrlf,
        _shrinking_filter_dropped,
        _same_size_filter_dropped,
        _line_ending_rule_added,
        _tracked_but_ignored,
        _intent_to_add,
        _conflict,
        _sparse,
        _split_index,
        _split_index_lost,
        _corrupt_index,
        _missing_index,
    ],
)
def test_snapshot_matches_a_full_read_and_leaves_git_alone(
    disturb: Callable[[Path], None], tmp_path: Path
) -> None:
    repo = _make_repo(tmp_path / "repo")
    _settle(repo)
    disturb(repo)
    index = repo / ".git" / "index"
    index_before = index.read_bytes() if index.exists() else None
    git_files_before = {path.name for path in (repo / ".git").iterdir()}

    tree_sha = snapshot_workspace(repo)

    assert {path.name for path in (repo / ".git").iterdir()} == git_files_before
    assert (index.read_bytes() if index.exists() else None) == index_before
    assert tree_sha == _full_read(repo, tmp_path / "scratch-index")


def test_restore_brings_back_an_edit_the_repository_hides(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path / "repo")
    _assume_unchanged(repo)
    tree_sha = snapshot_workspace(repo)
    assert tree_sha is not None

    (repo / "kept.txt").write_text("the turn's edit\n", encoding="utf-8")
    restore_workspace(repo, tree_sha)

    assert (repo / "kept.txt").read_text(encoding="utf-8") == "hidden edit\n"


def test_snapshot_keeps_a_file_that_a_personal_filter_changed(tmp_path: Path) -> None:
    (tmp_path / ".gitconfig").write_text(
        f'[filter "upper"]\n\tclean = tr a-z A-Z\n[core]\n\tattributesFile = {tmp_path}/rules\n',
        encoding="utf-8",
    )
    (tmp_path / "rules").write_text("*.up filter=upper\n", encoding="utf-8")
    repo = _make_repo(tmp_path / "repo")
    (repo / "word.up").write_text("word\n", encoding="utf-8")
    _commit(repo)
    assert _git(repo, "show", "HEAD:word.up") == "WORD"
    _settle(repo)
    tree_sha = snapshot_workspace(repo)
    assert tree_sha is not None

    (repo / "word.up").write_text("gone\n", encoding="utf-8")
    restore_workspace(repo, tree_sha)

    assert (repo / "word.up").read_text(encoding="utf-8") == "word\n"


def test_a_drive_with_no_change_time_vouches_for_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    coarse = 1_700_000_000_120_000_000
    stat = SimpleNamespace(st_ctime_ns=coarse, st_mtime_ns=coarse, st_size=4)

    def lstat(path: bytes) -> SimpleNamespace:
        return stat

    monkeypatch.setattr(os, "lstat", lstat)
    assert not code_checkpoint_index.is_as_recorded(b"a.txt", coarse, coarse, 4)

    stat.st_ctime_ns += 1
    assert code_checkpoint_index.is_as_recorded(b"a.txt", coarse + 1, coarse, 4)


def test_snapshot_survives_the_index_being_replaced_while_it_is_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_repo(tmp_path / "repo")
    _settle(repo)
    copy = shutil.copyfileobj

    def replaced_meanwhile(source: BinaryIO, target: BinaryIO) -> None:
        (repo / "kept.txt").write_text("v2\n", encoding="utf-8")
        _git(repo, "add", "kept.txt")
        copy(source, target)
        (repo / "kept.txt").write_text("v3\n", encoding="utf-8")

    monkeypatch.setattr(code_checkpoint_index.shutil, "copyfileobj", replaced_meanwhile)
    tree_sha = snapshot_workspace(repo)

    assert tree_sha == _full_read(repo, tmp_path / "scratch-index")


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps no change time, so every file is read")
def test_snapshot_reads_only_the_files_that_may_have_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_repo(tmp_path / "repo")
    log = tmp_path / "read.log"
    _use_lfs_filter(repo, f"echo %f >> {log}; cat")
    monkeypatch.setattr(code_checkpoint_index, "_CONVERTED_PATHS", (":(exclude)*",))
    (repo / ".gitattributes").write_text("*.txt filter=lfs\n", encoding="utf-8")
    _commit(repo)
    _settle(repo)
    (repo / "kept.txt").write_text("edited\n", encoding="utf-8")
    log.unlink()

    assert snapshot_workspace(repo) is not None

    assert set(log.read_text(encoding="utf-8").split()) == {"kept.txt"}
