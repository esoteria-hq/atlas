"""Remote desktop prompt hydration for Atlas Code (`code.git_context` + `code.skills`)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable, Collection, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

from atlas.files_computer import ENGINE_MACHINE_ID
from atlas.harness.code_prompt import (
    INSTRUCTION_CANDIDATES,
    REMOTE_CONTEXT_TIMEOUT_S,
    RemoteCodeContext,
    format_remote_skill_index,
)
from atlas.store import code_sessions, run_kind, tasks
from atlas.store.code_sessions import CodeSession
from atlas.store.frozen_prompts import freeze_system_prompt
from atlas.store.sessions import find_session
from atlas.tools.registry import DeviceLine

if TYPE_CHECKING:
    from atlas.harness.events import RunEvent
    from atlas.harness.loop import RunContext


def _ordered_remote_instructions(raw: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw, Mapping):
        return ()
    entries = {
        str(path): str(content).strip()
        for path, content in cast(Mapping[object, object], raw).items()
        if isinstance(path, str) and isinstance(content, str) and content.strip()
    }
    preferred = [
        (candidate, entries.pop(candidate))
        for candidate in INSTRUCTION_CANDIDATES
        if candidate in entries
    ]
    remaining = [(path, entries[path]) for path in sorted(entries)]
    return tuple(preferred + remaining)


async def fetch_remote_code_context(
    devices: DeviceLine | None,
    code_session: CodeSession | None,
    *,
    within_s: float = REMOTE_CONTEXT_TIMEOUT_S,
) -> RemoteCodeContext | None:
    """Fetch `code.git_context` and `code.skills` from a paired remote device with a short timeout
    and graceful fallback to None when offline or unreachable."""
    if (
        devices is None
        or code_session is None
        or code_session.device_id is None
        or code_session.device_id == ENGINE_MACHINE_ID
    ):
        return None
    device_id = code_session.device_id
    workspace = code_session.workspace_root

    async def _ask_safe(method: str, params: dict[str, object]) -> Mapping[str, object] | None:
        try:
            answered = await devices.ask(
                "mac_commands",
                method,
                params,
                within_s=within_s,
                device_id=device_id,
            )
        except (TimeoutError, OSError, RuntimeError, ValueError):
            return None
        result = getattr(answered, "result", answered)
        return cast(Mapping[str, object], result) if isinstance(result, Mapping) else None

    git_res, skills_res = await asyncio.gather(
        _ask_safe("code.git_context", {"workspace": workspace}),
        _ask_safe("code.skills", {"workspace": workspace, "action": "list"}),
    )
    if git_res is None and skills_res is None:
        return None
    branch = (
        str(git_res["branch"]).strip()
        if git_res and isinstance(git_res.get("branch"), str) and str(git_res["branch"]).strip()
        else None
    )
    status_summary = (
        str(git_res["status_summary"]).strip()
        if git_res
        and isinstance(git_res.get("status_summary"), str)
        and str(git_res["status_summary"]).strip()
        else None
    )
    instructions = _ordered_remote_instructions(
        git_res.get("instruction_files") if git_res else None
    )
    raw_categories = skills_res.get("categories") if skills_res else None
    categories = (
        [
            cast(Mapping[str, object], item)
            for item in cast(list[object], raw_categories)
            if isinstance(item, Mapping)
        ]
        if isinstance(raw_categories, list)
        else []
    )
    skill_index = format_remote_skill_index(categories)
    return RemoteCodeContext(
        branch=branch,
        status_summary=status_summary,
        instructions=instructions,
        skill_index=skill_index,
    )


@dataclass(frozen=True)
class RemoteHydration:
    """Inputs needed to hydrate a paired-device Atlas Code prompt on first turn."""

    devices: DeviceLine | None
    hydrated: set[str]
    task: tasks.Task
    tool_names: Collection[str]
    model: str


async def _hydrate_remote_prompt(run_context: RunContext, req: RemoteHydration) -> str:
    if req.devices is None or req.task.session_id in req.hydrated:
        return run_context.instructions
    database = run_context.connection
    code_session = code_sessions.get(database, req.task.session_id)
    if code_session is None or code_session.device_id is None:
        return run_context.instructions
    remote = await fetch_remote_code_context(req.devices, code_session)
    if remote is None:
        return run_context.instructions
    from atlas.harness.prompt import Surface, build_system_prompt

    session = find_session(database, req.task.session_id)
    started_at = (
        datetime.fromtimestamp(session.started_at, UTC)
        if session is not None
        else run_context.clock()
    )
    kind = run_kind.kind_of(
        req.task.toolset, req.task.subagent_type, subagent=req.task.parent_id is not None
    )
    effective = replace(code_session, branch=remote.branch) if remote.branch else code_session
    updated = build_system_prompt(
        kind=kind,
        trigger=req.task.trigger,
        model=req.model,
        started_at=started_at,
        zone=run_context.zone,
        tool_names=req.tool_names,
        instructions=session.instructions if session is not None else None,
        surface=cast(Surface | None, session.surface) if session is not None else "code",
        readonly=req.task.readonly,
        code_session=effective,
        git_status=remote.status_summary,
        remote_instructions=remote.instructions,
        remote_skill_index=remote.skill_index,
    )
    freeze_system_prompt(database, req.task.session_id, updated)
    req.hydrated.add(req.task.session_id)
    return updated


def _needs_remote_checkpoint(task: tasks.Task) -> bool:
    return task.parent_id is None and task.subagent_type is None and task.iterations == 0


def stream_hydrated_turns(
    run_turns_fn: Callable[[RunContext], AsyncGenerator[RunEvent]],
    run_context: RunContext,
    hydration: RemoteHydration,
) -> AsyncGenerator[RunEvent]:
    """Hydrate remote Atlas Code instructions/skills once and capture per-turn checkpoints."""
    needs_hydration = hydration.task.session_id not in hydration.hydrated
    needs_checkpoint = _needs_remote_checkpoint(hydration.task)
    if hydration.devices is None or (not needs_hydration and not needs_checkpoint):
        return run_turns_fn(run_context)

    async def _stream() -> AsyncGenerator[RunEvent]:
        from atlas.harness import code_run

        instructions = await _hydrate_remote_prompt(run_context, hydration)
        await code_run.capture_remote_turn_checkpoint(
            run_context.connection, hydration.devices, hydration.task
        )
        effective = (
            replace(run_context, instructions=instructions)
            if instructions != run_context.instructions
            else run_context
        )
        async for event in run_turns_fn(effective):
            yield event

    return _stream()
