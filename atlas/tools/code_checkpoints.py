"""Turn-level workspace snapshot and restore using isolated temporary git indexes (`write-tree`).

Snapshots and restores never touch `.git/index`, `HEAD`, stashes, or commit history: every index
operation runs against a temporary `GIT_INDEX_FILE` inside `tempfile.TemporaryDirectory()`."""

import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from atlas import paths

_GIT_TIMEOUT_S = 20.0
_TREE_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_MAX_UNTRACKED_PREVIEW_BYTES = 12_000
_MAX_UNTRACKED_PREVIEW_FILES = 6
_reading_or_restoring = threading.Lock()


def wait_for_checkpoint() -> None:
    """Called before Atlas itself changes a project's files, so no change starts halfway through a
    checkpoint or an undo, in this chat or another."""
    with _reading_or_restoring:
        pass


@dataclass(frozen=True)
class WorkspaceDiffSnapshot:
    """Read-only snapshot of current git status and unified diff for reviewer verification."""

    branch: str
    status_short: str
    diff: str
    truncated: bool = False


def _git_env(index_file: str | None = None) -> dict[str, str]:
    env = {
        **paths.program_environment(),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "LC_ALL": "C",
    }
    if index_file is not None:
        env["GIT_INDEX_FILE"] = index_file
    return env


def _git(root: Path, *args: str, index_file: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", "-c", "color.ui=never", *args],
        cwd=root,
        env=_git_env(index_file),
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=_GIT_TIMEOUT_S,
        check=False,
    )


def _git_bytes(
    root: Path, *args: str, index_file: str | None = None
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", "-c", "color.ui=never", *args],
        cwd=root,
        env=_git_env(index_file),
        shell=False,
        capture_output=True,
        timeout=_GIT_TIMEOUT_S,
        check=False,
    )


def _repo_root(workspace: str | Path) -> Path | None:
    try:
        candidate = paths.expand_user_path(workspace).resolve()
    except OSError:
        return None
    if not candidate.is_dir():
        return None
    try:
        top = _git(candidate, "rev-parse", "--show-toplevel")
    except (OSError, subprocess.SubprocessError):
        return None
    if top.returncode != 0 or not top.stdout.strip():
        return None
    try:
        resolved = Path(top.stdout.strip()).resolve()
    except OSError:
        return None
    return resolved if resolved.is_dir() else None


def snapshot_workspace(workspace: str | Path) -> str | None:
    """Snapshot the working tree of `workspace` into a git tree object via a temporary index.

    Returns the 40-character hex `tree_sha`, or `None` when `workspace` is not a git repository or
    git cannot produce a tree. Never modifies `.git/index` or `HEAD`.
    """
    with _reading_or_restoring:
        return _snapshot(workspace)


def _snapshot(workspace: str | Path) -> str | None:
    repo_root = _repo_root(workspace)
    if repo_root is None:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="atlas-ckpt-") as tmp_dir:
            tmp_index = str(Path(tmp_dir) / "index")
            has_head = _git(repo_root, "rev-parse", "--verify", "--quiet", "HEAD").returncode == 0
            if has_head:
                read_tree = _git(repo_root, "read-tree", "HEAD", index_file=tmp_index)
                if read_tree.returncode != 0:
                    return None
            added = _git(repo_root, "add", "-A", index_file=tmp_index)
            if added.returncode != 0:
                return None
            written = _git(repo_root, "write-tree", index_file=tmp_index)
            if written.returncode != 0:
                return None
            sha = written.stdout.strip()
            return sha if _TREE_SHA_RE.fullmatch(sha) else None
    except (OSError, subprocess.SubprocessError):
        return None


def _untracked_paths(raw_status: bytes) -> list[str]:
    """Parse `git status --porcelain=v1 -z -uall` output and return all `??` relative paths."""
    tokens = raw_status.split(b"\x00")
    untracked: list[str] = []
    idx = 0
    while idx < len(tokens):
        entry = tokens[idx]
        idx += 1
        if len(entry) < 4:
            continue
        code = entry[:2]
        rel = entry[3:].decode("utf-8", errors="surrogateescape")
        if code == b"??":
            untracked.append(rel)
        elif b"R" in code or b"C" in code:
            idx += 1
    return untracked


def _prune_empty_parents(start: Path, *, stop_at: Path) -> None:
    current = start
    while current != stop_at and current.is_relative_to(stop_at):
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent


def _remove_extra_path(repo_root: Path, rel_path: str) -> bool:
    rel = Path(rel_path)
    if rel.is_absolute() or ".git" in rel.parts or ".." in rel.parts:
        return False
    target = repo_root / rel
    try:
        if not target.parent.resolve().is_relative_to(repo_root):
            return False
    except OSError:
        return False
    if target.is_symlink() or target.is_file():
        target.unlink()
        _prune_empty_parents(target.parent, stop_at=repo_root)
        return True
    if target.is_dir():
        shutil.rmtree(target)
        _prune_empty_parents(target.parent, stop_at=repo_root)
        return True
    return False


