"""Atlas Code git workspace operations over /ws (`code_git.*`): status, diff, worktrees, explicit
user-triggered actions (stage, unstage, revert, commit, branch, checkout), the repo picker and the
workspace file list behind `@file` autocomplete.

A request names its workspace by `session_id` (its Atlas Code binding) or by an explicit
`workspace_root` (and `device_id`). A workspace on a connected desktop is asked over the device
line (`code.git_*`, `coding.projects`); one on the engine's own computer runs `code_git_ops`."""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel, ValidationError

from atlas.api import code_git_ops
from atlas.api.code_git_ops import GitOpError
from atlas.api.contracts.code_sessions import (
    CodeGitRepoEntry,
    CodeGitReposParams,
    CodeGitReposResult,
    CodeSessionFilesParams,
    CodeSessionFilesResult,
    CodeSessionGitActionParams,
    CodeSessionGitDiffParams,
    CodeSessionGitStatusParams,
    CodeSessionGitWorktreesParams,
)
from atlas.api.contracts.code_tools import (
    CODE_DEVICE_METHODS,
    CodeGitActionParams,
    CodeGitActionResult,
    CodeGitDiffParams,
    CodeGitDiffResult,
    CodeGitStatusParams,
    CodeGitStatusResult,
    CodeGitWorktreesParams,
    CodeGitWorktreesResult,
    CodeGlobParams,
    CodeGlobResult,
)
from atlas.api.contracts.project_folders import CodingProjectsParams, CodingProjectsResult
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.devices.devices import ENGINE_DEVICE_ID, NotAnswered, Refused
from atlas.store import code_sessions
from atlas.tools import code_local_exec

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_COMMANDS = "mac_commands"
_DEVICE_S = 30.0
_RECENT_SCAN = 200
_METHOD_OF: dict[type[BaseModel], str] = {
    **{contract.params: contract.name for contract in CODE_DEVICE_METHODS},
    CodingProjectsParams: "coding.projects",
}


@dataclass(frozen=True)
class _Target:
    workspace: str
    device_id: str | None
    session_id: str | None


def remote_device(device_id: str | None) -> str | None:
    """The desktop to ask for a workspace on `device_id`; None when it is the engine's own
    computer (no device named, or the engine's own Device)."""
    return None if device_id is None or device_id == ENGINE_DEVICE_ID else device_id


def _target(
    connection: RpcConnection,
    session_id: str | None,
    workspace_root: str | None,
    device_id: str | None,
) -> _Target:
    if session_id is not None:
        bound = code_sessions.get(connection.database, session_id)
        if bound is None:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS, f"Session {session_id!r} has no Atlas Code workspace."
            )
        return _Target(bound.workspace_root, bound.device_id, session_id)
    if workspace_root is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Name a session_id or a workspace_root.")
    return _Target(workspace_root, device_id, None)


async def run_locally[T](work: Callable[[], T]) -> T:
    """Run a blocking `code_git_ops` call off the event loop, its refusal an INVALID_PARAMS."""
    try:
        return await asyncio.to_thread(work)
    except GitOpError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None


async def ask_device[R: BaseModel](
    connection: RpcConnection,
    device_id: str,
    params: BaseModel,
    answer: type[R],
    *,
    within_s: float = _DEVICE_S,
) -> R:
    """Ask the desktop `device_id` the `code.*` (or `coding.projects`) method `params` belong to,
    under Commands, and read its answer as `answer`; a refusal or silence becomes an RpcError in
    the user's words. `code.git_action` and `code.shell` may change the workspace."""
    method = _METHOD_OF[type(params)]
    changes = method in ("code.git_action", "code.shell")
    try:
        answered = await connection.devices.ask(
            _COMMANDS,
            method,
            params.model_dump(mode="json", exclude_none=True),
            within_s=within_s,
            device_id=device_id,
            changes=changes,
        )
    except Refused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, refused.message) from None
    except NotAnswered as error:
        if changes and error.asked:
            raise RpcError(
                RpcErrorCode.OUTCOME_UNKNOWN,
                f"{error} It may or may not have happened: check the workspace before retrying.",
            ) from None
        raise RpcError(RpcErrorCode.NOTHING_CHANGED, str(error)) from None
    try:
        return answer.model_validate(answered.result)
    except ValidationError:
        raise RpcError(
            RpcErrorCode.INTERNAL_ERROR, f"The computer's answer to {method} couldn't be read."
        ) from None


async def status(
    connection: RpcConnection, params: CodeSessionGitStatusParams
) -> CodeGitStatusResult:
    target = _target(connection, params.session_id, params.workspace_root, params.device_id)
    if (device := remote_device(target.device_id)) is None:
        return await run_locally(lambda: code_git_ops.git_status(target.workspace))
    asked = CodeGitStatusParams(workspace=target.workspace)
    return await ask_device(connection, device, asked, CodeGitStatusResult)


async def diff(connection: RpcConnection, params: CodeSessionGitDiffParams) -> CodeGitDiffResult:
    target = _target(connection, params.session_id, params.workspace_root, params.device_id)
    if (device := remote_device(target.device_id)) is None:
        return await run_locally(
            lambda: code_git_ops.git_diff(target.workspace, path=params.path, staged=params.staged)
        )
    asked = CodeGitDiffParams(workspace=target.workspace, path=params.path, staged=params.staged)
    return await ask_device(connection, device, asked, CodeGitDiffResult)


async def worktrees(
    connection: RpcConnection, params: CodeSessionGitWorktreesParams
) -> CodeGitWorktreesResult:
    target = _target(connection, params.session_id, params.workspace_root, params.device_id)
    if (device := remote_device(target.device_id)) is None:
        return await run_locally(lambda: code_git_ops.git_worktrees(target.workspace))
    asked = CodeGitWorktreesParams(workspace=target.workspace)
    return await ask_device(connection, device, asked, CodeGitWorktreesResult)


