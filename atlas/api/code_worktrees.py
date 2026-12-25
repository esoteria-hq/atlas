"""Shared sibling git worktree creation, branch naming, and local summary helpers for Atlas Code.

Used by both `/ws` (`code_session_handlers.py`) and Teammate-delegated Atlas Code launches
(`teammate_code_sessions.py`) so local and remote worktree isolation behave identically.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import os
import re
import secrets
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path, PurePosixPath

from pydantic import ValidationError

from atlas.api import code_git_ops
from atlas.api.code_git_handlers import remote_device
from atlas.api.code_git_ops import GitOpError, WorkspaceIdentity
from atlas.api.contracts.code_tools import CodeGitActionParams, CodeGitActionResult
from atlas.devices.devices import NotAnswered, Refused
from atlas.tools.services import DeviceLine

WORKTREES_DIR = ".atlas-worktrees"
_SLUG_UNSAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")
_BRANCH_UNSAFE_RE = re.compile(r"[^a-z0-9]+")
_BRANCH_SLUG_MAX = 40
_PR_URL_RE = re.compile(r"https?://[^\s<>)\"'\]`]+/pull/\d+")
_COMMIT_LOG_TIMEOUT_S = 3.0
_GIT_ENV_EXTRA = {"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}

type RemoteGitAction = Callable[[str, CodeGitActionParams], Awaitable[CodeGitActionResult]]


class WorktreeError(ValueError):
    """Raised when an isolated git worktree cannot be named or created."""


@dataclasses.dataclass(frozen=True)
class _WorktreeTarget:
    """Branch and relative sibling path for a newly created isolated session worktree."""

    branch: str
    rel_path: str


def _worktree_slug(raw: str, *, fallback: str) -> str:
    return _SLUG_UNSAFE_RE.sub("-", raw.strip()).strip("-.") or fallback


def derive_branch_name(title: str | None) -> str:
    """Derive a readable `atlas/<slug>-<hex>` branch name from a task title, or `atlas/<hex>`."""
    token = secrets.token_hex(3)
    raw_slug = _BRANCH_UNSAFE_RE.sub("-", (title or "").lower()).strip("-")
    slug = raw_slug[:_BRANCH_SLUG_MAX].rstrip("-")
    return f"atlas/{slug}-{token}" if slug else f"atlas/{token}"


def _worktree_target(workspace: WorkspaceIdentity, worktree_name: str | None) -> _WorktreeTarget:
    repo_part = workspace.repo.rstrip("/").rsplit("/", 1)[-1] if workspace.repo else ""
    root_posix = PurePosixPath(workspace.root.replace("\\", "/"))
    repo_slug = _worktree_slug(repo_part or root_posix.name, fallback="repo")
    if worktree_name is not None:
        cleaned = worktree_name.strip()
        if not cleaned:
            raise WorktreeError("Worktree name must be non-empty.")
        branch = cleaned
        suffix = _worktree_slug(cleaned, fallback="worktree")
    else:
        token = secrets.token_hex(3)
        branch = f"atlas/{token}"
        suffix = token
    folder = f"{repo_slug}-{suffix}"
    # When branching from an existing sibling under `.atlas-worktrees`, place the new one beside it
    # instead of nesting `.atlas-worktrees/.atlas-worktrees`.
    rel_path = folder if root_posix.parent.name == WORKTREES_DIR else f"{WORKTREES_DIR}/{folder}"
    return _WorktreeTarget(branch=branch, rel_path=rel_path)


def _canonical_local_repo(workspace: WorkspaceIdentity) -> str:
    """Keep the main worktree's folder name as the repo label when a workspace has no origin."""
    if "/" in workspace.repo:
        return workspace.repo
    with contextlib.suppress(GitOpError, OSError):
        listed = code_git_ops.git_worktrees(workspace.root)
        main_wt = next((entry for entry in listed.worktrees if entry.is_main), None)
        if main_wt is not None and main_wt.path:
            return Path(main_wt.path).name
    return workspace.repo


async def create_worktree(
    workspace: WorkspaceIdentity,
    *,
    device_id: str | None,
    worktree_name: str | None,
    ask_device: RemoteGitAction | None = None,
) -> WorkspaceIdentity:
    """Create a sibling git worktree under `.atlas-worktrees`, locally or on `device_id`."""
    device = remote_device(device_id)
    if device is None:
        canonical_repo = await asyncio.to_thread(_canonical_local_repo, workspace)
        workspace = dataclasses.replace(workspace, repo=canonical_repo)
    target = _worktree_target(workspace, worktree_name)
    if device is None:
        try:
            result = await asyncio.to_thread(
                code_git_ops.git_action,
                workspace.root,
                "worktree_create",
                code_git_ops.GitActionOptions(
                    branch=target.branch,
                    worktree_path=target.rel_path,
                ),
            )
        except GitOpError as error:
            raise WorktreeError(str(error)) from None
    else:
        if ask_device is None:
            raise WorktreeError("Remote desktop devices are unavailable on this surface.")
        result = await ask_device(
            device,
            CodeGitActionParams(
                workspace=workspace.root,
                action="worktree_create",
                branch=target.branch,
                worktree_path=target.rel_path,
            ),
        )
    if not result.ok or not result.worktree_path:
        raise WorktreeError(
            result.summary or "Atlas couldn't create a git worktree for this workspace."
        )
    return WorkspaceIdentity(
        root=result.worktree_path,
        branch=result.branch or target.branch,
        repo=workspace.repo,
    )


