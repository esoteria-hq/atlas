"""`ManagePlaybook`: discover, inspect, adopt, configure, and check status of live Playbooks."""

from __future__ import annotations

import json
from typing import cast

from atlas.skills import catalog
from atlas.store import playbooks as playbook_store
from atlas.store import routine_rate_limit, routines
from atlas.tool_names import MANAGE_PLAYBOOK
from atlas.tools import step_words
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    Step,
    ToolContext,
    register,
    tool_error,
)

_READ_ACTIONS = frozenset({"list", "inspect", "status"})


def _only_reads(arguments: JsonObject) -> bool:
    return arguments.get("action") in _READ_ACTIONS


async def manage_playbook(args: JsonObject, context: ToolContext) -> str:
    """Handle `ManagePlaybook` actions: list, inspect, adopt, configure, and status."""
    action = args.get("action")
    if action == "list":
        return _list(context)
    if action == "inspect":
        return _inspect(args, context)
    if action == "status":
        return _status(context)
    if action == "configure":
        return _configure(args, context)
    if action == "adopt":
        if context.decision.routine_control is None:
            return tool_error("Playbook adoption is unavailable on this surface.")
        return await context.decision.routine_control(MANAGE_PLAYBOOK, args, context)
    return tool_error("Choose list, inspect, adopt, configure, or status.")


def _list(context: ToolContext) -> str:
    entries = playbook_store.list_playbooks(
        context.database, extra_roots=context.catalog.skill_roots
    )
    return json.dumps(
        {
            "playbooks": [
                {
                    "id": entry.id,
                    "name": entry.name,
                    "description": entry.description,
                    "origin": entry.origin,
                    "version": entry.version,
                    "default_schedule": entry.spec.default_schedule,
                    "needs": list(entry.spec.needs),
                    "preferences": list(entry.spec.preferences),
                    "never": list(entry.spec.never),
                    "getting_started": entry.spec.getting_started,
                    "starts_enabled": entry.spec.starts_enabled,
                    "include_tools": list(entry.include_tools),
                    "adopted": entry.adopted,
                    "routine_id": entry.routine_id,
                    "enabled": entry.enabled,
                }
                for entry in entries
            ]
        },
        ensure_ascii=False,
    )


def _inspect(args: JsonObject, context: ToolContext) -> str:
    playbook_id = str(args.get("playbook_id") or "").strip()
    if not playbook_id:
        return tool_error("Give playbook_id to inspect a Playbook.")
    try:
        skill = playbook_store.find_playbook(playbook_id, extra_roots=context.catalog.skill_roots)
        raw = catalog.read_member(skill.directory, "SKILL.md").decode("utf-8")
        spec = catalog.playbook_spec(catalog.parse(raw).get("playbook"))
        if spec is None:
            raise ValueError(f"Skill {skill.id!r} is not an adoptable Playbook.")
        live_version = catalog.package_version(skill.directory)
    except (ValueError, OSError, UnicodeError) as error:
        return tool_error(str(error))
    return json.dumps(
        {
            "id": skill.id,
            "name": skill.name,
            "description": skill.description,
            "origin": skill.origin,
            "version": live_version,
            "default_schedule": spec.default_schedule,
            "needs": list(spec.needs),
            "preferences": list(spec.preferences),
            "never": list(spec.never),
            "getting_started": spec.getting_started,
            "starts_enabled": spec.starts_enabled,
            "include_tools": list(skill.include_tools),
            "instructions": catalog.recipe(raw).strip(),
        },
        ensure_ascii=False,
    )


def _configure(args: JsonObject, context: ToolContext) -> str:
    routine_id = str(args.get("routine_id") or "").strip()
    if not routine_id:
        return tool_error("Give routine_id to configure an adopted Playbook.")
    prefs = args.get("preferences")
    state = args.get("state")
    if prefs is not None and not isinstance(prefs, dict):
        return tool_error("preferences must be a JSON object.")
    if state is not None and not isinstance(state, dict):
        return tool_error("state must be a JSON object.")
    if prefs is None and state is None:
        return tool_error("Provide preferences and/or state to update.")
    try:
        updated = playbook_store.configure(
            context.database,
            routine_id,
            preferences=cast(dict[str, object], prefs) if prefs is not None else None,
            state=cast(dict[str, object], state) if state is not None else None,
            now=context.clock().timestamp(),
            extra_roots=context.catalog.skill_roots,
        )
    except (ValueError, OSError, UnicodeError) as error:
        return tool_error(str(error))
    return json.dumps(
        {
            "routine_id": updated.routine_id,
            "playbook_id": updated.playbook_id,
            "preferences": updated.preferences,
            "state": updated.state,
            "updated_at": updated.updated_at,
        },
        ensure_ascii=False,
    )


