"""Atlas Code sessions over /ws (`code_session.*`): bind a chat session to a local or desktop git
workspace, read and list those bindings, change their settings mid-session, detach them, and run
the commands the user types into a session's Terminal pane.

A bound session is still a chat session (same history, events and `prompt.submit`); its binding
makes its runs use the Atlas Code toolset and prompt (`ws._start_run`)."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import TYPE_CHECKING

from atlas import config
from atlas.api.code_git_handlers import ask_device, remote_device, run_locally
from atlas.api.code_git_ops import WorkspaceIdentity, workspace_identity
from atlas.api.contracts.code_sessions import (
    CodeSessionCreateParams,
    CodeSessionCreateResult,
    CodeSessionDetachParams,
    CodeSessionDetachResult,
    CodeSessionGetParams,
    CodeSessionGetResult,
    CodeSessionListParams,
    CodeSessionListResult,
    CodeSessionRunCommandParams,
    CodeSessionRunCommandResult,
    CodeSessionSkillsParams,
    CodeSessionSkillsResult,
    CodeSessionUpdateParams,
    CodeSessionUpdateResult,
    CodeSessionView,
    CodeSkillCategoryView,
    CodeSkillEntry,
)
from atlas.api.contracts.code_tools import (
    CodeGitContextParams,
    CodeGitContextResult,
    CodeShellParams,
    CodeShellResult,
    CodeSkillsParams,
    CodeSkillsResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.session_follow import observable_session
from atlas.code_shell_policy import classify_shell_command
from atlas.store import code_sessions
from atlas.store import sessions as stored
from atlas.store.code_sessions import CodeSession
from atlas.tools import code_local_shell
from atlas.tools.code_local_shell import ShellRunOptions
from atlas.tools.code_skills import build_skill_tree, discover_code_skills

if TYPE_CHECKING:
    from atlas.api.live_sessions import LiveSession
    from atlas.api.ws import RpcConnection


async def _probe_workspace(
    connection: RpcConnection, workspace_root: str, device_id: str | None
) -> WorkspaceIdentity:
    """The workspace's real root, git branch and repo name: checked on this computer, or asked of
    the connected desktop `device_id` (`code.git_context`)."""
    device = remote_device(device_id)
    if device is None:
        return await run_locally(lambda: workspace_identity(workspace_root))
    context = await ask_device(
        connection,
        device,
        CodeGitContextParams(workspace=workspace_root),
        CodeGitContextResult,
    )
    branch = context.branch if context.branch and context.branch != "HEAD" else ""
    return WorkspaceIdentity(context.root, branch, Path(context.root).name)


def _view(connection: RpcConnection, bound: CodeSession) -> CodeSessionView:
    found = stored.find_session(connection.database, bound.session_id)
    return CodeSessionView(
        session_id=bound.session_id,
        workspace_root=bound.workspace_root,
        device_id=bound.device_id,
        branch=bound.branch,
        repo=bound.repo,
        approval_mode=bound.approval_mode,
        advisor_model=bound.advisor_model,
        model_override=bound.model_override,
        effort_override=bound.effort_override,
        step_budget=bound.step_budget,
        updated_at=bound.updated_at,
        title=(found.title or "") if found else "",
        last_activity_at=found.last_activity_at if found else None,
    )


def _bound(connection: RpcConnection, session_id: str) -> CodeSession:
    bound = code_sessions.get(connection.database, session_id)
    if bound is None:
        raise RpcError(
            RpcErrorCode.SESSION_NOT_FOUND, f"Session {session_id!r} has no Atlas Code workspace."
        )
    return bound


def _live(connection: RpcConnection, session_id: str | None, model: str | None) -> LiveSession:
    live = (
        connection.sessions.create()
        if session_id is None
        else observable_session(connection, session_id)
    )
    if stored.find_session(connection.database, live.id) is None:
        # The binding references the stored session, which a chat otherwise gets with its first
        # message; stored now under the model its first run will likely use, so that run's frozen
        # prompt isn't rebuilt on the second.
        stored.create_session(
            connection.database,
            live.id,
            source="chat",
            model=model or config.language_model().model,
            now=connection.now(),
            surface="code",
        )
    return live


async def create(
    connection: RpcConnection, params: CodeSessionCreateParams
) -> CodeSessionCreateResult:
    """Start a new chat session bound to a workspace, or bind an existing `session_id`."""
    workspace = await _probe_workspace(connection, params.workspace_root, params.device_id)
    live = _live(connection, params.session_id, params.model_override)
    bound = code_sessions.upsert(
        connection.database,
        CodeSession(
            session_id=live.id,
            workspace_root=workspace.root,
            device_id=params.device_id,
            branch=workspace.branch,
            repo=workspace.repo,
            approval_mode=params.approval_mode,
            advisor_model=params.advisor_model,
            model_override=params.model_override,
            step_budget=params.step_budget,
            updated_at=connection.now(),
        ),
    )
    connection.attach(live)
    return CodeSessionCreateResult(session=_view(connection, bound), epoch=live.epoch)


async def get(connection: RpcConnection, params: CodeSessionGetParams) -> CodeSessionGetResult:
    bound = code_sessions.get(connection.database, params.session_id)
    return CodeSessionGetResult(session=_view(connection, bound) if bound else None)


async def list_sessions(
    connection: RpcConnection, params: CodeSessionListParams
) -> CodeSessionListResult:
    listed = code_sessions.list_sessions(connection.database, limit=params.limit)
    return CodeSessionListResult(sessions=[_view(connection, bound) for bound in listed])


def _picked(current: str | None, given: str | None, *, clear: bool) -> str | None:
    if clear:
        return None
    if given is None:
        return current
    return given.strip() or None


async def update(
    connection: RpcConnection, params: CodeSessionUpdateParams
) -> CodeSessionUpdateResult:
    """Change a bound session's approval mode, models, effort, step budget or workspace."""
    current = _bound(connection, params.session_id)
    changed = dataclasses.replace(
        current,
        approval_mode=params.approval_mode or current.approval_mode,
        advisor_model=_picked(
            current.advisor_model, params.advisor_model, clear=params.clear_advisor_model
        ),
        model_override=_picked(
            current.model_override, params.model_override, clear=params.clear_model_override
        ),
        effort_override=None
        if params.clear_effort_override
        else params.effort_override or current.effort_override,
        step_budget=params.step_budget or current.step_budget,
        updated_at=connection.now(),
    )
    if params.workspace_root is not None:
        workspace = await _probe_workspace(connection, params.workspace_root, current.device_id)
        changed = dataclasses.replace(
            changed, workspace_root=workspace.root, branch=workspace.branch, repo=workspace.repo
        )
    bound = code_sessions.upsert(connection.database, changed)
    return CodeSessionUpdateResult(session=_view(connection, bound))