async def create_worktree_for_device_line(
    devices: DeviceLine | None,
    workspace: WorkspaceIdentity,
    *,
    device_id: str | None,
    worktree_name: str | None,
    timeout_s: float = 30.0,
) -> WorkspaceIdentity:
    """Create a sibling worktree using a `DeviceLine` when `device_id` targets a remote machine."""

    async def _ask_remote(device: str, params: CodeGitActionParams) -> CodeGitActionResult:
        if devices is None:
            raise WorktreeError("Remote desktop devices are unavailable on this surface.")
        try:
            answered = await devices.ask(
                "mac_commands",
                "code.git_action",
                params.model_dump(mode="json", exclude_none=True),
                within_s=timeout_s,
                device_id=device,
                changes=True,
            )
            return CodeGitActionResult.model_validate(answered.result)
        except (Refused, NotAnswered, ValidationError) as error:
            raise WorktreeError(f"Could not create remote worktree on {device}: {error}") from None

    return await create_worktree(
        workspace,
        device_id=device_id,
        worktree_name=worktree_name,
        ask_device=_ask_remote if devices is not None else None,
    )


def draft_pr_prompt(branch: str) -> str:
    """Concise draft-PR handoff addendum appended to a coding session prompt."""
    return (
        "## Draft PR handoff\n"
        f"You are working in an isolated git worktree on branch `{branch}`. "
        "After verifying your changes with real commands and tests, commit your work on this "
        "branch, push it to the remote, and open a draft pull request (for example via "
        "`gh pr create --draft --fill` or with a concise title and summary). "
        "Include the full PR URL in your final report. If no git remote is configured or "
        "`gh` is unavailable or unauthenticated, keep the verified changes committed on "
        f"`{branch}` and clearly note why the draft PR could not be opened."
    )


def extract_pr_url(text: str) -> str | None:
    """Return the first pull request URL mentioned in a coding agent's final report."""
    match = _PR_URL_RE.search(text or "")
    return match.group(0) if match else None


def _is_worktree_path(workspace_root: str) -> bool:
    return WORKTREES_DIR in PurePosixPath(workspace_root.replace("\\", "/")).parts


def _run_git_local(root: Path, *args: str) -> str | None:
    env = {**os.environ, **_GIT_ENV_EXTRA}
    try:
        done = subprocess.run(
            ["git", "-c", "core.quotePath=false", "-c", "color.ui=never", *args],
            cwd=root,
            env=env,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_COMMIT_LOG_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _base_ref(root: Path, current_branch: str) -> str | None:
    for ref in ("main", "master", "origin/HEAD"):
        if ref == current_branch:
            continue
        if _run_git_local(root, "rev-parse", "--verify", "--quiet", ref) is not None:
            return ref
    if _run_git_local(root, "rev-parse", "--verify", "--quiet", "@{u}") is not None:
        return "@{u}"
    return None


def _branch_commits(workspace_root: str, current_branch: str, *, limit: int = 5) -> list[str]:
    root = Path(workspace_root)
    if not root.is_dir():
        return []
    base = _base_ref(root, current_branch)
    if base is None:
        return []
    out = _run_git_local(root, "log", "--oneline", f"-n{limit}", f"{base}..HEAD")
    if not out:
        return []
    return [line.strip() for line in out.splitlines() if line.strip()]


def local_git_summary_lines(
    *,
    workspace_root: str,
    repo: str,
    branch: str,
    device_id: str | None,
) -> str:
    """Fast local-only git summary lines (repo, branch, worktree, files, local branch commits)."""
    is_local = remote_device(device_id) is None
    status = None
    if is_local:
        with contextlib.suppress(GitOpError):
            status = code_git_ops.git_status(workspace_root)
    resolved_branch = (status.branch if status is not None else None) or branch
    bits: list[str] = []
    if repo:
        bits.append(f"Repository: {repo}")
    if resolved_branch:
        bits.append(f"Branch: {resolved_branch}")
    if _is_worktree_path(workspace_root):
        bits.append(f"Worktree: {workspace_root}")
    if status is not None and status.files:
        shown = ", ".join(f.path for f in status.files[:12])
        extra = f" (+{len(status.files) - 12} more)" if len(status.files) > 12 else ""
        bits.append(f"Changed files ({len(status.files)}): {shown}{extra}")
    if is_local and resolved_branch:
        commits = _branch_commits(workspace_root, resolved_branch)
        if commits:
            bits.append(f"Commits on branch ({len(commits)}): {'; '.join(commits)}")
    return "\n".join(bits)
