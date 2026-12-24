"""Engine controls and completion delivery for Teammate-delegated Atlas Code sessions.

A Teammate launches or follows up on a dedicated Atlas Code session (`code_sessions` with
`teammate_id`), which appears in the Code bar and runs asynchronously via `TaskRecovery`.
When a delegated turn finishes or pauses waiting on the user, `deliver` wakes the owning Teammate
once with the outcome, changed files, and handoff return instructions.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from atlas import config, config_coding_agents
from atlas.api import chat_wakes, code_git_ops, code_worktrees
from atlas.api.code_git_handlers import remote_device
from atlas.api.code_git_ops import GitOpError, WorkspaceIdentity
from atlas.api.contracts.code_tools import CodeGitContextParams, CodeGitContextResult
from atlas.api.contracts.events import MessagePostedPayload
from atlas.api.contracts.teammates import (
    MessageHandoffView,
    TeammateChangedPayload,
)
from atlas.api.live_sessions import LiveSessions
from atlas.devices.devices import NotAnswered, Refused
from atlas.harness.agent import Agent
from atlas.store import (
    code_sessions,
    question_steps,
    sessions,
    tasks,
    teammate_code_runs,
    teammates,
)
from atlas.store.code_sessions import DEFAULT_CODE_HARNESS, CodeApprovalMode, CodeSession
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.store.teammate_code_runs import NewCodeRun, PendingCodeDelivery, RoutineOrigin
from atlas.store.teammates import Teammate
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.services import DeviceLine
from atlas.tools.teammates import AtlasCodeParams

_TITLE_CHARS = 80
_RESULT_CHARS = 6000
_SUMMARY_CHARS = 1200
_RECENT_SCAN = 200
_DEVICE_S = 30.0
_COMMANDS = "mac_commands"


@dataclass(frozen=True)
class _Call:
    agent: Agent
    caller: Teammate
    params: AtlasCodeParams
    context: ToolContext
    live_sessions: LiveSessions | None
    routine_id: str | None = None
    routine_name: str | None = None


@dataclass(frozen=True)
class _LaunchSpec:
    workspace: WorkspaceIdentity
    prompt: str
    title: str
    harness: str
    approval_mode: CodeApprovalMode
    model: str | None
    device_id: str | None


async def invoke(
    agent: Agent,
    args: JsonObject,
    context: ToolContext,
    *,
    live_sessions: LiveSessions | None = None,
) -> str:
    """Dispatch one `AtlasCode` tool action from `teammate_tools`."""
    resolved = _resolve_caller(context)
    if resolved is None:
        return tool_error(
            "AtlasCode can only be called from a Teammate session or a Teammate's routine."
        )
    caller, routine_id, routine_name = resolved
    try:
        params = AtlasCodeParams.model_validate(args)
    except ValidationError as error:
        return tool_error(str(error))

    handler = _HANDLERS.get(params.action)
    if handler is None:
        return tool_error(f"Unsupported AtlasCode action: {params.action!r}.")
    return await handler(
        _Call(agent, caller, params, context, live_sessions, routine_id, routine_name)
    )


def _resolve_caller(context: ToolContext) -> tuple[Teammate, str | None, str | None] | None:
    direct = teammates.find_by_session(context.database, context.session_id)
    if direct is not None:
        return direct, None, None
    task = context.run_state.task
    if task is None:
        return None
    row = context.database.execute(
        "SELECT r.teammate_id, r.id, r.name FROM routine_runs rr "
        "JOIN routines r ON r.id = rr.routine_id "
        "WHERE rr.task_id = ? AND r.deleted = 0 AND r.teammate_id IS NOT NULL LIMIT 1",
        (task.id,),
    ).fetchone()
    if row is None:
        return None
    member = teammates.get_teammate(context.database, str(row[0]))
    if member is None:
        return None
    return member, str(row[1]), str(row[2])


def _current_handoff_sender(
    database: sqlite3.Connection, session_id: str
) -> tuple[str, str] | None:
    """When the caller's latest user turn is an incoming Teammate handoff, return
    `(from_teammate_id, from_teammate_name)` so completion routes back to that Teammate."""
    for message in reversed(sessions.active_messages(database, session_id)):
        if message.role != "user" or message.summary:
            continue
        if message.handoff_json:
            try:
                parsed = MessageHandoffView.model_validate_json(message.handoff_json)
            except ValidationError:
                continue
            if parsed.direction == "incoming":
                return parsed.from_teammate_id, parsed.from_teammate_name
        if not message.display_metadata.from_atlas and not message.display_metadata.hidden:
            return None
    return None


def _default_title(prompt: str, repo: str) -> str:
    first_line = " ".join(prompt.strip().splitlines()[0].split()) if prompt.strip() else ""
    if not first_line:
        return f"Code task in {repo}" if repo else "Coding session"
    if len(first_line) <= _TITLE_CHARS:
        return first_line
    return first_line[: _TITLE_CHARS - 1].rstrip() + "…"


def _notify_ui(
    live_sessions: LiveSessions | None,
    teammate_id: str,
    *,
    code_session_id: str | None = None,
    message_id: int | None = None,
) -> None:
    if live_sessions is None:
        return
    if code_session_id is not None and message_id is not None:
        live_sessions.publish(code_session_id, MessagePostedPayload(message_id=message_id))
    live_sessions.invalidate_pages("chats")
    live_sessions.tell_every_client(TeammateChangedPayload(teammate_id=teammate_id))


async def _probe_workspace(
    devices: DeviceLine | None, workspace_root: str, device_id: str | None
) -> WorkspaceIdentity | str:
    device = remote_device(device_id)
    if device is None:
        try:
            return await asyncio.to_thread(code_git_ops.workspace_identity, workspace_root)
        except GitOpError as error:
            return str(error)
    if devices is None:
        return "Remote desktop devices are unavailable on this surface."
    try:
        answered = await devices.ask(
            _COMMANDS,
            "code.git_context",
            CodeGitContextParams(workspace=workspace_root).model_dump(
                mode="json", exclude_none=True
            ),
            within_s=_DEVICE_S,
            device_id=device,
            changes=False,
        )
        parsed = CodeGitContextResult.model_validate(answered.result)
    except (Refused, NotAnswered, ValidationError) as error:
        return f"Could not inspect remote workspace on {device}: {error}"
    branch = parsed.branch if parsed.branch and parsed.branch != "HEAD" else ""
    return WorkspaceIdentity(parsed.root, branch, Path(parsed.root).name)


async def _repos(call: _Call) -> str:
    recent = [
        bound
        for bound in code_sessions.list_sessions(call.context.database, limit=_RECENT_SCAN)
        if remote_device(bound.device_id) is None
    ]
    pairs = [(bound.workspace_root, bound.updated_at) for bound in recent]
    found = await asyncio.to_thread(
        code_git_ops.discover_local_repos,
        call.params.workspace_root,
        pairs,
        call.params.limit,
    )
    return json.dumps(
        {
            "repositories": [entry.model_dump(mode="json") for entry in found],
            "count": len(found),
        },
        ensure_ascii=False,
    )


def _queue_code_turn(
    call: _Call, code_session_id: str, prompt: str, title: str, *, now: float
) -> tasks.Task:
    handoff = _current_handoff_sender(call.context.database, call.context.session_id)
    queued = call.agent.admit(
        code_session_id,
        prompt,
        trigger="chat",
        toolset="code",
        surface="code",
        hidden=False,
    )
    tasks.requeue(call.context.database, queued, now=now)
    routine = (
        RoutineOrigin(name=call.routine_name or "", id=call.routine_id)
        if call.routine_id is not None or call.routine_name is not None
        else None
    )
    teammate_code_runs.record(
        call.context.database,
        NewCodeRun(
            code_session_id=code_session_id,
            code_task_id=queued.id,
            teammate_id=call.caller.id,
            title=title,
            reply_to_teammate_id=handoff[0] if handoff is not None else None,
            reply_to_teammate_name=handoff[1] if handoff is not None else None,
            routine=routine,
        ),
        now=now,
    )
    return queued


def _persist_launched_session(
    call: _Call, spec: _LaunchSpec, *, now: float
) -> tuple[str, tasks.Task]:
    code_session_id = str(uuid.uuid4())
    with transaction(call.context.database):
        sessions.create_session(
            call.context.database,
            code_session_id,
            source="chat",
            model=spec.model or config.language_model().model,
            now=now,
            surface="code",
        )
        sessions.set_title(call.context.database, code_session_id, spec.title, source="derived")
        code_sessions.upsert(
            call.context.database,
            CodeSession(
                session_id=code_session_id,
                workspace_root=spec.workspace.root,
                device_id=spec.device_id,
                branch=spec.workspace.branch,
                repo=spec.workspace.repo,
                approval_mode=spec.approval_mode,
                model_override=spec.model,
                updated_at=now,
                harness=spec.harness,
                teammate_id=call.caller.id,
            ),
        )
        queued = _queue_code_turn(call, code_session_id, spec.prompt, spec.title, now=now)
    return code_session_id, queued


async def _launch(call: _Call) -> str:
    params = call.params
    workspace_arg = (params.workspace_root or "").strip()
    prompt = (params.prompt or "").strip()
    if not workspace_arg:
        return tool_error(
            "Give `workspace_root` (a local repository path; call action='repos' to discover them)."
        )
    if not prompt:
        return tool_error("Give `prompt` with the coding goal, context, and verification criteria.")

    harness = (params.harness or DEFAULT_CODE_HARNESS).strip()
    if not code_sessions.is_valid_harness(harness) or (
        config_coding_agents.resolve_code_harness(harness) is None
    ):
        return tool_error(f"Unsupported coding harness: {harness!r}.")

    workspace = await _probe_workspace(
        call.context.services.devices, workspace_arg, params.device_id
    )
    if isinstance(workspace, str):
        return tool_error(workspace)

    title = (params.title or "").strip() or _default_title(prompt, workspace.repo)
    want_worktree = bool(
        params.create_worktree or params.worktree_name is not None or params.auto_create_pr
    )
    if want_worktree:
        branch_name = (
            params.worktree_name
            if params.worktree_name is not None
            else code_worktrees.derive_branch_name(title)
        )
        try:
            workspace = await code_worktrees.create_worktree_for_device_line(
                call.context.services.devices,
                workspace,
                device_id=params.device_id,
                worktree_name=branch_name,
                timeout_s=_DEVICE_S,
            )
        except code_worktrees.WorktreeError as error:
            return tool_error(str(error))

    launch_prompt = (
        f"{prompt}\n\n{code_worktrees.draft_pr_prompt(workspace.branch)}"
        if params.auto_create_pr
        else prompt
    )
    now = call.context.clock().timestamp()
    approval_mode: CodeApprovalMode = params.approval_mode or "auto"
    spec = _LaunchSpec(
        workspace=workspace,
        prompt=launch_prompt,
        title=title,
        harness=harness,
        approval_mode=approval_mode,
        model=params.model,
        device_id=params.device_id,
    )
    code_session_id, queued = _persist_launched_session(call, spec, now=now)
    _notify_ui(
        call.live_sessions,
        call.caller.id,
        code_session_id=code_session_id,
        message_id=queued.message_id,
    )
    place = workspace.repo or workspace.root
    branch_note = f" on isolated branch `{workspace.branch}`" if want_worktree else ""
    return json.dumps(
        {
            "status": "queued",
            "code_session_id": code_session_id,
            "task_id": queued.id,
            "title": title,
            "workspace_root": workspace.root,
            "repo": workspace.repo,
            "branch": workspace.branch,
            "worktree": want_worktree,
            "auto_create_pr": params.auto_create_pr,
            "approval_mode": approval_mode,
            "harness": harness,
            "teammate_id": call.caller.id,
            "message": (
                f"Started Atlas Code session “{title}” ({code_session_id}) in {place}{branch_note}."
                " It runs asynchronously in the Code bar and wakes you when finished. "
                "Do not poll get in a loop."
            ),
        },
        ensure_ascii=False,
    )


async def _reply(call: _Call) -> str:
    params = call.params
    code_session_id = (params.code_session_id or "").strip()
    prompt = (params.prompt or "").strip()
    if not code_session_id:
        return tool_error("Give `code_session_id` to reply to an Atlas Code session.")
    if not prompt:
        return tool_error("Give `prompt` with the follow-up coding instruction.")

    bound = code_sessions.get(call.context.database, code_session_id)
    if bound is None:
        return tool_error(f"No Atlas Code session {code_session_id!r} exists.")
    if bound.teammate_id != call.caller.id and not params.confirm:
        return tool_error(
            f"Atlas Code session {code_session_id} was not launched by you. "
            "Pass confirm: true only if the user explicitly asked you to act on it."
        )

    now = call.context.clock().timestamp()
    current = tasks.current(call.context.database, code_session_id)
    if (
        params.mode == "steer"
        and current is not None
        and current.status == "running"
        and call.agent.steer(current.id, prompt) is not None
    ):
        _notify_ui(call.live_sessions, bound.teammate_id or call.caller.id)
        return json.dumps(
            {
                "status": "steered",
                "code_session_id": code_session_id,
                "task_id": current.id,
                "message": (
                    "Steered the running Atlas Code session in flight. "
                    "You will still be woken when its turn finishes."
                ),
            },
            ensure_ascii=False,
        )

    if (
        params.mode == "interrupt"
        and current is not None
        and current.status in TASKS.group("unfinished")
    ):
        _stop_running_task(call, code_session_id, current, now=now)

    found_session = sessions.find_session(call.context.database, code_session_id)
    title = (found_session.title if found_session else "") or _default_title(prompt, bound.repo)

    with transaction(call.context.database):
        queued = _queue_code_turn(call, code_session_id, prompt, title, now=now)

    _notify_ui(
        call.live_sessions,
        bound.teammate_id or call.caller.id,
        code_session_id=code_session_id,
        message_id=queued.message_id,
    )
    return json.dumps(
        {
            "status": "queued",
            "code_session_id": code_session_id,
            "task_id": queued.id,
            "title": title,
            "message": (
                f"Queued follow-up on Atlas Code session “{title}” ({code_session_id}). "
                "You will be woken automatically when it finishes."
            ),
        },
        ensure_ascii=False,
    )


async def _list_sessions(call: _Call) -> str:
    bound_list = (
        code_sessions.list_by_teammate(
            call.context.database, call.caller.id, limit=call.params.limit
        )
        if call.params.scope == "mine"
        else code_sessions.list_sessions(call.context.database, limit=call.params.limit)
    )
    items: list[dict[str, Any]] = []
    for bound in bound_list:
        stored_session = sessions.find_session(call.context.database, bound.session_id)
        latest_task = tasks.latest_top_level(call.context.database, bound.session_id)
        owner = (
            teammates.get_teammate(call.context.database, bound.teammate_id)
            if bound.teammate_id
            else None
        )
        items.append(
            {
                "code_session_id": bound.session_id,
                "title": (stored_session.title if stored_session else "") or "",
                "workspace_root": bound.workspace_root,
                "repo": bound.repo,
                "branch": bound.branch,
                "harness": bound.harness,
                "approval_mode": bound.approval_mode,
                "teammate_id": bound.teammate_id,
                "teammate_name": owner.name if owner else None,
                "status": latest_task.status if latest_task else "idle",
                "updated_at": bound.updated_at,
            }
        )
    return json.dumps({"sessions": items, "count": len(items)}, ensure_ascii=False)


def _latest_assistant_summary(database: sqlite3.Connection, session_id: str, limit: int) -> str:
    for message in reversed(sessions.active_messages(database, session_id)):
        if message.role == "assistant" and message.content.strip():
            text = message.content.strip()
            return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
    return ""


async def _local_git_summary(bound: CodeSession) -> dict[str, Any] | None:
    if remote_device(bound.device_id) is not None:
        return None
    try:
        status = await asyncio.to_thread(code_git_ops.git_status, bound.workspace_root)
    except GitOpError:
        return None
    return {
        "branch": status.branch or bound.branch,
        "changed_files": [f.path for f in status.files[:30]],
        "changed_count": len(status.files),
        "ahead": status.ahead,
        "behind": status.behind,
    }


async def _get_session(call: _Call) -> str:
    code_session_id = (call.params.code_session_id or "").strip()
    if not code_session_id:
        return tool_error("Give `code_session_id` to inspect an Atlas Code session.")
    bound = code_sessions.get(call.context.database, code_session_id)
    if bound is None:
        return tool_error(f"No Atlas Code session {code_session_id!r} exists.")
    stored_session = sessions.find_session(call.context.database, code_session_id)
    latest_task = tasks.latest_top_level(call.context.database, code_session_id)
    owner = (
        teammates.get_teammate(call.context.database, bound.teammate_id)
        if bound.teammate_id
        else None
    )
    summary = _latest_assistant_summary(call.context.database, code_session_id, _SUMMARY_CHARS)
    if not summary and latest_task and latest_task.result:
        summary = latest_task.result.strip()[:_SUMMARY_CHARS]
    git_summary = await _local_git_summary(bound)
    payload: dict[str, Any] = {
        "code_session_id": bound.session_id,
        "title": (stored_session.title if stored_session else "") or "",
        "workspace_root": bound.workspace_root,
        "repo": bound.repo,
        "branch": (git_summary["branch"] if git_summary else bound.branch) or bound.branch,
        "harness": bound.harness,
        "approval_mode": bound.approval_mode,
        "teammate_id": bound.teammate_id,
        "teammate_name": owner.name if owner else None,
        "status": latest_task.status if latest_task else "idle",
        "wait_reason": latest_task.wait_reason if latest_task else None,
        "last_summary": summary,
    }
    if git_summary is not None:
        payload["git"] = git_summary
    return json.dumps(payload, ensure_ascii=False)


def _stop_running_task(
    call: _Call, code_session_id: str, current: tasks.Task, *, now: float
) -> None:
    if call.live_sessions is not None and (live := call.live_sessions.get(code_session_id)):
        live.interrupt()
    tasks.stop(call.context.database, current.id, now=now, keeping_hand_overs=True)
    call.agent.stop_descendants(current.id)
    if (run := teammate_code_runs.find_by_task(call.context.database, current.id)) is not None:
        teammate_code_runs.claim_delivery(call.context.database, run.id, now=now)


async def _stop_session(call: _Call) -> str:
    code_session_id = (call.params.code_session_id or "").strip()
    if not code_session_id:
        return tool_error("Give `code_session_id` to stop an Atlas Code session.")
    bound = code_sessions.get(call.context.database, code_session_id)
    if bound is None:
        return tool_error(f"No Atlas Code session {code_session_id!r} exists.")
    if bound.teammate_id != call.caller.id and not call.params.confirm:
        return tool_error(
            f"Atlas Code session {code_session_id} was not launched by you. "
            "Pass confirm: true only if the user explicitly asked you to stop it."
        )
    current = tasks.current(call.context.database, code_session_id)
    if current is None or current.status not in TASKS.group("unfinished"):
        return json.dumps(
            {
                "status": "not_running",
                "code_session_id": code_session_id,
                "message": "That Atlas Code session is not currently running.",
            },
            ensure_ascii=False,
        )
    _stop_running_task(call, code_session_id, current, now=call.context.clock().timestamp())
    _notify_ui(call.live_sessions, bound.teammate_id or call.caller.id)
    return json.dumps(
        {
            "status": "stopped",
            "code_session_id": code_session_id,
            "task_id": current.id,
            "message": "Stopped the active Atlas Code run.",
        },
        ensure_ascii=False,
    )


_HANDLERS: dict[str, Callable[[_Call], Awaitable[str]]] = {
    "repos": _repos,
    "launch": _launch,
    "reply": _reply,
    "list": _list_sessions,
    "get": _get_session,
    "stop": _stop_session,
}


def deliver(
    agent: Agent,
    live_sessions: LiveSessions,
    database: sqlite3.Connection,
    *,
    now: float,
) -> int:
    """Wake the owning Teammate whenever a delegated Atlas Code run finishes or pauses waiting."""
    delivered = 0
    for pending in teammate_code_runs.pending_deliveries(database):
        if pending.task_status == "waiting":
            if _deliver_waiting(agent, live_sessions, database, pending, now=now):
                delivered += 1
        elif _deliver_finished(agent, live_sessions, database, pending, now=now):
            delivered += 1
    return delivered


def _pending_waiting_details(
    database: sqlite3.Connection,
    code_session_id: str,
    code_task_id: str,
    wait_reason: str | None,
) -> tuple[str, list[str]]:
    lines: list[str] = []
    tokens: list[str] = []
    pending_cards = database.execute(
        "SELECT id, heading, summary FROM approvals "
        "WHERE session_id = ? AND status = 'pending' ORDER BY created_at ASC",
        (code_session_id,),
    ).fetchall()
    for card_id, heading, summary in pending_cards:
        cid = str(card_id)
        tokens.append(f"approval:{cid}")
        label = str(heading or summary or "Approval needed").strip()
        lines.append(f"- [approval] {label} (card_id: {cid})")
    if wait_reason == "answer":
        newest = question_steps.newest(database, code_task_id)
        asked = question_steps.questions_asked(newest[1]) if newest else None
        q_text = (
            "; ".join(q.question for q in asked) if asked else "Needs clarification to proceed."
        )
        q_id = newest[0] if newest else code_task_id
        tokens.append(f"question:{q_id}")
        lines.append(f"- [question] {q_text}")
    return "|".join(tokens), lines


def _deliver_waiting(
    agent: Agent,
    live_sessions: LiveSessions,
    database: sqlite3.Connection,
    pending: PendingCodeDelivery,
    *,
    now: float,
) -> bool:
    owner = teammates.get_teammate(database, pending.run.teammate_id)
    if owner is None:
        return False
    waiting_key, lines = _pending_waiting_details(
        database, pending.run.code_session_id, pending.run.code_task_id, pending.wait_reason
    )
    if not waiting_key:
        return False
    if not teammate_code_runs.claim_waiting_notice(database, pending.run.id, waiting_key):
        return False

    header_lines = [
        f"[BackgroundTaskCompletion] Your Atlas Code session “{pending.run.title}” "
        f"(code_session_id: {pending.run.code_session_id}) paused waiting on input:"
    ]
    if pending.run.routine_name:
        header_lines.append(f"Triggered by routine: “{pending.run.routine_name}”")
    note = "\n".join(
        [
            *header_lines,
            *lines,
            "",
            "If this is a question you can answer directly from your memory or workspace context, "
            "reply to the coding session with AtlasCode (action='reply') without interrupting the "
            "user. If it needs the user's approval or decision, inform the user concisely via "
            "SendToUser.",
        ]
    )
    with transaction(database):
        chat_wakes.own_turn(agent, database, owner.session_id, note, now=now)
    _notify_ui(live_sessions, owner.id)
    return True


def _local_changed_files_line(database: sqlite3.Connection, code_session_id: str) -> str:
    bound = code_sessions.get(database, code_session_id)
    if bound is None:
        return ""
    return code_worktrees.local_git_summary_lines(
        workspace_root=bound.workspace_root,
        repo=bound.repo,
        branch=bound.branch,
        device_id=bound.device_id,
    )


def _completion_note(
    database: sqlite3.Connection, pending: PendingCodeDelivery, summary: str
) -> str:
    run = pending.run
    header = (
        f"[BackgroundTaskCompletion] Your Atlas Code session “{run.title}” "
        f"(code_session_id: {run.code_session_id}) ended with status: {pending.task_status}."
    )
    parts = [header]
    meta_lines: list[str] = []
    if run.routine_name:
        meta_lines.append(f"Triggered by routine: “{run.routine_name}”")
    if git_lines := _local_changed_files_line(database, run.code_session_id):
        meta_lines.append(git_lines)
    if pr_url := code_worktrees.extract_pr_url(summary):
        meta_lines.append(f"Pull request: {pr_url}")
    if meta_lines:
        parts.append("\n".join(meta_lines))
    parts.append(f"Coding agent report:\n{summary or '(no final report text)'}")
    if run.reply_to_teammate_id and run.reply_to_teammate_name:
        parts.append(
            "Next step: Review the coding agent's report. If anything in scope is incomplete or "
            "unverified, send a follow-up with AtlasCode (action='reply'). Once the work is ready "
            f"or blocked, reply back to {run.reply_to_teammate_name} via SendToTeammate "
            f"(Reply back to {run.reply_to_teammate_name} via SendToTeammate and stay silent to "
            "the user unless user approval or input is needed)."
        )
    elif run.routine_name:
        parts.append(
            f"Next step: This coding run was triggered by your routine “{run.routine_name}”. "
            "Review the coding agent's report; if anything in scope is incomplete or needs a "
            "quick fix, send a follow-up with AtlasCode (action='reply'). Once ready, deliver "
            "a concise routine digest to the user via SendToUser (end_turn: true) leading with "
            "the outcome, branch/PR link if available, and verification status."
        )
    else:
        parts.append(
            "Next step: Review the coding agent's report. If anything in scope is incomplete or "
            "needs a quick fix, send a follow-up with AtlasCode (action='reply') automatically. "
            "Once ready, inform the user concisely via SendToUser (end_turn: true), leading with "
            "the concrete result without exposing internal session IDs unless helpful."
        )
    return "\n\n".join(parts)


def _deliver_finished(
    agent: Agent,
    live_sessions: LiveSessions,
    database: sqlite3.Connection,
    pending: PendingCodeDelivery,
    *,
    now: float,
) -> bool:
    owner = teammates.get_teammate(database, pending.run.teammate_id)
    if owner is None:
        teammate_code_runs.claim_delivery(database, pending.run.id, now=now)
        return False
    if not teammate_code_runs.claim_delivery(database, pending.run.id, now=now):
        return False

    summary = _latest_assistant_summary(database, pending.run.code_session_id, _RESULT_CHARS)
    if not summary:
        summary = pending.task_result.strip()[:_RESULT_CHARS]
    note = _completion_note(database, pending, summary)
    with transaction(database):
        chat_wakes.own_turn(agent, database, owner.session_id, note, now=now)
    _notify_ui(live_sessions, owner.id)
    return True