async def detach(
    connection: RpcConnection, params: CodeSessionDetachParams
) -> CodeSessionDetachResult:
    return CodeSessionDetachResult(
        detached=code_sessions.delete(connection.database, params.session_id)
    )


_SHELL_ANSWER_BUFFER_S = 15.0


async def _shell_on_device(
    connection: RpcConnection, device: str, bound: CodeSession, params: CodeSessionRunCommandParams
) -> CodeShellResult:
    asked = CodeShellParams(
        workspace=bound.workspace_root,
        command=params.command,
        seconds=params.seconds,
        background=False,
        unsandboxed=False,
        cwd=params.cwd,
    )
    within_s = params.seconds + _SHELL_ANSWER_BUFFER_S
    return await ask_device(connection, device, asked, CodeShellResult, within_s=within_s)


async def _shell_here(bound: CodeSession, params: CodeSessionRunCommandParams) -> CodeShellResult:
    options = ShellRunOptions(seconds=params.seconds, cwd=params.cwd)
    try:
        ran = await code_local_shell.run_shell(bound.workspace_root, params.command, options)
    except (ValueError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return CodeShellResult.model_validate(ran)


async def run_command(
    connection: RpcConnection, params: CodeSessionRunCommandParams
) -> CodeSessionRunCommandResult:
    """Run one command the user typed into a session's Terminal pane, in its workspace; a
    forbidden command is refused before it reaches a shell."""
    bound = _bound(connection, params.session_id)
    classification = classify_shell_command(params.command)
    if classification.safety == "forbidden":
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Command refused: {classification.reason}")
    device = remote_device(bound.device_id)
    ran = (
        await _shell_here(bound, params)
        if device is None
        else await _shell_on_device(connection, device, bound, params)
    )
    return CodeSessionRunCommandResult(
        command=params.command,
        exit_code=ran.exit_code,
        output=ran.output,
        timed_out=ran.timed_out,
        truncated=ran.truncated,
        sandboxed=ran.sandboxed,
        spilled_path=ran.spilled_path,
    )


async def skills(
    connection: RpcConnection, params: CodeSessionSkillsParams
) -> CodeSessionSkillsResult:
    """List hierarchical workspace coding skills discovered for a bound workspace."""
    bound = _bound(connection, params.session_id)
    device = remote_device(bound.device_id)
    if device is not None:
        remote = await ask_device(
            connection,
            device,
            CodeSkillsParams(
                workspace=bound.workspace_root,
                action="list",
                category=params.category,
            ),
            CodeSkillsResult,
        )
        return CodeSessionSkillsResult(
            categories=[
                CodeSkillCategoryView(name=cat.name, count=cat.count, summary=cat.summary)
                for cat in remote.categories
            ],
            skills=[
                CodeSkillEntry(
                    name=item.name,
                    category=item.category,
                    description=item.description,
                    path=item.path,
                )
                for item in remote.skills
            ],
        )
    discovered = await run_locally(lambda: discover_code_skills(bound.workspace_root))
    tree = build_skill_tree(discovered)
    categories = [
        CodeSkillCategoryView(name=cat.name, count=cat.count, summary=cat.summary) for cat in tree
    ]
    if params.category is not None:
        target = params.category.strip().strip("/").lower()
        filtered = [item for item in discovered if item.category == target]
    else:
        filtered = discovered
    entries = [
        CodeSkillEntry(
            name=item.name,
            category=item.category,
            description=item.description,
            path=item.rel_path,
        )
        for item in filtered
    ]
    return CodeSessionSkillsResult(categories=categories, skills=entries)


CODE_SESSION_ANSWERS = (
    rpc(
        "code_session.create",
        create,
        (
            "Start an Atlas Code session bound to a local or desktop git workspace (or bind an"
            " existing chat session) and attach this client to it."
        ),
    ),
    rpc(
        "code_session.get",
        get,
        "Read a session's Atlas Code workspace binding; null for a regular chat.",
    ),
    rpc(
        "code_session.list",
        list_sessions,
        "List Atlas Code sessions, most recently updated first, with their chat titles.",
    ),
    rpc(
        "code_session.update",
        update,
        (
            "Change an Atlas Code session's approval mode, advisor model, model or effort"
            " override, step budget or workspace mid-session."
        ),
    ),
    rpc(
        "code_session.detach",
        detach,
        "Remove a session's Atlas Code workspace binding; the chat itself stays.",
    ),
    rpc(
        "code_session.run_command",
        run_command,
        (
            "Run one command the user typed into an Atlas Code session's Terminal pane, in its"
            " workspace on this computer or its desktop; forbidden commands are refused."
        ),
    ),
    rpc(
        "code_session.skills",
        skills,
        (
            "List hierarchical repo-local coding skills discovered for an Atlas Code session's"
            " workspace."
        ),
    ),
)
