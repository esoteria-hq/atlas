"""Atlas Code sessions over /ws (`code_session.*`): bind a chat session to a local or desktop git
workspace, read and list those bindings, change their settings mid-session, detach them, and run
the commands the user types into a session's Terminal pane.

A bound session is still a chat session (same history, events and `prompt.submit`); its binding
makes its runs use the Atlas Code toolset and prompt (`ws._start_run`)."""

from __future__ import annotations

import contextlib
import dataclasses
import re
import secrets
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, cast

from atlas import config, config_coding_agents
from atlas.api import code_git_ops
from atlas.api.code_git_handlers import ask_device, remote_device, run_locally
from atlas.api.code_git_ops import WorkspaceIdentity, workspace_identity
from atlas.api.code_models import list_code_models
from atlas.api.contracts.code_remote_ops import (
    CodeCheckpointRestoreParams,
    CodeCheckpointRestoreResult,
)
from atlas.api.contracts.code_sessions import (
    CodeGrantScope as ApiCodeGrantScope,
)
from atlas.api.contracts.code_sessions import (
    CodeHarnessChoice,
    CodeSessionCheckpointsParams,
    CodeSessionCheckpointsResult,
    CodeSessionCreateParams,
    CodeSessionCreateResult,
    CodeSessionDetachParams,
    CodeSessionDetachResult,
    CodeSessionGetParams,
    CodeSessionGetResult,
    CodeSessionGrantParams,
    CodeSessionGrantResult,
    CodeSessionHarnessesParams,
    CodeSessionHarnessesResult,
    CodeSessionListParams,
    CodeSessionListResult,
    CodeSessionModelsParams,
    CodeSessionModelsResult,
    CodeSessionRestoreCheckpointParams,
    CodeSessionRestoreCheckpointResult,
    CodeSessionRunCommandParams,
    CodeSessionRunCommandResult,
    CodeSessionSkillsParams,
    CodeSessionSkillsResult,
    CodeSessionTeammate,
    CodeSessionUpdateParams,
    CodeSessionUpdateResult,
    CodeSessionView,
    CodeSkillCategoryView,
    CodeSkillEntry,
    CodeTurnCheckpointView,
)
from atlas.api.contracts.code_tools import (
    CodeGitActionParams,
    CodeGitActionResult,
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
from atlas.devices.devices import NotAnswered, Refused
from atlas.harness.code_advisor_pairing import suggest_fusion_advisor
from atlas.harness.code_program_limits import takes_model
from atlas.store import (
    code_checkpoints,
    code_program_sessions,
    code_sessions,
    plan_limit_waits,
    teammates,
)
from atlas.store import devices as stored_devices
from atlas.store import sessions as stored
from atlas.store.code_sessions import AUTO_ADVISOR_MODEL, DEFAULT_CODE_HARNESS, CodeSession
from atlas.tools import code_local_shell
from atlas.tools.code_checkpoints import restore_workspace
from atlas.tools.code_local_shell import ShellRunOptions
from atlas.tools.code_skills import build_skill_tree, discover_code_skills

_STORE_GRANT_SCOPE: dict[ApiCodeGrantScope, code_sessions.CodeGrantScope] = {
    "tool": "tool",
    "shell_prefix": "shell_cmd",
    "unsandboxed_denied": "deny_unsandboxed",
}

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


def _device_name(connection: RpcConnection, device_id: str | None) -> str:
    if device_id is None:
        return ""
    live = connection.devices.called(device_id, "mac_commands")
    if live is not None:
        return live.name
    return stored_devices.name_of(connection.database, device_id) or ""


def _view(connection: RpcConnection, bound: CodeSession) -> CodeSessionView:
    found = stored.find_session(connection.database, bound.session_id)
    suggested = suggest_fusion_advisor(
        connection.database,
        writer_model=bound.model_override,
        harness=bound.harness,
    ).model
    kept = code_program_sessions.get(connection.database, bound.session_id, bound.harness)
    owner = (
        teammates.get_teammate(connection.database, bound.teammate_id)
        if bound.teammate_id
        else None
    )
    return CodeSessionView(
        session_id=bound.session_id,
        workspace_root=bound.workspace_root,
        device_id=bound.device_id,
        device_name=_device_name(connection, bound.device_id),
        branch=bound.branch,
        repo=bound.repo,
        approval_mode=bound.approval_mode,
        advisor_model=bound.advisor_model,
        advisor_effort=bound.advisor_effort,
        suggested_advisor_model=suggested,
        model_override=bound.model_override,
        effort_override=bound.effort_override,
        step_budget=bound.step_budget,
        updated_at=bound.updated_at,
        title=(found.title or "") if found else "",
        last_activity_at=found.last_activity_at if found else None,
        harness=bound.harness,
        external_session_id=kept.program_session_id if kept is not None else None,
        teammate=CodeSessionTeammate(id=owner.id, name=owner.name) if owner is not None else None,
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


def _validated_harness(raw: str) -> str:
    cleaned = raw.strip()
    if not code_sessions.is_valid_harness(cleaned) or (
        config_coding_agents.resolve_code_harness(cleaned) is None
    ):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Unsupported coding harness: {raw!r}.")
    return cleaned


_WORKTREES_DIR = ".atlas-worktrees"
_SLUG_UNSAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclasses.dataclass(frozen=True)
class _WorktreeTarget:
    """Branch and relative sibling path for a newly created isolated session worktree."""

    branch: str
    rel_path: str


def _worktree_slug(raw: str, *, fallback: str) -> str:
    return _SLUG_UNSAFE_RE.sub("-", raw.strip()).strip("-.") or fallback


def _worktree_target(workspace: WorkspaceIdentity, worktree_name: str | None) -> _WorktreeTarget:
    repo_part = workspace.repo.rstrip("/").rsplit("/", 1)[-1] if workspace.repo else ""
    root_posix = PurePosixPath(workspace.root.replace("\\", "/"))
    repo_slug = _worktree_slug(repo_part or root_posix.name, fallback="repo")
    if worktree_name is not None:
        cleaned = worktree_name.strip()
        if not cleaned:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, "Worktree name must be non-empty.")
        branch = cleaned
        suffix = _worktree_slug(cleaned, fallback="worktree")
    else:
        token = secrets.token_hex(3)
        branch = f"atlas/{token}"
        suffix = token
    folder = f"{repo_slug}-{suffix}"
    # When branching from an existing sibling under `.atlas-worktrees`, place the new one beside it
    # instead of nesting `.atlas-worktrees/.atlas-worktrees`.
    rel_path = folder if root_posix.parent.name == _WORKTREES_DIR else f"{_WORKTREES_DIR}/{folder}"
    return _WorktreeTarget(branch=branch, rel_path=rel_path)


def _canonical_local_repo(workspace: WorkspaceIdentity) -> str:
    """Keep the main worktree's folder name as the repo label when a workspace has no origin."""
    if "/" in workspace.repo:
        return workspace.repo
    with contextlib.suppress(code_git_ops.GitOpError, OSError):
        listed = code_git_ops.git_worktrees(workspace.root)
        main_wt = next((entry for entry in listed.worktrees if entry.is_main), None)
        if main_wt is not None and main_wt.path:
            return Path(main_wt.path).name
    return workspace.repo


async def _create_session_worktree(
    connection: RpcConnection,
    workspace: WorkspaceIdentity,
    device_id: str | None,
    worktree_name: str | None,
) -> WorkspaceIdentity:
    """Create a sibling git worktree for a new parallel Code session, locally or on `device_id`."""
    device = remote_device(device_id)
    if device is None:
        canonical_repo = await run_locally(lambda: _canonical_local_repo(workspace))
        workspace = dataclasses.replace(workspace, repo=canonical_repo)
    target = _worktree_target(workspace, worktree_name)
    if device is None:
        result = await run_locally(
            lambda: code_git_ops.git_action(
                workspace.root,
                "worktree_create",
                code_git_ops.GitActionOptions(branch=target.branch, worktree_path=target.rel_path),
            )
        )
    else:
        result = await ask_device(
            connection,
            device,
            CodeGitActionParams(
                workspace=workspace.root,
                action="worktree_create",
                branch=target.branch,
                worktree_path=target.rel_path,
            ),
            CodeGitActionResult,
        )
    if not result.ok or not result.worktree_path:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            result.summary or "Atlas couldn't create a git worktree for this workspace.",
        )
    return WorkspaceIdentity(
        root=result.worktree_path,
        branch=result.branch or target.branch,
        repo=workspace.repo,
    )