def _status(context: ToolContext) -> str:
    now = context.clock().timestamp()
    rate = routine_rate_limit.check(context.database, now=now)
    adoptions: list[dict[str, object]] = []
    for item in playbook_store.list_adoptions(context.database):
        routine = routines.find(context.database, item.routine_id)
        if routine is None or routine.deleted:
            continue
        live_version = ""
        playbook_name = item.playbook_id.rpartition(":")[2] or item.playbook_id
        try:
            skill = playbook_store.find_playbook(
                item.playbook_id, extra_roots=context.catalog.skill_roots
            )
            live_version = catalog.package_version(skill.directory)
            playbook_name = skill.name
        except (ValueError, OSError):
            pass
        adoptions.append(
            {
                "routine_id": routine.id,
                "routine_name": routine.name,
                "playbook_id": item.playbook_id,
                "playbook_name": playbook_name,
                "live_version": live_version,
                "enabled": routine.enabled,
                "schedule": routine.schedule,
                "next_at": routine.next_at,
                "preferences": item.preferences,
                "state": item.state,
                "adopted_at": item.adopted_at,
                "updated_at": item.updated_at,
            }
        )
    return json.dumps(
        {
            "adoptions": adoptions,
            "runs_last_hour": rate.runs_last_hour,
            "max_runs_per_hour": rate.max_runs_per_hour,
        },
        ensure_ascii=False,
    )


register(
    MANAGE_PLAYBOOK,
    {
        "description": (
            "Discover, inspect, adopt, configure, or check the status of adoptable Playbooks: "
            "live recurring skill packages backed by routines that always read the latest "
            "SKILL.md on disk while preserving user preferences and working state under "
            "non-overridable Never guardrails.\n"
            "- list: list available Playbooks and whether each is adopted.\n"
            "- inspect: read one Playbook's getting_started guide, needs, default_schedule, "
            "preferences, Never guardrails, and live instructions.\n"
            "- adopt: create a linked routine (paused by default unless activate=true) and "
            "record personal preferences and initial working state.\n"
            "- configure: merge updated personal preferences or working state for an adopted "
            "Playbook without altering SKILL.md.\n"
            "- status: show adopted Playbooks, their live skill versions, routine state, and "
            "rolling hourly routine run rate usage.\n"
            "Not for one-off custom routines or editing personal skills directly; use "
            "UpdateRoutine or UpdateSkill instead.\n"
            "Returns JSON describing the Playbook catalog, inspected specification, created "
            "adoption, updated configuration, or adoption status."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["list", "inspect", "adopt", "configure", "status"],
                    "description": "Required. The Playbook operation to run.",
                },
                "playbook_id": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Required for inspect and adopt: the Playbook's id or name.",
                },
                "routine_id": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Required for configure: the adopted routine's id.",
                },
                "name": {
                    "type": "string",
                    "minLength": 1,
                    "description": (
                        "Optional for adopt: custom display name for the linked routine."
                    ),
                },
                "schedule": {
                    "type": "string",
                    "minLength": 1,
                    "description": (
                        "Optional for adopt: five-field cron or shorthand overriding the "
                        "Playbook's default_schedule (at least 5 minutes apart)."
                    ),
                },
                "timezone": {
                    "type": "string",
                    "minLength": 1,
                    "description": (
                        "Optional for adopt: IANA time zone name; defaults to the user's clock."
                    ),
                },
                "preferences": {
                    "type": "object",
                    "description": (
                        "For adopt or configure: personal preference key-value pairs. Cannot "
                        "override or disable the Playbook's Never guardrails."
                    ),
                },
                "state": {
                    "type": "object",
                    "description": (
                        "For adopt or configure: working cursor state persisted across runs."
                    ),
                },
                "activate": {
                    "type": "boolean",
                    "description": (
                        "Optional for adopt: set true to enable the linked routine immediately; "
                        "defaults to false (paused) so the user can preview first."
                    ),
                },
            },
            "required": ["action"],
        },
    },
    manage_playbook,
    namespace="atlas",
    step=Step(("check", "playbooks"), about=step_words.playbook),
    effects=Effects(
        only_reads=_only_reads,
        auto_review=AsItRuns("adopts or configures a playbook", only_looks=_only_reads),
        acts=lambda args: not _only_reads(args),
    ),
    in_a_run=InARun(keeps_records=lambda args: not _only_reads(args)),
)
