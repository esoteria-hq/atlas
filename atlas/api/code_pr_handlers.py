"""Atlas Code PR & CI WebSocket handlers (`code_pr.*`): status, create, reply, resolve_thread,
and merge."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from atlas.api import code_pr_ops
from atlas.api.code_git_handlers import remote_device
from atlas.api.code_pr_ops import PrOpError
from atlas.api.contracts.code_pr import (
    CodePrCreateParams,
    CodePrCreateResult,
    CodePrMergeParams,
    CodePrMergeResult,
    CodePrReplyParams,
    CodePrReplyResult,
    CodePrResolveThreadParams,
    CodePrResolveThreadResult,
    CodePrStatusParams,
    CodePrStatusResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import code_sessions

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


@dataclass(frozen=True)
class _Target:
    workspace: str
    device_id: str | None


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
                RpcErrorCode.INVALID_PARAMS,
                f"Session {session_id!r} has no Atlas Code workspace.",
            )
        return _Target(bound.workspace_root, bound.device_id)
    if workspace_root is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Name a session_id or a workspace_root.")
    return _Target(workspace_root, device_id)


async def _run_local[T](work: Callable[[], T]) -> T:
    try:
        return await asyncio.to_thread(work)
    except PrOpError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None


async def status(connection: RpcConnection, params: CodePrStatusParams) -> CodePrStatusResult:
    target = _target(connection, params.session_id, params.workspace_root, params.device_id)
    if remote_device(target.device_id) is not None:
        return CodePrStatusResult(
            status="unavailable",
            branch="",
            default_base_branch="main",
            repo="",
            checks=[],
            threads=[],
            detail="PR and CI status is available for workspaces on this computer.",
        )
    return await _run_local(
        lambda: code_pr_ops.pr_status(target.workspace, include_logs=params.include_logs)
    )


async def create(connection: RpcConnection, params: CodePrCreateParams) -> CodePrCreateResult:
    target = _target(connection, params.session_id, params.workspace_root, params.device_id)
    if remote_device(target.device_id) is not None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Creating a pull request via code_pr.create requires a local workspace.",
        )
    return await _run_local(
        lambda: code_pr_ops.pr_create(
            target.workspace,
            title=params.title,
            body=params.body,
            base_branch=params.base_branch,
            draft=params.draft,
        )
    )


async def reply(connection: RpcConnection, params: CodePrReplyParams) -> CodePrReplyResult:
    target = _target(connection, params.session_id, params.workspace_root, params.device_id)
    if remote_device(target.device_id) is not None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Replying to a review thread requires a local workspace.",
        )
    return await _run_local(
        lambda: code_pr_ops.pr_reply(
            target.workspace,
            thread_id=params.thread_id,
            body=params.body,
            resolve=params.resolve,
        )
    )


async def resolve_thread(
    connection: RpcConnection, params: CodePrResolveThreadParams
) -> CodePrResolveThreadResult:
    target = _target(connection, params.session_id, params.workspace_root, params.device_id)
    if remote_device(target.device_id) is not None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Resolving a review thread requires a local workspace.",
        )
    return await _run_local(
        lambda: code_pr_ops.pr_resolve_thread(
            target.workspace,
            thread_id=params.thread_id,
            resolved=params.resolved,
        )
    )


async def merge(connection: RpcConnection, params: CodePrMergeParams) -> CodePrMergeResult:
    target = _target(connection, params.session_id, params.workspace_root, params.device_id)
    if remote_device(target.device_id) is not None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Merging a pull request requires a local workspace.",
        )
    return await _run_local(
        lambda: code_pr_ops.pr_merge(
            target.workspace,
            method=params.method,
            delete_branch=params.delete_branch,
        )
    )


CODE_PR_ANSWERS = (
    rpc(
        "code_pr.status",
        status,
        (
            "Read the current branch's pull request metadata, CI checks (with failing log"
            " excerpts), and GitHub review threads for an Atlas Code workspace."
        ),
    ),
    rpc(
        "code_pr.create",
        create,
        "Push the current branch if needed and open a pull request on GitHub.",
    ),
    rpc(
        "code_pr.reply",
        reply,
        "Post a reply to a pull request review thread and optionally resolve it.",
    ),
    rpc(
        "code_pr.resolve_thread",
        resolve_thread,
        "Resolve or reopen a pull request review thread via GitHub GraphQL.",
    ),
    rpc(
        "code_pr.merge",
        merge,
        "Merge the current branch's open pull request using squash, merge, or rebase.",
    ),
)
