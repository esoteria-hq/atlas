"""Direct coding session RPCs over /ws: list attachable repos/folders (`coding_job.projects`),
list repo files (`coding_job.files`), start a direct coding session inside a chat
(`coding_job.start_direct`), hand off a session across harnesses (`coding_job.handoff`), answer
live harness permission prompts (`coding_job.permission_reply`), and run local git/editor actions
(`coding_job.git_action`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.coding_jobs import (
    CodingJobFilesParams,
    CodingJobFilesResult,
    CodingJobGitActionParams,
    CodingJobGitActionResult,
    CodingJobHandoffParams,
    CodingJobHandoffResult,
    CodingJobPermissionReplyParams,
    CodingJobPermissionReplyResult,
    CodingJobProjectsParams,
    CodingJobProjectsResult,
    CodingJobStartDirectParams,
    CodingJobStartDirectResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def projects(
    connection: RpcConnection, params: CodingJobProjectsParams
) -> CodingJobProjectsResult:
    del connection, params
    return CodingJobProjectsResult()


async def files(connection: RpcConnection, params: CodingJobFilesParams) -> CodingJobFilesResult:
    del connection, params
    return CodingJobFilesResult()


async def start_direct(
    connection: RpcConnection, params: CodingJobStartDirectParams
) -> CodingJobStartDirectResult:
    del connection, params
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Direct coding session handler not wired yet.")


async def handoff(
    connection: RpcConnection, params: CodingJobHandoffParams
) -> CodingJobHandoffResult:
    del connection, params
    raise RpcError(RpcErrorCode.UNAVAILABLE, "Coding handoff handler not wired yet.")


async def permission_reply(
    connection: RpcConnection, params: CodingJobPermissionReplyParams
) -> CodingJobPermissionReplyResult:
    del connection, params
    return CodingJobPermissionReplyResult(accepted=False)


async def git_action(
    connection: RpcConnection, params: CodingJobGitActionParams
) -> CodingJobGitActionResult:
    del connection, params
    return CodingJobGitActionResult(ok=False, detail="Git action handler not wired yet.")


CODING_DIRECT_ANSWERS = (
    rpc(
        "coding_job.projects",
        projects,
        "List local project folders and picked GitHub repositories for the coding composer.",
    ),
    rpc(
        "coding_job.files",
        files,
        "List tracked files in a local project folder or active coding job for @file mentions.",
    ),
    rpc(
        "coding_job.start_direct",
        start_direct,
        "Start a direct coding harness session inside a chat without an intermediate LLM hop.",
    ),
    rpc(
        "coding_job.handoff",
        handoff,
        "Hand off a coding job to another coding harness on the same repo or worktree.",
    ),
    rpc(
        "coding_job.permission_reply",
        permission_reply,
        "Answer a live permission prompt from an interactive coding harness.",
    ),
    rpc(
        "coding_job.git_action",
        git_action,
        "Run a direct commit, push+PR, or open-in-editor action on a local coding job.",
    ),
)