async def create(
    connection: RpcConnection, params: CodeSessionCreateParams
) -> CodeSessionCreateResult:
    """Start a new chat session bound to a workspace, or bind an existing `session_id`."""
    harness = _validated_harness(params.harness)
    workspace = await _probe_workspace(connection, params.workspace_root, params.device_id)
    if params.create_worktree:
        workspace = await _create_session_worktree(
            connection, workspace, params.device_id, params.worktree_name
        )
    live = _live(connection, params.session_id, params.model_override)
    advisor_model = params.advisor_model
    if harness != DEFAULT_CODE_HARNESS and advisor_model == AUTO_ADVISOR_MODEL:
        advisor_model = None
    bound = code_sessions.upsert(
        connection.database,
        CodeSession(
            session_id=live.id,
            workspace_root=workspace.root,
            device_id=params.device_id,
            branch=workspace.branch,
            repo=workspace.repo,
            approval_mode=params.approval_mode,
            advisor_model=advisor_model,
            advisor_effort=params.advisor_effort,
            model_override=params.model_override,
            step_budget=params.step_budget,
            updated_at=connection.now(),
            harness=harness,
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


def _next_device_id(current: CodeSession, params: CodeSessionUpdateParams) -> str | None:
    if params.clear_device_id:
        return None
    return params.device_id if params.device_id is not None else current.device_id


async def update(
    connection: RpcConnection, params: CodeSessionUpdateParams
) -> CodeSessionUpdateResult:
    """Change a bound session's approval mode, models, effort, step budget, harness or workspace."""
    current = _bound(connection, params.session_id)
    next_harness = (
        _validated_harness(params.harness) if params.harness is not None else current.harness
    )
    next_device_id = _next_device_id(current, params)
    device_changed = next_device_id != current.device_id
    model = _picked(
        current.model_override, params.model_override, clear=params.clear_model_override
    )
    changed = dataclasses.replace(
        current,
        approval_mode=params.approval_mode or current.approval_mode,
        advisor_model=_picked(
            current.advisor_model, params.advisor_model, clear=params.clear_advisor_model
        ),
        advisor_effort=(
            None if params.clear_advisor_effort else params.advisor_effort or current.advisor_effort
        ),
        # The last program's model is no use to one that can't run it: it starts on its own.
        model_override=model if model and takes_model(next_harness, model) else None,
        effort_override=None
        if params.clear_effort_override
        else params.effort_override or current.effort_override,
        step_budget=params.step_budget or current.step_budget,
        harness=next_harness,
        updated_at=connection.now(),
    )
    if params.workspace_root is not None or device_changed:
        target_root = params.workspace_root or current.workspace_root
        workspace = await _probe_workspace(connection, target_root, next_device_id)
        changed = dataclasses.replace(
            changed,
            device_id=next_device_id,
            workspace_root=workspace.root,
            branch=workspace.branch,
            repo=workspace.repo,
        )
        if device_changed or workspace.root != current.workspace_root:
            code_program_sessions.forget(connection.database, current.session_id)
    bound = code_sessions.upsert(connection.database, changed)
    runs_on = (bound.harness, bound.model_override)
    if runs_on != (current.harness, current.model_override):
        plan_limit_waits.go_on_now(connection.database, bound.session_id, now=connection.now())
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


async def checkpoints(
    connection: RpcConnection, params: CodeSessionCheckpointsParams
) -> CodeSessionCheckpointsResult:
    """List turn-level workspace checkpoints recorded for a bound Atlas Code session."""
    _bound(connection, params.session_id)
    recorded = code_checkpoints.list_for_session(
        connection.database, params.session_id, limit=params.limit
    )
    return CodeSessionCheckpointsResult(
        checkpoints=[
            CodeTurnCheckpointView(
                checkpoint_id=item.checkpoint_id,
                session_id=item.session_id,
                turn_index=item.turn_index,
                tree_sha=item.tree_sha,
                label=item.label,
                created_at=item.created_at,
            )
            for item in recorded
        ]
    )


async def restore_checkpoint(
    connection: RpcConnection, params: CodeSessionRestoreCheckpointParams
) -> CodeSessionRestoreCheckpointResult:
    """Restore a local or remote Atlas Code workspace back to a snapshotted turn checkpoint."""
    bound = _bound(connection, params.session_id)
    found = code_checkpoints.get(connection.database, params.session_id, params.checkpoint_id)
    if found is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Checkpoint {params.checkpoint_id!r} was not found for session {params.session_id!r}.",
        )
    if (device := remote_device(bound.device_id)) is not None:
        remote = await ask_device(
            connection,
            device,
            CodeCheckpointRestoreParams(workspace=bound.workspace_root, tree_sha=found.tree_sha),
            CodeCheckpointRestoreResult,
        )
        return CodeSessionRestoreCheckpointResult(
            restored=True,
            checkpoint_id=found.checkpoint_id,
            tree_sha=found.tree_sha,
            summary=remote.summary,
        )
    try:
        summary = await run_locally(lambda: restore_workspace(bound.workspace_root, found.tree_sha))
    except (ValueError, RuntimeError, OSError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return CodeSessionRestoreCheckpointResult(
        restored=True,
        checkpoint_id=found.checkpoint_id,
        tree_sha=found.tree_sha,
        summary=summary,
    )


async def grant(
    connection: RpcConnection, params: CodeSessionGrantParams
) -> CodeSessionGrantResult:
    """Record a session-scoped allow rule (`Allow for session`) on a bound Atlas Code session."""
    _bound(connection, params.session_id)
    cleaned = params.pattern.strip()
    if not cleaned:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Grant pattern must be non-empty.")
    code_sessions.grant_session_allow(
        connection.database,
        params.session_id,
        _STORE_GRANT_SCOPE[params.scope],
        cleaned,
        now=connection.now(),
    )
    return CodeSessionGrantResult(
        granted=True,
        session_id=params.session_id,
        scope=params.scope,
        pattern=cleaned,
    )


_HARNESS_CHECK_S = 3.0


async def _remote_harnesses(
    connection: RpcConnection, device_id: str
) -> CodeSessionHarnessesResult:
    catalog = config_coding_agents.code_harness_catalog()
    commands = list(
        dict.fromkeys(entry.command for entry in catalog if entry.kind != "atlas" and entry.command)
    )
    installed_map: dict[str, bool] = {}
    if commands:
        with contextlib.suppress(NotAnswered, Refused, OSError, ValueError):
            raw = await connection.devices.ask(
                "mac_commands",
                "coding.check",
                {"commands": commands},
                within_s=_HARNESS_CHECK_S,
                device_id=device_id,
                changes=False,
            )
            installed_raw = raw.result.get("installed")
            if isinstance(installed_raw, dict):
                installed_map = {
                    str(k): bool(v) for k, v in cast(dict[str, object], installed_raw).items()
                }
    choices: list[CodeHarnessChoice] = []
    for entry in catalog:
        if entry.kind == "atlas":
            installed = True
            description = f"{entry.description} Remote workspace execution runs via Atlas Code."
        else:
            installed = bool(installed_map.get(entry.command, False))
            description = f"{entry.description} (Remote workspace execution runs via Atlas Code.)"
        choices.append(
            CodeHarnessChoice(
                id=entry.id,
                name=entry.name,
                kind=entry.kind,
                command=entry.command,
                installed=installed,
                description=description,
            )
        )
    return CodeSessionHarnessesResult(harnesses=choices)


async def harnesses(
    connection: RpcConnection, params: CodeSessionHarnessesParams
) -> CodeSessionHarnessesResult:
    """List built-in and pluggable external coding harnesses with local or remote binary status."""
    bound = code_sessions.get(connection.database, params.session_id) if params.session_id else None
    if bound is not None and (device := remote_device(bound.device_id)) is not None:
        return await _remote_harnesses(connection, device)

    def _probe() -> list[CodeHarnessChoice]:
        choices: list[CodeHarnessChoice] = []
        for entry in config_coding_agents.code_harness_catalog():
            installed = (
                True
                if entry.kind == "atlas"
                else config_coding_agents.find_code_harness_binary(entry.command) is not None
            )
            choices.append(
                CodeHarnessChoice(
                    id=entry.id,
                    name=entry.name,
                    kind=entry.kind,
                    command=entry.command,
                    installed=installed,
                    description=entry.description,
                )
            )
        return choices

    return CodeSessionHarnessesResult(harnesses=await run_locally(_probe))


async def models(
    connection: RpcConnection, params: CodeSessionModelsParams
) -> CodeSessionModelsResult:
    """List writer and reviewer models currently available to this Atlas Code session."""
    return list_code_models(connection.database, session_id=params.session_id)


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
    rpc(
        "code_session.checkpoints",
        checkpoints,
        "List turn-level workspace checkpoints recorded for an Atlas Code session, newest first.",
    ),
    rpc(
        "code_session.restore_checkpoint",
        restore_checkpoint,
        "Restore an Atlas Code workspace back to a previously snapshotted turn checkpoint.",
    ),
    rpc(
        "code_session.grant",
        grant,
        (
            "Record a session-scoped approval allow rule (`Allow for session`) for an Atlas Code"
            " session."
        ),
    ),
    rpc(
        "code_session.harnesses",
        harnesses,
        "List Atlas Code and pluggable external coding harnesses with local installation status.",
    ),
    rpc(
        "code_session.models",
        models,
        (
            "List writer and reviewer models currently available from connected subscriptions,"
            " saved keys, configured API keys, and the profile default."
        ),
    ),
)
