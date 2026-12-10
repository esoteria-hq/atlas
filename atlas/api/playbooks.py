"""Playbook RPC handlers and shared routine-backed adoption control for `ManagePlaybook`."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfoNotFoundError

from atlas.api import routines as rpc_routines
from atlas.api.contracts.events import JsonValue
from atlas.api.contracts.playbooks import (
    PlaybookAdoptParams,
    PlaybookAdoptResult,
    PlaybookConfigureParams,
    PlaybookConfigureResult,
    PlaybookInspectParams,
    PlaybookInspectResult,
    PlaybookListParams,
    PlaybookListResult,
    PlaybookSpecView,
    PlaybookStatusEntry,
    PlaybookStatusParams,
    PlaybookStatusResult,
    PlaybookView,
)
from atlas.api.contracts.routines import RoutineSaveParams, ScheduleTrigger
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.routine_chat import ToolConnection
from atlas.api.routines import Connection, RunAccounts
from atlas.api.rpc_errors import RpcError
from atlas.harness.agent import Agent
from atlas.proactive.schedules import cron_of
from atlas.skills import catalog
from atlas.store import playbooks as playbook_store
from atlas.store import routine_cards, routine_rate_limit, routines
from atlas.store.db import transaction
from atlas.tools.registry import JsonObject, ToolContext, tool_error


def _view_of(entry: playbook_store.PlaybookCatalogEntry) -> PlaybookView:
    return PlaybookView(
        id=entry.id,
        name=entry.name,
        description=entry.description,
        origin=entry.origin,
        version=entry.version,
        include_tools=list(entry.include_tools),
        playbook=PlaybookSpecView(
            default_schedule=entry.spec.default_schedule,
            needs=list(entry.spec.needs),
            preferences=list(entry.spec.preferences),
            never=list(entry.spec.never),
            getting_started=entry.spec.getting_started,
            starts_enabled=entry.spec.starts_enabled,
        ),
        adopted=entry.adopted,
        routine_id=entry.routine_id,
        enabled=entry.enabled,
        preferences=cast(dict[str, JsonValue], entry.preferences),
        state=cast(dict[str, JsonValue], entry.state),
    )


async def _listing(connection: Connection, _: PlaybookListParams) -> PlaybookListResult:
    entries = playbook_store.list_playbooks(connection.database)
    return PlaybookListResult(playbooks=[_view_of(entry) for entry in entries])


async def _inspect_playbook(
    connection: Connection, params: PlaybookInspectParams
) -> PlaybookInspectResult:
    try:
        skill = playbook_store.find_playbook(params.playbook_id)
        raw = catalog.read_member(skill.directory, "SKILL.md").decode("utf-8")
        spec = catalog.playbook_spec(catalog.parse(raw).get("playbook"))
        if spec is None:
            raise ValueError(f"Skill {skill.id!r} is not an adoptable Playbook.")
        live_version = catalog.package_version(skill.directory)
    except (ValueError, OSError, UnicodeError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    entries = {entry.id: entry for entry in playbook_store.list_playbooks(connection.database)}
    existing = entries.get(skill.id)
    view = (
        _view_of(existing)
        if existing is not None
        else PlaybookView(
            id=skill.id,
            name=skill.name,
            description=skill.description,
            origin=skill.origin,
            version=live_version,
            include_tools=list(skill.include_tools),
            playbook=PlaybookSpecView(
                default_schedule=spec.default_schedule,
                needs=list(spec.needs),
                preferences=list(spec.preferences),
                never=list(spec.never),
                getting_started=spec.getting_started,
                starts_enabled=spec.starts_enabled,
            ),
            adopted=False,
        )
    )
    return PlaybookInspectResult(playbook=view, instructions=catalog.recipe(raw).strip())


async def _adopt_playbook(
    connection: Connection, params: PlaybookAdoptParams
) -> PlaybookAdoptResult:
    return _adopt_core(
        connection,
        _AdoptOptions(
            playbook_id=params.playbook_id,
            name=params.name,
            schedule=params.schedule,
            timezone=params.timezone,
            preferences=params.preferences,
            state=params.state,
            activate=params.activate,
        ),
    )


async def _configure_playbook(
    connection: Connection, params: PlaybookConfigureParams
) -> PlaybookConfigureResult:
    if params.preferences is None and params.state is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Provide preferences and/or state to update.")
    try:
        updated = playbook_store.configure(
            connection.database,
            params.routine_id,
            preferences=params.preferences,
            state=params.state,
            now=connection.accounts.clock().timestamp(),
        )
    except (ValueError, OSError, UnicodeError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return PlaybookConfigureResult(
        playbook_id=updated.playbook_id,
        routine_id=updated.routine_id,
        preferences=cast(dict[str, JsonValue], updated.preferences),
        state=cast(dict[str, JsonValue], updated.state),
        updated_at=updated.updated_at,
    )


async def _status(connection: Connection, _: PlaybookStatusParams) -> PlaybookStatusResult:
    now = connection.accounts.clock().timestamp()
    rate = routine_rate_limit.check(connection.database, now=now)
    adoptions: list[PlaybookStatusEntry] = []
    for item in playbook_store.list_adoptions(connection.database):
        routine = routines.find(connection.database, item.routine_id)
        if routine is None or routine.deleted:
            continue
        live_version = ""
        playbook_name = item.playbook_id.rpartition(":")[2] or item.playbook_id
        try:
            skill = playbook_store.find_playbook(item.playbook_id)
            live_version = catalog.package_version(skill.directory)
            playbook_name = skill.name
        except (ValueError, OSError):
            pass
        adoptions.append(
            PlaybookStatusEntry(
                routine_id=routine.id,
                routine_name=routine.name,
                playbook_id=item.playbook_id,
                playbook_name=playbook_name,
                live_version=live_version,
                enabled=routine.enabled,
                schedule=routine.schedule,
                next_at=routine.next_at,
                preferences=cast(dict[str, JsonValue], item.preferences),
                state=cast(dict[str, JsonValue], item.state),
                adopted_at=item.adopted_at,
                updated_at=item.updated_at,
            )
        )
    return PlaybookStatusResult(
        adoptions=adoptions,
        runs_last_hour=rate.runs_last_hour,
        max_runs_per_hour=rate.max_runs_per_hour,
    )


async def control(
    agent: Agent, accounts: RunAccounts, _tool: str, args: JsonObject, context: ToolContext
) -> str:
    """Shared routine-backed adoption handler for the `ManagePlaybook` tool."""
    playbook_id = str(args.get("playbook_id") or "").strip()
    if not playbook_id:
        return tool_error("Give playbook_id to adopt a Playbook.")
    prefs = args.get("preferences")
    state = args.get("state")
    if prefs is not None and not isinstance(prefs, dict):
        return tool_error("preferences must be a JSON object.")
    if state is not None and not isinstance(state, dict):
        return tool_error("state must be a JSON object.")
    activate = args.get("activate")
    if activate is not None and not isinstance(activate, bool):
        return tool_error("activate must be true or false.")
    connection = ToolConnection(context.database, agent, accounts, context.services.devices)
    try:
        result = _adopt_core(
            connection,
            _AdoptOptions(
                playbook_id=playbook_id,
                name=str(args["name"]).strip() if isinstance(args.get("name"), str) else None,
                schedule=(
                    str(args["schedule"]).strip() if isinstance(args.get("schedule"), str) else None
                ),
                timezone=(
                    str(args["timezone"]).strip() if isinstance(args.get("timezone"), str) else None
                ),
                preferences=cast(Mapping[str, object], prefs) if prefs is not None else {},
                state=cast(Mapping[str, object], state) if state is not None else {},
                activate=activate,
                extra_roots=context.catalog.skill_roots,
            ),
        )
    except (RpcError, ValueError, OSError, UnicodeError) as error:
        message = error.message if isinstance(error, RpcError) else str(error)
        return tool_error(message)
    with transaction(context.database):
        routines.ask_in(context.database, result.routine_id, context.session_id)
        routine_cards.shown(
            context.database,
            context.session_id,
            result.routine_id,
            context.clock().timestamp(),
        )
    return result.model_dump_json()


@dataclass(frozen=True)
class _AdoptOptions:
    playbook_id: str
    name: str | None = None
    schedule: str | None = None
    timezone: str | None = None
    preferences: Mapping[str, object] = field(default_factory=dict[str, object])
    state: Mapping[str, object] = field(default_factory=dict[str, object])
    activate: bool | None = None
    extra_roots: list[tuple[str, Path]] | None = None


def _adopt_core(connection: Connection, options: _AdoptOptions) -> PlaybookAdoptResult:
    now = connection.accounts.clock().timestamp()
    try:
        skill = playbook_store.find_playbook(options.playbook_id, extra_roots=options.extra_roots)
        raw = catalog.read_member(skill.directory, "SKILL.md").decode("utf-8")
        spec = catalog.playbook_spec(catalog.parse(raw).get("playbook"))
        if spec is None:
            raise ValueError(f"Skill {skill.id!r} is not an adoptable Playbook.")
        live_version = catalog.package_version(skill.directory)
        playbook_store.validate_preferences(spec, options.preferences)
        chosen_schedule = options.schedule or spec.default_schedule
        if not chosen_schedule:
            raise ValueError("Provide a schedule for a Playbook without a default_schedule.")
        cron = cron_of(chosen_schedule)
        enabled = spec.starts_enabled if options.activate is None else options.activate
        routine_name = (
            options.name or skill.name.removeprefix("playbook-").replace("-", " ").title()
        )
        save_params = RoutineSaveParams(
            name=routine_name,
            instruction=(
                f"Run the live {skill.name} Playbook. Always follow the live Playbook instructions "
                "and Never guardrails injected into this routine."
            ),
            description=skill.description,
            trigger=ScheduleTrigger(kind="schedule", cron=cron, timezone=options.timezone),
            enabled=enabled,
        )
    except (ValueError, OSError, UnicodeError, ZoneInfoNotFoundError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    saved = rpc_routines.save_definition(connection, save_params, timing=routines.FLEXIBLE).routine
    try:
        adopted = playbook_store.adopt(
            connection.database,
            saved.id,
            skill.id,
            preferences=options.preferences,
            state=options.state,
            now=now,
            extra_roots=options.extra_roots,
        )
    except (ValueError, OSError, UnicodeError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return PlaybookAdoptResult(
        playbook_id=adopted.playbook_id,
        routine_id=saved.id,
        name=saved.name,
        schedule=cron,
        enabled=saved.enabled,
        version=live_version,
        preferences=cast(dict[str, JsonValue], adopted.preferences),
        state=cast(dict[str, JsonValue], adopted.state),
        getting_started=spec.getting_started,
    )


PLAYBOOK_ANSWERS = (
    rpc(
        "playbook.list",
        _listing,
        "List available adoptable Playbooks and whether each is adopted.",
    ),
    rpc(
        "playbook.inspect",
        _inspect_playbook,
        "Inspect one adoptable Playbook's metadata, guardrails, and live instructions.",
    ),
    rpc(
        "playbook.adopt",
        _adopt_playbook,
        "Adopt a Playbook by creating a linked routine (paused by default) and saving preferences.",
    ),
    rpc(
        "playbook.configure",
        _configure_playbook,
        "Update personal preferences or working state for an adopted Playbook.",
    ),
    rpc(
        "playbook.status",
        _status,
        (
            "Show adopted Playbooks, their live versions, routine state, and hourly routine rate "
            "usage."
        ),
    ),
)
