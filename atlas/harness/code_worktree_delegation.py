"""Atlas Code subagent tool selection, worktree isolation, and lifecycle reporting."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from atlas.config import rep_timezone
from atlas.harness import frozen_prompt, model_transports
from atlas.harness.prompt import build_system_prompt, prompt_version
from atlas.store import code_sessions, tasks
from atlas.store.db import transaction
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tool_catalog,
    freeze_tools,
    set_prompt_version,
)
from atlas.store.run_kind import kind_of, pinned_for_the_user
from atlas.store.sessions import create_session, find_session
from atlas.tools.registry import (
    JsonObject,
    SubagentType,
    assemble_tools,
    capability_names,
    code_worktree_tasks,
    narrow_tools,
)

_CODE_SUBAGENT_TOOLS: frozenset[str] = frozenset(
    {
        "CodeRead",
        "CodeEdit",
        "CodeWrite",
        "CodeGrep",
        "CodeGlob",
        "CodeShell",
        "CodeTerminateJob",
        "CodeScript",
        "CodeSkill",
        "WebSearch",
    }
)
_CODE_READONLY_TOOLS: frozenset[str] = frozenset(
    {
        "CodeRead",
        "CodeGrep",
        "CodeGlob",
        "CodeSkill",
        "WebSearch",
    }
)

_WORKTREES: dict[str, code_worktree_tasks.IsolatedWorktree] = {}
_OUTCOMES: dict[str, code_worktree_tasks.WorktreeOutcome] = {}


@dataclass(frozen=True)
class CodeChildRequest:
    """Inputs for preparing an Atlas Code child subagent session and optional isolated worktree."""

    parent: tasks.Task
    child_session_id: str
    subagent_type: SubagentType
    description: str
    readonly: bool
    isolated_worktree: bool
    resumed: tasks.Task | None
    permitted: frozenset[str]
    instructions: str
    now: float


@dataclass(frozen=True)
class CodeChildPrepared:
    """Outcome of preparing an Atlas Code child session before launching its task."""

    error: str | None = None
    instruction_note: str = ""
    pending_binding: code_sessions.CodeSession | None = None


def code_subagent_tools(
    database: sqlite3.Connection,
    parent: tasks.Task,
    *,
    subagent_type: SubagentType,
    readonly: bool,
    offered: frozenset[str],
) -> frozenset[str] | None:
    """Return narrowed Atlas Code tools for coding subagents, or None outside Atlas Code."""
    if code_sessions.get(database, parent.session_id) is None:
        return None
    if subagent_type in ("executor", "clone"):
        allowed = _CODE_READONLY_TOOLS if readonly else _CODE_SUBAGENT_TOOLS
        return allowed & offered
    return None


def _validate_isolated_request(
    parent_code: code_sessions.CodeSession | None,
    *,
    readonly: bool,
) -> str | None:
    if parent_code is None:
        return "isolated_worktree is only available inside an Atlas Code session."
    if parent_code.device_id is not None:
        return "isolated_worktree is only supported for local repository workspaces."
    if readonly:
        return "readonly Subagents do not modify files and do not need isolated_worktree."
    return None


def _freeze_code_executor_session(
    database: sqlite3.Connection,
    request: CodeChildRequest,
    child_code: code_sessions.CodeSession,
    note: str,
) -> None:
    parent_session = find_session(database, request.parent.session_id)
    if parent_session is None:
        return
    child_model = (
        child_code.model_override.strip()
        if child_code.model_override and child_code.model_override.strip()
        else model_transports.model_of(parent_session.model, request.subagent_type)
    )
    full_instructions = (
        f"{request.instructions}\n\n{note}".strip() if note else request.instructions
    )
    kind = kind_of("child", request.subagent_type, subagent=True)
    users_own = pinned_for_the_user(
        database,
        request.child_session_id,
        trigger="job",
        toolset="child",
        parent_id=request.parent.id,
        from_atlas=False,
    )
    size = frozen_prompt.prompt_size(database, kind, users_own=users_own, model=child_model)
    tools, catalog = assemble_tools(
        "code", allowed=request.permitted, users_own=users_own, size=size
    )
    tools, catalog = narrow_tools(tools, catalog, request.permitted)
    moment = datetime.fromtimestamp(request.now, UTC)
    prompt = build_system_prompt(
        kind=kind_of("code"),
        trigger="job",
        model=child_model,
        started_at=moment,
        zone=rep_timezone(),
        tool_names=capability_names(tools, catalog),
        instructions=full_instructions,
        surface="code",
        readonly=request.readonly,
        size=size,
        code_session=child_code,
    )
    with transaction(database):
        create_session(
            database,
            request.child_session_id,
            source="job",
            model=child_model,
            now=request.now,
            instructions=full_instructions,
            surface="code",
        )
        freeze_tools(database, request.child_session_id, tools)
        freeze_tool_catalog(database, request.child_session_id, catalog)
        freeze_system_prompt(database, request.child_session_id, prompt)
        set_prompt_version(database, request.child_session_id, prompt_version(size))


def _child_session_binding(
    parent_code: code_sessions.CodeSession,
    request: CodeChildRequest,
    worktree: code_worktree_tasks.IsolatedWorktree | None,
) -> code_sessions.CodeSession:
    if worktree is not None:
        return code_sessions.CodeSession(
            session_id=request.child_session_id,
            workspace_root=worktree.worktree_path,
            device_id=None,
            branch=worktree.branch,
            repo=parent_code.repo,
            approval_mode=parent_code.approval_mode,
            model_override=parent_code.model_override,
            step_budget=parent_code.step_budget,
            updated_at=request.now,
            effort_override=parent_code.effort_override,
        )
    return code_sessions.CodeSession(
        session_id=request.child_session_id,
        workspace_root=parent_code.workspace_root,
        device_id=parent_code.device_id,
        branch=parent_code.branch,
        repo=parent_code.repo,
        approval_mode="plan" if request.readonly else parent_code.approval_mode,
        model_override=parent_code.model_override,
        step_budget=parent_code.step_budget,
        updated_at=request.now,
        effort_override=parent_code.effort_override,
    )


async def prepare_code_child(
    database: sqlite3.Connection,
    request: CodeChildRequest,
) -> CodeChildPrepared:
    """Validate and bind an Atlas Code child session, creating an isolated worktree if requested."""
    parent_code = code_sessions.get(database, request.parent.session_id)
    if request.isolated_worktree:
        error = _validate_isolated_request(parent_code, readonly=request.readonly)
        if error is not None:
            return CodeChildPrepared(error=error)
        if request.resumed is not None:
            return CodeChildPrepared()
    if parent_code is None or request.resumed is not None:
        return CodeChildPrepared()

    worktree: code_worktree_tasks.IsolatedWorktree | None = None
    note = ""
    if request.isolated_worktree:
        try:
            worktree = await asyncio.to_thread(
                code_worktree_tasks.create_task_worktree,
                parent_code.workspace_root,
                request.description,
                request.child_session_id,
            )
        except (OSError, ValueError, RuntimeError) as exc:
            return CodeChildPrepared(error=f"Could not create isolated worktree: {exc}")
        _OUTCOMES.pop(request.child_session_id, None)
        _WORKTREES[request.child_session_id] = worktree
        note = (
            f"You are working in an isolated git worktree at `{worktree.worktree_path}` on "
            f"branch `{worktree.branch}`. All your Code* tools operate in this worktree; edits "
            "here do not affect the parent workspace or sibling Subagents."
        )

    child_code = _child_session_binding(parent_code, request, worktree)
    if request.subagent_type == "executor":
        _freeze_code_executor_session(database, request, child_code, note)
    if find_session(database, request.child_session_id) is not None:
        code_sessions.upsert(database, child_code)
        return CodeChildPrepared(instruction_note=note)
    return CodeChildPrepared(instruction_note=note, pending_binding=child_code)


def bind_child_session(
    database: sqlite3.Connection,
    pending_binding: code_sessions.CodeSession | None,
) -> None:
    """Persist a deferred `code_sessions` binding once the child session row exists."""
    if (
        pending_binding is not None
        and find_session(database, pending_binding.session_id) is not None
    ):
        code_sessions.upsert(database, pending_binding)


def _outcome_view(outcome: code_worktree_tasks.WorktreeOutcome) -> JsonObject:
    return {
        "worktree_path": outcome.worktree_path,
        "worktree_branch": outcome.branch,
        "worktree_changed": outcome.changed,
        "worktree_cleaned": outcome.cleaned,
        "worktree_summary": outcome.summary,
    }


def worktree_view(
    database: sqlite3.Connection,
    parent: tasks.Task,
    child: tasks.Task,
) -> JsonObject:
    """Return isolated worktree status fields for `child`, finalizing once on terminal state."""
    if (cached := _OUTCOMES.get(child.session_id)) is not None:
        return _outcome_view(cached)
    parent_code = code_sessions.get(database, parent.session_id)
    child_code = code_sessions.get(database, child.session_id)
    if (
        parent_code is None
        or child_code is None
        or child_code.workspace_root == parent_code.workspace_root
    ):
        return {}
    if tasks.terminal(child) and (tracked := _WORKTREES.pop(child.session_id, None)) is not None:
        outcome = code_worktree_tasks.finalize_task_worktree(
            tracked.parent_workspace,
            tracked.worktree_path,
            tracked.branch,
            tracked.base_head,
        )
        _OUTCOMES[child.session_id] = outcome
        if outcome.cleaned:
            code_sessions.delete(database, child.session_id)
        return _outcome_view(outcome)
    return {
        "worktree_path": child_code.workspace_root,
        "worktree_branch": child_code.branch,
    }