def restore_workspace(workspace: str | Path, tree_sha: str) -> str:
    """Restore `workspace` to `tree_sha` without touching `HEAD` or `.git/index`.

    Removes non-ignored files absent from `tree_sha`, then checks out every entry of `tree_sha`
    using a temporary `GIT_INDEX_FILE`.
    """
    with _reading_or_restoring:
        return _restore(workspace, tree_sha)


def _restore(workspace: str | Path, tree_sha: str) -> str:
    if not _TREE_SHA_RE.fullmatch(tree_sha):
        raise ValueError(f"Invalid checkpoint tree SHA: {tree_sha!r}")
    repo_root = _repo_root(workspace)
    if repo_root is None:
        raise ValueError("Workspace is not inside a git repository.")
    obj_type = _git(repo_root, "cat-file", "-t", tree_sha)
    if obj_type.returncode != 0 or obj_type.stdout.strip() != "tree":
        raise ValueError(f"Checkpoint tree {tree_sha[:12]} is not available in git.")

    with tempfile.TemporaryDirectory(prefix="atlas-ckpt-") as tmp_dir:
        tmp_index = str(Path(tmp_dir) / "index")
        read_tree = _git(repo_root, "read-tree", tree_sha, index_file=tmp_index)
        if read_tree.returncode != 0:
            raise RuntimeError(read_tree.stderr.strip() or "git read-tree failed.")

        # Relative to the temporary index holding `tree_sha`, any non-ignored file in the working
        # tree that was not part of `tree_sha` reports as `??`.
        status = _git_bytes(
            repo_root, "status", "--porcelain=v1", "-z", "-uall", index_file=tmp_index
        )
        if status.returncode != 0:
            raise RuntimeError(
                status.stderr.decode("utf-8", errors="replace").strip() or "git status failed."
            )

        removed = 0
        for rel_path in _untracked_paths(status.stdout):
            if _remove_extra_path(repo_root, rel_path):
                removed += 1

        checkout = _git(repo_root, "checkout-index", "-a", "-f", index_file=tmp_index)
        if checkout.returncode != 0:
            raise RuntimeError(checkout.stderr.strip() or "git checkout-index failed.")

    if removed:
        return f"Restored workspace to tree {tree_sha[:12]} (removed {removed} added file(s))."
    return f"Restored workspace to tree {tree_sha[:12]}."


def _untracked_previews(repo_root: Path, status_text: str) -> str:
    sections: list[str] = []
    for line in status_text.splitlines():
        if not line.startswith("?? "):
            continue
        rel_str = line[3:].strip()
        if not rel_str or rel_str.startswith(".atlas-code/"):
            continue
        candidate = repo_root / rel_str
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(repo_root)
            if not resolved.is_file():
                continue
            raw = resolved.read_bytes()
        except (OSError, ValueError):
            continue
        if b"\x00" in raw[:4096]:
            continue
        body = raw[:_MAX_UNTRACKED_PREVIEW_BYTES].decode("utf-8", errors="replace")
        note = (
            "\n...[untracked file truncated]..." if len(raw) > _MAX_UNTRACKED_PREVIEW_BYTES else ""
        )
        sections.append(f"diff --git a/{rel_str} b/{rel_str}\nnew file\n{body}{note}")
        if len(sections) >= _MAX_UNTRACKED_PREVIEW_FILES:
            break
    return "\n\n".join(sections)


def workspace_diff_snapshot(
    workspace: str | Path, *, max_diff_chars: int = 48_000
) -> WorkspaceDiffSnapshot | None:
    """Read current git branch, short status, and unified diff (including staged + untracked files)
    without mutating git state; returns `None` outside a git repo."""
    repo_root = _repo_root(workspace)
    if repo_root is None:
        return None
    try:
        branch_proc = _git(repo_root, "rev-parse", "--abbrev-ref", "HEAD")
        branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else ""
        status_proc = _git(repo_root, "status", "--short")
        status_short = status_proc.stdout.rstrip() if status_proc.returncode == 0 else ""
        has_head = _git(repo_root, "rev-parse", "--verify", "--quiet", "HEAD").returncode == 0
        diff_args = (
            ("diff", "--no-ext-diff", "HEAD", "--", ".", ":!.atlas-code")
            if has_head
            else ("diff", "--no-ext-diff", "--", ".", ":!.atlas-code")
        )
        diff_proc = _git(repo_root, *diff_args)
        diff_parts = [
            part
            for part in (diff_proc.stdout.strip(), _untracked_previews(repo_root, status_short))
            if part
        ]
        combined = "\n\n".join(diff_parts)
    except (OSError, subprocess.SubprocessError):
        return None
    truncated = len(combined) > max_diff_chars
    if truncated:
        head = max_diff_chars * 3 // 4
        tail = max(0, max_diff_chars - head - 48)
        omitted = len(combined) - head - tail
        combined = f"{combined[:head]}\n...[diff omitted {omitted:,} chars]...\n{combined[-tail:]}"
    return WorkspaceDiffSnapshot(
        branch=branch,
        status_short=status_short,
        diff=combined,
        truncated=truncated,
    )
