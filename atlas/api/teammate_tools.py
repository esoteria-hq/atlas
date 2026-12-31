"""Engine controls for `CreateTeammate`, `UpdateTeammateProfile`, and `SendToTeammate`."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from pydantic import ValidationError

from atlas.api import routines as rpc_routines
from atlas.api import teammate_code_sessions, teammate_kickstart, teammate_outcomes
from atlas.api.contracts.events import MessagePostedPayload
from atlas.api.contracts.routines import ScheduleTrigger
from atlas.api.contracts.teammates import MessageHandoffView, TeammateChangedPayload
from atlas.api.live_sessions import LiveSessions
from atlas.harness import frozen_prompt
from atlas.harness.agent import Agent
from atlas.memory.credentials import holds_a_credential
from atlas.memory.threats import first_threat_message
from atlas.proactive.schedules import clock_zone, cron_of, next_run
from atlas.store import routines, sessions, tasks, teammate_memories, teammates, vault
from atlas.store.chat_options import UNSET
from atlas.store.db import transaction
from atlas.store.teammate_memories import FactSource
from atlas.store.teammates import Teammate, TeammateCreateOptions, TeammateUpdateOptions
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.teammates import (
    ATLAS_CODE,
    CREATE_TEAMMATE,
    SEND_TO_TEAMMATE,
    TEAMMATE_OUTCOME,
    UPDATE_TEAMMATE_PROFILE,
    CreateTeammateParams,
    SendToTeammateParams,
    StarterRoutineParam,
    UpdateTeammateProfileParams,
)
from atlas.tools.untrusted import carries_a_secret

MAX_TEAMMATE_HOPS = 5
_TITLE_CHARS = 80


async def invoke(
    agent: Agent,
    tool: str,
    args: JsonObject,
    context: ToolContext,
    *,
    live_sessions: LiveSessions | None = None,
) -> str:
    """Dispatch a Teammate tool call from `routine_controls`."""
    if tool == CREATE_TEAMMATE:
        return _create_teammate(agent, args, context, live_sessions)
    if tool == UPDATE_TEAMMATE_PROFILE:
        return _update_profile(args, context, live_sessions)
    if tool == SEND_TO_TEAMMATE:
        return _send_to_teammate(agent, args, context, live_sessions)
    if tool == ATLAS_CODE:
        return await teammate_code_sessions.invoke(
            agent, args, context, live_sessions=live_sessions
        )
    if tool == TEAMMATE_OUTCOME:
        return teammate_outcomes.invoke(args, context, live_sessions=live_sessions)
    return tool_error(f"Unknown teammate tool {tool!r}.")


def _broadcast_changed(live_sessions: LiveSessions | None, teammate_id: str | None) -> None:
    if live_sessions is not None:
        live_sessions.tell_every_client(TeammateChangedPayload(teammate_id=teammate_id))


def _memory_refusal(database: sqlite3.Connection, fact: str) -> str | None:
    if threat := first_threat_message(fact):
        return threat
    if holds_a_credential(fact):
        return "Blocked: starter memory contains a service credential, which must not be stored."
    match vault.memory_refusal(database, [fact]):
        case "inTheVault":
            return (
                "Starter memory repeats a detail stored in the user's Vault. Keep Vault secrets "
                "out of teammate memory."
            )
        case "vaultShut":
            return (
                "The user's Vault cannot be opened right now, so starter memory cannot be "
                "verified against Vault entries."
            )
        case None:
            return None


def _prepare_starter_routines(
    items: list[StarterRoutineParam], *, now: float
) -> list[tuple[str, str, str | None, str, str, float | None]]:
    zone = clock_zone(None)
    prepared: list[tuple[str, str, str | None, str, str, float | None]] = []
    for item in items:
        name = " ".join(item.name.split())
        instruction = item.instruction.strip()
        if not name or not instruction:
            raise ValueError("Each starter routine needs a non-empty name and instruction.")
        if carries_a_secret(name) or carries_a_secret(instruction):
            raise ValueError("Keep passwords, keys, and private signed links out of routines.")
        if item.schedule and item.schedule.strip():
            cron = cron_of(item.schedule.strip())
            next_at = next_run(cron, zone, now)
            trigger_json = ScheduleTrigger(kind="schedule", cron=cron).model_dump_json()
            prepared.append((name, instruction, cron, zone, trigger_json, next_at))
        else:
            prepared.append((name, instruction, None, zone, "{}", None))
    return prepared


def _create_teammate(
    agent: Agent,
    args: JsonObject,
    context: ToolContext,
    live_sessions: LiveSessions | None,
) -> str:
    caller = teammates.find_by_session(context.database, context.session_id)
    if caller is None:
        return tool_error("CreateTeammate can only be called from a Teammate session.")
    try:
        params = CreateTeammateParams.model_validate(args)
    except ValidationError as error:
        return tool_error(str(error))

    cleaned_memories = [" ".join(raw.split()) for raw in params.starter_memories if raw.strip()]
    for fact in cleaned_memories:
        if refusal := _memory_refusal(context.database, fact):
            return tool_error(refusal)

    now = context.clock().timestamp()
    try:
        prepared_routines = _prepare_starter_routines(params.starter_routines, now=now)
        created = teammates.create_teammate(
            context.database,
            TeammateCreateOptions(
                name=params.name,
                label=params.label,
                description=params.description,
                avatar_color=params.avatar_color,
                avatar_shape=params.avatar_shape,
                created_by_teammate_id=caller.id,
            ),
            now=now,
        )
    except ValueError as error:
        return tool_error(str(error))

    source = FactSource(kind="profile", source_session_id=context.session_id)
    saved_memories: list[str] = []
    for fact in cleaned_memories:
        stored = teammate_memories.write_fact(
            context.database, created.id, fact, now=now, source=source
        )
        saved_memories.append(stored.fact)

    created_routines: list[dict[str, Any]] = []
    for name, instruction, schedule, zone, trigger_json, next_at in prepared_routines:
        saved = routines.save(
            context.database,
            routine_id=None,
            name=name,
            instruction=instruction,
            schedule=schedule,
            timezone=zone,
            enabled=False,
            next_at=next_at,
            now=now,
            trigger_json=trigger_json,
            follows_rep=True,
        )
        routines.bind_teammate(context.database, saved.id, created.id, created.session_id)
        rpc_routines.settle_memory(context.database, saved)
        created_routines.append({"id": saved.id, "name": saved.name, "enabled": False})

    if params.kickstart:
        teammate_kickstart.kickstart(agent, context.database, live_sessions, created, now=now)

    _broadcast_changed(live_sessions, created.id)
    if live_sessions is not None and created_routines:
        live_sessions.invalidate_pages("routines")

    return json.dumps(
        {
            "id": created.id,
            "name": created.name,
            "label": created.label,
            "session_id": created.session_id,
            "starter_memories": saved_memories,
            "starter_routines": created_routines,
            "message": (
                f"Created teammate {created.name} ({created.id}). Announce the new teammate to "
                "the user with their name, role, and any paused starter routines waiting to be "
                "reviewed and enabled."
            ),
        },
        ensure_ascii=False,
    )


def _resolve_profile_target(
    database: sqlite3.Connection, caller: Teammate, params: UpdateTeammateProfileParams
) -> tuple[Teammate | None, str | None]:
    if params.teammate_id is None and params.target_name is None:
        return caller, None
    target = (
        teammates.get_teammate(database, params.teammate_id)
        if params.teammate_id is not None
        else teammates.find_by_name(database, params.target_name or "")
    )
    if target is None:
        named = params.teammate_id or params.target_name
        return None, f"No active Teammate matched {named!r}; check your Team roster."
    return target, None


def _validate_profile_update(
    args: JsonObject, context: ToolContext
) -> tuple[Teammate, Teammate, TeammateUpdateOptions] | str:
    caller = teammates.find_by_session(context.database, context.session_id)
    if caller is None:
        return tool_error("UpdateTeammateProfile can only be called from a Teammate session.")
    try:
        params = UpdateTeammateProfileParams.model_validate(args)
    except ValidationError as error:
        return tool_error(str(error))

    target, missing_err = _resolve_profile_target(context.database, caller, params)
    options = TeammateUpdateOptions(
        name=params.name if params.name is not None else UNSET,
        label=params.label if params.label is not None else UNSET,
        description=params.description if params.description is not None else UNSET,
        avatar_color=params.avatar_color if params.avatar_color is not None else UNSET,
        avatar_shape=params.avatar_shape if params.avatar_shape is not None else UNSET,
        hidden=params.hidden if params.hidden is not None else UNSET,
    )
    empty = all(
        getattr(options, field) is UNSET
        for field in ("name", "label", "description", "avatar_color", "avatar_shape", "hidden")
    )
    problem = (
        missing_err
        if missing_err is not None or target is None
        else "Only the Primary teammate can update another teammate's profile."
        if target.id != caller.id and not caller.is_primary
        else "Only the Primary teammate can hide or show teammates in the sidebar."
        if params.hidden is not None and not caller.is_primary
        else "The Primary teammate cannot be hidden."
        if params.hidden is True and target.is_primary
        else "Provide at least one field to update on the Teammate profile."
        if empty
        else None
    )
    if problem is not None or target is None:
        return tool_error(problem or "Target Teammate not found.")
    return caller, target, options


def _update_profile(
    args: JsonObject, context: ToolContext, live_sessions: LiveSessions | None
) -> str:
    checked = _validate_profile_update(args, context)
    if isinstance(checked, str):
        return checked
    caller, target, options = checked

    now = context.clock().timestamp()
    try:
        updated = teammates.update_teammate(context.database, target.id, options, now=now)
    except (LookupError, ValueError) as error:
        return tool_error(str(error))

    frozen_prompt.refresh_if_frozen(context.database, updated.session_id)
    if updated.id != caller.id:
        frozen_prompt.refresh_if_frozen(context.database, caller.session_id)
    _broadcast_changed(live_sessions, updated.id)

    subject = "your" if updated.id == caller.id else f"{updated.name}'s"
    return json.dumps(
        {
            "id": updated.id,
            "name": updated.name,
            "label": updated.label,
            "description": updated.description,
            "avatar_color": updated.avatar_color,
            "avatar_shape": updated.avatar_shape,
            "hidden": updated.hidden,
            "session_id": updated.session_id,
            "message": f"Updated {subject} Teammate profile; changes apply on the next turn.",
        },
        ensure_ascii=False,
    )


def _resolve_target(
    database: sqlite3.Connection, params: SendToTeammateParams
) -> tuple[Teammate | None, str | None]:
    if params.teammate_id is None and params.name is None:
        return None, "Provide either teammate_id or name to choose the target Teammate."
    target = (
        teammates.get_teammate(database, params.teammate_id)
        if params.teammate_id is not None
        else teammates.find_by_name(database, params.name or "")
    )
    if target is None:
        named = params.teammate_id or params.name
        return None, f"No active Teammate matched {named!r}; check your Team roster."
    return target, None


def _current_inbound_hop(database: sqlite3.Connection, session_id: str) -> int:
    for message in reversed(sessions.active_messages(database, session_id)):
        if message.role != "user" or message.summary:
            continue
        if message.handoff_json:
            try:
                parsed = MessageHandoffView.model_validate_json(message.handoff_json)
            except ValidationError:
                continue
            if parsed.direction == "incoming":
                return max(1, parsed.hop_count)
        if not message.display_metadata.from_atlas and not message.display_metadata.hidden:
            return 0
    return 0


def _default_title(body: str, sender_name: str) -> str:
    first_line = " ".join(body.splitlines()[0].split()) if body.splitlines() else ""
    if not first_line:
        return f"Handoff from {sender_name}"
    if len(first_line) <= _TITLE_CHARS:
        return first_line
    return first_line[: _TITLE_CHARS - 1].rstrip() + "…"


def _inbound_runtime_note(sender: Teammate, *, title: str, body: str, hop_count: int) -> str:
    return (
        f"[Teammate handoff from {sender.name} (id: {sender.id}), "
        f"hop {hop_count}/{MAX_TEAMMATE_HOPS}]\n"
        f"Title: {title}\n\n"
        f"{body}\n\n"
        "Instructions for handling this Teammate handoff:\n"
        "- Handle this request using your own memory and tools.\n"
        f"- Reply back ONLY to {sender.name} via SendToTeammate.\n"
        "- Stay silent to the user (do not call SendToUser) unless an action requires the "
        "user's own approval or input."
    )


def _validate_send(
    args: JsonObject, context: ToolContext
) -> tuple[Teammate, Teammate, str, str, int] | str:
    sender = teammates.find_by_session(context.database, context.session_id)
    if sender is None:
        return tool_error("SendToTeammate can only be called from a Teammate session.")
    try:
        params = SendToTeammateParams.model_validate(args)
    except ValidationError as error:
        return tool_error(str(error))

    target, missing_err = _resolve_target(context.database, params)
    body = params.message.strip()
    next_hop = _current_inbound_hop(context.database, sender.session_id) + 1
    problem = (
        missing_err
        if missing_err is not None or target is None
        else "You cannot send a handoff message to yourself."
        if target.id == sender.id
        else "Handoff message cannot be empty."
        if not body
        else (
            f"Teammate handoff hop limit ({MAX_TEAMMATE_HOPS}) reached without a user message. "
            "Do not continue this teammate-to-teammate chain; report the current status back to "
            "the user."
        )
        if next_hop > MAX_TEAMMATE_HOPS
        else None
    )
    if problem is not None or target is None:
        return tool_error(problem or "Target Teammate not found.")
    title = (params.title or "").strip() or _default_title(body, sender.name)
    return sender, target, body, title, next_hop


def _send_to_teammate(
    agent: Agent,
    args: JsonObject,
    context: ToolContext,
    live_sessions: LiveSessions | None,
) -> str:
    checked = _validate_send(args, context)
    if isinstance(checked, str):
        return checked
    sender, target, body, title, next_hop = checked
    now = context.clock().timestamp()
    outgoing = MessageHandoffView(
        direction="outgoing",
        from_teammate_id=sender.id,
        from_teammate_name=sender.name,
        to_teammate_id=target.id,
        to_teammate_name=target.name,
        title=title,
        hop_count=next_hop,
    )
    incoming = outgoing.model_copy(update={"direction": "incoming"})
    runtime_note = _inbound_runtime_note(sender, title=title, body=body, hop_count=next_hop)

    with transaction(context.database):
        sender_message_id = sessions.add_message(
            context.database,
            sender.session_id,
            sessions.Message(
                role="assistant",
                content=body,
                display_metadata=sessions.DisplayMetadata(posted=True),
                handoff_json=outgoing.model_dump_json(),
            ),
            now=now,
        )
        queued = agent.admit(
            target.session_id,
            body,
            trigger="chat",
            toolset="chat",
            model_text=runtime_note,
            hidden=False,
            handoff_json=incoming.model_dump_json(),
        )
        tasks.requeue(context.database, queued, now=now)

    if live_sessions is not None:
        live_sessions.publish(sender.session_id, MessagePostedPayload(message_id=sender_message_id))
        live_sessions.publish(target.session_id, MessagePostedPayload(message_id=queued.message_id))
        live_sessions.invalidate_pages("chats")
        _broadcast_changed(live_sessions, sender.id)
        _broadcast_changed(live_sessions, target.id)

    return json.dumps(
        {
            "status": "queued",
            "task_id": queued.id,
            "from_teammate_id": sender.id,
            "to_teammate_id": target.id,
            "to_teammate_name": target.name,
            "title": title,
            "hop_count": next_hop,
            "message": (
                f"Queued async handoff to {target.name} (hop {next_hop}/{MAX_TEAMMATE_HOPS}). "
                f"{target.name} will run asynchronously and reply back when ready."
            ),
        },
        ensure_ascii=False,
    )
