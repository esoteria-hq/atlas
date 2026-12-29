"""Git worktree creation and lifecycle finalization for isolated Atlas Code Task subagents."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from atlas import paths

_GIT_TIMEOUT_S = 20.0
_WORKTREES_DIR_NAME = ".atlas-worktrees"
_MAX_SLUG_CHARS = 24
_MAX_SUMMARY_FILES = 8
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class IsolatedWorktree:
    """Metadata for a git worktree created for an isolated Atlas Code subagent."""

    parent_workspace: str
    worktree_path: str
    branch: str
    base_head: str


@dataclass(frozen=True)
class WorktreeOutcome:
    """Finalization outcome for an isolated Atlas Code subagent worktree."""

    worktree_path: str
    branch: str
    changed: bool
    cleaned: bool
    summary: str


def _git_env() -> dict[str, str]:
    return {
        **paths.program_environment(),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "LC_ALL": "C",
    }


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotePath=false", "-c", "color.ui=never", *args],
        cwd=root,
        env=_git_env(),
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=_GIT_TIMEOUT_S,
        check=False,
    )


def _slugify(text: str, *, fallback: str, max_chars: int = _MAX_SLUG_CHARS) -> str:
    cleaned = _NON_ALNUM_RE.sub("-", text.lower()).strip("-")
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip("-")
    return cleaned or fallback


def _resolve_repo_root(workspace: str | Path) -> Path:
    candidate = paths.expand_user_path(workspace).resolve()
    if not candidate.is_dir():
        raise ValueError(f"Workspace does not exist or is not a directory: {candidate}")
    top = _git(candidate, "rev-parse", "--show-toplevel")
    if top.returncode != 0 or not top.stdout.strip():
        raise ValueError(f"Workspace is not inside a git repository: {candidate}")
    repo_root = Path(top.stdout.strip()).resolve()
    if not repo_root.is_dir():
        raise ValueError(f"Resolved git repository root is not a directory: {repo_root}")
    return repo_root


def create_task_worktree(
    parent_workspace: str | Path,
    description: str,
    token: str,
) -> IsolatedWorktree:
    """Create a sibling git worktree and branch from `HEAD` for an isolated Task subagent."""
    repo_root = _resolve_repo_root(parent_workspace)
    head_proc = _git(repo_root, "rev-parse", "--verify", "HEAD")
    base_head = head_proc.stdout.strip()
    if head_proc.returncode != 0 or not base_head:
        raise ValueError("Git repository has no valid HEAD commit to branch from.")

    slug = _slugify(description, fallback="task")
    suffix = _slugify(token[:8], fallback="worktree", max_chars=8)
    branch = f"atlas/task-{slug}-{suffix}"
    worktrees_dir = repo_root.parent / _WORKTREES_DIR_NAME
    worktrees_dir.mkdir(parents=True, exist_ok=True)
    dest = worktrees_dir / f"{repo_root.name}-{slug}-{suffix}"

    added = _git(repo_root, "worktree", "add", "-b", branch, str(dest), "HEAD")
    if added.returncode != 0:
        detail = added.stderr.strip() or added.stdout.strip() or "git worktree add failed."
        raise RuntimeError(detail)

    return IsolatedWorktree(
        parent_workspace=str(repo_root),
        worktree_path=str(dest.resolve()),
        branch=branch,
        base_head=base_head,
    )


def _changed_files(status_lines: list[str]) -> list[str]:
    files: list[str] = []
    for line in status_lines:
        path_text = line[3:].strip() if len(line) > 3 else line.strip()
        if path_text:
            files.append(path_text)
    return files


def _build_change_summary(wt_path: Path, base_head: str, status_lines: list[str]) -> str:
    parts: list[str] = []
    rev_count = _git(wt_path, "rev-list", "--count", f"{base_head}..HEAD")
    commits_ahead = int(rev_count.stdout.strip()) if rev_count.returncode == 0 else 0
    if commits_ahead > 0:
        noun = "commit" if commits_ahead == 1 else "commits"
        stat = _git(wt_path, "diff", "--shortstat", f"{base_head}..HEAD")
        stat_text = stat.stdout.strip() if stat.returncode == 0 else ""
        parts.append(
            f"{commits_ahead} {noun} ahead of base ({stat_text})"
            if stat_text
            else f"{commits_ahead} {noun} ahead of base"
        )
    if status_lines:
        files = _changed_files(status_lines)
        shown = ", ".join(files[:_MAX_SUMMARY_FILES])
        extra = (
            f" (+{len(files) - _MAX_SUMMARY_FILES} more)" if len(files) > _MAX_SUMMARY_FILES else ""
        )
        parts.append(f"uncommitted changes in {len(files)} file(s): {shown}{extra}")
    return "; ".join(parts) if parts else "Worktree has changes."


def finalize_task_worktree(
    parent_workspace: str | Path,
    worktree_path: str | Path,
    branch: str,
    base_head: str,
) -> WorktreeOutcome:
    """Clean up an unchanged isolated worktree, or keep and summarize a modified one."""
    parent_root = paths.expand_user_path(parent_workspace).resolve()
    wt_path = paths.expand_user_path(worktree_path).resolve()
    if not wt_path.exists():
        return WorktreeOutcome(
            worktree_path=str(wt_path),
            branch=branch,
            changed=False,
            cleaned=True,
            summary="Worktree already removed.",
        )

    status_proc = _git(wt_path, "status", "--porcelain")
    head_proc = _git(wt_path, "rev-parse", "HEAD")
    if status_proc.returncode != 0 or head_proc.returncode != 0:
        detail = (
            status_proc.stderr.strip()
            or head_proc.stderr.strip()
            or status_proc.stdout.strip()
            or head_proc.stdout.strip()
            or "git check failed."
        )
        return WorktreeOutcome(
            worktree_path=str(wt_path),
            branch=branch,
            changed=True,
            cleaned=False,
            summary=f"Could not verify worktree status: {detail}",
        )
    status_lines = [line for line in status_proc.stdout.splitlines() if line.strip()]
    current_head = head_proc.stdout.strip()

    if not status_lines and base_head and current_head == base_head:
        removed = _git(parent_root, "worktree", "remove", "--force", str(wt_path))
        if removed.returncode != 0 or wt_path.exists():
            detail = (
                removed.stderr.strip() or removed.stdout.strip() or "git worktree remove failed."
            )
            return WorktreeOutcome(
                worktree_path=str(wt_path),
                branch=branch,
                changed=False,
                cleaned=False,
                summary=f"No changes made, but failed to remove temporary worktree: {detail}",
            )
        deleted_branch = _git(parent_root, "branch", "-D", branch)
        if deleted_branch.returncode != 0:
            detail = (
                deleted_branch.stderr.strip()
                or deleted_branch.stdout.strip()
                or "git branch -D failed."
            )
            return WorktreeOutcome(
                worktree_path=str(wt_path),
                branch=branch,
                changed=False,
                cleaned=False,
                summary=f"Removed temporary worktree, but failed to delete branch: {detail}",
            )
        return WorktreeOutcome(
            worktree_path=str(wt_path),
            branch=branch,
            changed=False,
            cleaned=True,
            summary="No changes made; removed temporary worktree.",
        )

    return WorktreeOutcome(
        worktree_path=str(wt_path),
        branch=branch,
        changed=True,
        cleaned=False,
        summary=_build_change_summary(wt_path, base_head, status_lines),
    )