async def _run_action(
    connection: RpcConnection, target: _Target, params: CodeSessionGitActionParams
) -> CodeGitActionResult:
    if (device := remote_device(target.device_id)) is None:
        return await run_locally(
            lambda: code_git_ops.git_action(
                target.workspace,
                params.action,
                code_git_ops.GitActionOptions(
                    paths=params.paths,
                    message=params.message,
                    branch=params.branch,
                    worktree_path=params.worktree_path,
                    base_branch=params.base_branch,
                    title=params.title,
                    body=params.body,
                    draft=params.draft,
                    patch=params.patch,
                ),
            )
        )
    asked = CodeGitActionParams(
        workspace=target.workspace,
        action=params.action,
        paths=params.paths,
        message=params.message,
        branch=params.branch,
        worktree_path=params.worktree_path,
        base_branch=params.base_branch,
        title=params.title,
        body=params.body,
        draft=params.draft,
        patch=params.patch,
    )
    return await ask_device(connection, device, asked, CodeGitActionResult)


async def action(
    connection: RpcConnection, params: CodeSessionGitActionParams
) -> CodeGitActionResult:
    target = _target(connection, params.session_id, params.workspace_root, params.device_id)
    result = await _run_action(connection, target, params)
    moved = result.ok and params.action in ("create_branch", "checkout") and result.branch
    bound = code_sessions.get(connection.database, target.session_id) if target.session_id else None
    if moved and bound is not None:
        code_sessions.upsert(
            connection.database,
            dataclasses.replace(bound, branch=result.branch or "", updated_at=connection.now()),
        )
    return result


async def files(
    connection: RpcConnection, params: CodeSessionFilesParams
) -> CodeSessionFilesResult:
    """List an Atlas Code workspace's files (ignore rules respected, newest first) for `@file`."""
    bound = code_sessions.get(connection.database, params.session_id)
    if bound is None:
        raise RpcError(
            RpcErrorCode.SESSION_NOT_FOUND,
            f"Session {params.session_id!r} has no Atlas Code workspace.",
        )
    if (device := remote_device(bound.device_id)) is not None:
        asked = CodeGlobParams(
            workspace=bound.workspace_root, pattern=params.pattern, limit=params.limit
        )
        found = await ask_device(connection, device, asked, CodeGlobResult)
        return CodeSessionFilesResult(files=found.files, truncated=found.truncated)
    try:
        listed = await code_local_exec.glob_files(
            bound.workspace_root, pattern=params.pattern, limit=params.limit
        )
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return CodeSessionFilesResult(files=list(listed["files"]), truncated=bool(listed["truncated"]))


def _from_projects(found: CodingProjectsResult, device_id: str) -> list[CodeGitRepoEntry]:
    return [
        CodeGitRepoEntry(
            name=folder.name,
            path=folder.path,
            branch=folder.branch or "",
            repo=folder.origin.repo if folder.origin.kind == "github" else "",
            device_id=device_id,
        )
        for folder in found.folders
    ]


async def repos(connection: RpcConnection, params: CodeGitReposParams) -> CodeGitReposResult:
    device = remote_device(params.device_id)
    recent = [
        bound
        for bound in code_sessions.list_sessions(connection.database, limit=_RECENT_SCAN)
        if remote_device(bound.device_id) == device
    ]
    if device is None:
        pairs = [(bound.workspace_root, bound.updated_at) for bound in recent]
        found = await asyncio.to_thread(
            code_git_ops.discover_local_repos, params.root, pairs, params.limit
        )
        return CodeGitReposResult(repos=found)
    projects = await ask_device(connection, device, CodingProjectsParams(), CodingProjectsResult)
    entries: dict[str, CodeGitRepoEntry] = {}
    for bound in recent:
        entries.setdefault(
            bound.workspace_root,
            CodeGitRepoEntry(
                name=bound.workspace_root.rstrip("/").rsplit("/", 1)[-1] or bound.workspace_root,
                path=bound.workspace_root,
                branch=bound.branch,
                repo=bound.repo,
                device_id=device,
                last_used_at=bound.updated_at,
            ),
        )
    for entry in _from_projects(projects, device):
        entries.setdefault(entry.path, entry)
    return CodeGitReposResult(repos=list(entries.values())[: params.limit])


CODE_GIT_ANSWERS = (
    rpc(
        "code_git.status",
        status,
        "Read git branch, HEAD, ahead/behind and changed files for an Atlas Code workspace.",
    ),
    rpc(
        "code_git.diff",
        diff,
        (
            "Read the bounded unified git diff of an Atlas Code workspace, whole or one file,"
            " unstaged or staged."
        ),
    ),
    rpc(
        "code_git.worktrees",
        worktrees,
        "List the git worktrees and local branches of an Atlas Code workspace's repository.",
    ),
    rpc(
        "code_git.action",
        action,
        (
            "Run one explicit git action the user pressed (stage, unstage, revert, revert_hunk,"
            " commit, create_branch, checkout, worktree_create, worktree_remove, merge_worktree,"
            " push, create_pr) in an Atlas Code workspace."
        ),
    ),
    rpc(
        "code_git.files",
        files,
        "List an Atlas Code workspace's files, newest first, for `@file` autocomplete.",
    ),
    rpc(
        "code_git.repos",
        repos,
        (
            "List git repositories to attach an Atlas Code session to: recently used workspaces"
            " first, then repositories found on this computer or the named desktop."
        ),
    ),
)
