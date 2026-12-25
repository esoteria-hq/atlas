"""A session's frozen prompt and pinned tools: made on its first run, built again when the main
instructions' version or the configured model changes, and narrowed once for a run that may use
only some of its tools."""

import sqlite3
from collections.abc import Callable, Collection
from dataclasses import replace
from datetime import UTC, datetime
from typing import TypedDict, cast
from zoneinfo import ZoneInfo

from atlas.config import has_cloud_computer, language_model, rep_timezone
from atlas.harness import teammate_prompt
from atlas.harness.chat_instructions import chat_facts
from atlas.harness.prompt import (
    Surface,
    Trigger,
    build_system_prompt,
    prompt_version,
    size_built,
)
from atlas.model_providers import PromptSize
from atlas.store import code_sessions, model_keys, task_folders, tasks
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tool_catalog,
    freeze_tools,
    frozen_system_prompt,
    frozen_tool_catalog,
    frozen_tools,
    set_prompt_version,
    set_session_instructions,
    set_session_model,
)
from atlas.store.run_kind import RunKind, kind_of, pinned_for_the_user
from atlas.store.sessions import ChatOptions, JsonObject, create_session, find_session
from atlas.tool_names import OLD_TOOL_NAMES, current_names
from atlas.tools.registry import (
    CALL_DYNAMIC_TOOL,
    GET_DYNAMIC_TOOLS,
    RETIRED,
    ToolContext,
    capability_names,
    compose_control,
    connected_connectors,
    defined_tools,
    kind_tools,
    narrow_tools,
    off_the_line,
    one_look,
    tools_connected,
    tools_in,
    unserved_sent,
    without_quiet,
)

IDLE_PREFIX_REFRESH_SECONDS = 3600
PREFIX_REFRESHED_NOTE = (
    "[Instructions refreshed: your tool definitions and the sections of your instructions above "
    "were rendered again for this turn after the session sat idle, so they already include every "
    "change that an earlier mid-session task note announced. Treat those earlier updates as "
    "superseded by your current instructions.]"
)


def idle_stale(database: sqlite3.Connection, session_id: str, now: datetime) -> bool:
    """Whether a stored user-chat session has been idle long enough for its prompt prefix to be
    re-rendered (once provider prompt caches have expired)."""
    session = find_session(database, session_id)
    if (
        session is None
        or session.source != "chat"
        or frozen_system_prompt(database, session_id) is None
    ):
        return False
    current = tasks.current(database, session_id)
    if current is not None and current.subagent_type == "clone":
        return False
    return now.timestamp() - session.last_activity_at >= IDLE_PREFIX_REFRESH_SECONDS


def _working(
    database: sqlite3.Connection, kind: RunKind, devices: object | None
) -> frozenset[str] | None:
    if not kind.sealed:
        return None
    names = tools_connected(database, tools_in(kind.toolset)) - RETIRED
    return names - off_the_line(names, devices, asked=False)


def _uses_subagent_provider(
    database: sqlite3.Connection,
    kind: RunKind,
    *,
    model: str | None = None,
) -> bool:
    if not kind.subagent or kind.subagent_type == "clone":
        return False
    if model is not None and model != language_model().model:
        return False
    sub = model_keys.saved_subagent(database)
    if sub is None or sub.mode != "provider" or sub.refused_at is not None:
        return False
    return not (
        kind.subagent_type == "computerUse" and sub.server is not None and not sub.server.sees
    )


def prompt_size(
    database: sqlite3.Connection,
    kind: RunKind,
    *,
    users_own: bool | None = None,
    model: str | None = None,
) -> PromptSize:
    """The prompt a session of `kind` is built with: follows the model its calls go out on
    (`model_keys.prompt_size`): full on every API provider and subscription, slim on the user's
    own local model server so background runs and local subagents stay inside local context
    windows."""
    if kind.subagent and kind.subagent_type != "clone":
        if _uses_subagent_provider(database, kind, model=model):
            return model_keys.prompt_size(database, subagent=True)
        sub = model_keys.saved_subagent(database)
        if sub is not None and sub.mode == "subscription":
            return "full"
    background = (not users_own) if users_own is not None else (not kind.users_chat)
    return model_keys.prompt_size(database, background=background)


def frozen_size(database: sqlite3.Connection, session_id: str) -> PromptSize:
    """The prompt the session's frozen prompt was built with, as its stored prompt version says
    (`prompt.size_built`): a provider saved or removed since doesn't change it until the session
    is built again at its next run."""
    session = find_session(database, session_id)
    return size_built(session.prompt_version if session else None)


def _sent(
    pinned: tuple[list[JsonObject], list[JsonObject]],
    kind: RunKind,
    size: PromptSize,
    unserved: frozenset[str] = frozenset(),
) -> list[JsonObject]:
    tools, catalog = pinned
    if size == "full":
        return tools
    core = defined_tools(kind.toolset, size) - unserved
    bridges = [tool for tool in tools if tool["name"] in (GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL)]
    return [tool for tool in catalog if tool["name"] in core] + bridges


def on_the_line(
    tools: list[JsonObject], catalog: list[JsonObject], run: ToolContext
) -> tuple[list[JsonObject], ToolContext]:
    """A session's pinned tools as the run starting now offers them, and its tool context with the
    catalog it offers and the definitions it leaves out (`ToolContext.left_out`): each Mac tool no
    Mac on the device line serves now (`registry.off_the_line`), so a sleeping Mac is never called,
    and, in work the user didn't ask for (`ToolContext.asked_by_the_user`), the tools that read the
    Mac's documents while none of its folders is open to Atlas; the same lists while every one is
    served, so the prompt cache holds. Never stored: a later run offers them again once the Mac is
    back or a folder opens, and this run runs a call to one once that is so."""
    if not run.run.atlas_own:
        tools, catalog = without_quiet(tools), without_quiet(catalog)
    if hidden := compose_control.withheld(run):
        tools = [tool for tool in tools if tool["name"] not in hidden]
        catalog = [tool for tool in catalog if tool["name"] not in hidden]
    names = capability_names(tools, catalog)
    away = off_the_line(names, run.services.devices, asked=run.asked_by_the_user)
    if run.run.kind.name == "code" and "CodeAdvisor" in names:
        session = code_sessions.get(run.database, run.session_id)
        if session is None or not (session.advisor_model or "").strip():
            away = away | frozenset({"CodeAdvisor"})
    if not away:
        return tools, replace(run, catalog=replace(run.catalog, tool_catalog=catalog))
    left_out = tuple(tool for tool in [*tools, *catalog] if tool["name"] in away)
    offered = [tool for tool in catalog if tool["name"] not in away]
    return [tool for tool in tools if tool["name"] not in away], replace(
        run, catalog=replace(run.catalog, tool_catalog=offered, left_out=left_out)
    )


def frozen(
    database: sqlite3.Connection,
    session_id: str,
    *,
    trigger: Trigger,
    toolset: str,
    instructions: str | None,
    now: datetime,
    zone: ZoneInfo | None,
    surface: Surface | None,
    model: str,
    parent_id: str | None = None,
    subagent: tuple[str | None, bool] = (None, False),
    from_atlas: bool = False,
    devices: object | None = None,
    chat_options: ChatOptions | None = None,
) -> tuple[str, list[JsonObject]]:
    """The session's frozen prompt and pinned tools, made on its first run (a session stored before
    any ran, such as a chat Atlas started to say something in, is made so too)."""
    session = find_session(database, session_id)
    users_own = pinned_for_the_user(
        database,
        session_id,
        trigger=trigger,
        toolset=toolset,
        parent_id=parent_id,
        from_atlas=from_atlas,
    )
    kind = kind_of(toolset, subagent[0], subagent=parent_id is not None)
    size = prompt_size(database, kind, users_own=users_own, model=model)
    if session is None or frozen_system_prompt(database, session_id) is None:
        if session is None:
            create_session(
                database,
                session_id,
                source=trigger,
                model=model,
                now=now.timestamp(),
                instructions=instructions,
                surface=surface,
                chat_options=chat_options,
            )
        unserved = unserved_sent(database, toolset)
        tools, catalog = kind_tools(
            kind,
            working=_working(database, kind, devices),
            users_own=users_own,
            unserved=unserved,
            size=size,
        )
        tools = _sent((tools, catalog), kind, size, unserved)
        freeze_tools(database, session_id, tools)
        freeze_tool_catalog(database, session_id, catalog)
        bound_code = code_sessions.get(database, session_id)
        prompt = build_system_prompt(
            kind=kind,
            trigger=trigger,
            model=model,
            started_at=now,
            zone=zone,
            tool_names=capability_names(tools, catalog),
            instructions=instructions,
            surface=surface or cast(Surface | None, session and session.surface),
            readonly=subagent[1],
            connected=connected_connectors(database),
            chat_facts=chat_facts(
                database, session_id=None if kind.name == "direct_chat" else session_id
            ),
            size=size,
            code_session=bound_code,
            delegating_teammate=teammate_prompt.delegated_code_context(
                database, bound_code.teammate_id if bound_code else None
            ),
            **_home(database, session_id, now),
        )
        freeze_system_prompt(database, session_id, prompt)
        set_prompt_version(database, session_id, prompt_version(size))
        return prompt, tools
    if _is_clone(database, session_id, subagent[0]):
        prompt = frozen_system_prompt(database, session_id)
        assert prompt is not None, "a forked clone session holds its parent's frozen prompt"
        return prompt, frozen_tools(database, session_id)
    idle = (
        session.source == "chat"
        and now.timestamp() - session.last_activity_at >= IDLE_PREFIX_REFRESH_SECONDS
    )
    _refreshed(
        database,
        session_id,
        session.model != model or session.prompt_version != prompt_version(size) or idle,
        toolset=toolset,
        model=model,
        instructions=instructions,
        parent_id=parent_id,
        subagent_type=subagent[0],
        users_own=users_own,
    )
    prompt = frozen_system_prompt(database, session_id)
    assert prompt is not None, "a stored session's prompt is frozen with it"
    return prompt, frozen_tools(database, session_id)


def _is_clone(database: sqlite3.Connection, session_id: str, subagent_type: str | None) -> bool:
    if subagent_type == "clone":
        return True
    current = tasks.current(database, session_id)
    return current is not None and current.subagent_type == "clone"


def _refreshed(
    database: sqlite3.Connection,
    session_id: str,
    stale: bool,
    *,
    toolset: str,
    model: str,
    instructions: str | None,
    parent_id: str | None,
    subagent_type: str | None,
    users_own: bool,
) -> None:
    pinned = capability_names(
        frozen_tools(database, session_id), frozen_tool_catalog(database, session_id)
    )
    renamed = not pinned.isdisjoint(OLD_TOOL_NAMES)
    if not stale and not renamed:
        return
    pinned = current_names(pinned)
    task = tasks.current(database, session_id)
    kind = kind_of(
        toolset,
        subagent_type or (task.subagent_type if task else None),
        subagent=bool(parent_id or (task and task.parent_id)),
    )
    size = prompt_size(database, kind, users_own=users_own, model=model)
    unserved = unserved_sent(database, toolset)
    tools, catalog = kind_tools(
        kind,
        pinned=pinned,
        renamed=renamed,
        users_own=users_own,
        unserved=unserved,
        size=size,
    )
    tools = _sent((tools, catalog), kind, size, unserved)
    freeze_tools(database, session_id, tools)
    freeze_tool_catalog(database, session_id, catalog)
    set_session_model(database, session_id, model)
    if instructions is not None:
        set_session_instructions(database, session_id, instructions)
    prompt = rebuilt(database, session_id, model=model, toolset=toolset)
    freeze_system_prompt(database, session_id, prompt)
    set_prompt_version(database, session_id, prompt_version(size))


def session_model(
    database: sqlite3.Connection, session_id: str, model: str | None = None
) -> str | None:
    """Explicit `model`, else the session's `model_override`, else its stored `model`."""
    if model:
        return model
    session = find_session(database, session_id)
    if session is None:
        return None
    return session.model_override or session.model or None


def rebuilt(
    database: sqlite3.Connection,
    session_id: str,
    *,
    model: str | None = None,
    parent_id: str | None = None,
    toolset: str | None = None,
    subagent: tuple[str | None, bool] = (None, False),
) -> str:
    """The stored session's system prompt built afresh for `model`: memory and SOUL.md as they are
    now, the session's own start date and trigger instructions, its pinned tools' sections, and the
    connector guides of what the user has connected now."""
    session = find_session(database, session_id)
    assert session is not None, "only a stored session is rebuilt"
    resolved_model = model or session.model_override or session.model or ""
    tools = frozen_tools(database, session_id)
    task = tasks.current(database, session_id)
    if task is not None and task.subagent_type == "clone" and task.parent_id is not None:
        root = tasks.root(database, task)
        kind = kind_of(root.toolset, root.subagent_type, subagent=root.parent_id is not None)
    else:
        default_toolset = (
            "direct_chat"
            if session.chat_mode == "direct"
            else ("chat" if session.source == "chat" else "")
        )
        kind = kind_of(
            toolset or (task.toolset if task else default_toolset),
            subagent[0] or (task.subagent_type if task else None),
            subagent=bool(parent_id or (task and task.parent_id)),
        )
    users_own = pinned_for_the_user(
        database,
        session_id,
        trigger=session.source,
        toolset=kind.toolset,
        parent_id=parent_id or (task.parent_id if task else None),
        from_atlas=False,
    )
    moment = datetime.fromtimestamp(session.started_at, UTC)
    bound_code = code_sessions.get(database, session_id)
    return build_system_prompt(
        kind=kind,
        trigger=session.source,
        model=resolved_model,
        started_at=moment,
        zone=rep_timezone(),
        tool_names=capability_names(tools, frozen_tool_catalog(database, session_id)),
        instructions=session.instructions,
        surface=cast(Surface | None, session.surface),
        readonly=subagent[1] or bool(task and task.readonly),
        connected=connected_connectors(database),
        chat_facts=chat_facts(
            database, session_id=None if kind.name == "direct_chat" else session_id
        ),
        size=prompt_size(database, kind, users_own=users_own, model=model),
        code_session=bound_code,
        delegating_teammate=teammate_prompt.delegated_code_context(
            database, bound_code.teammate_id if bound_code else None
        ),
        **_home(database, session_id, moment),
    )


def refresh_if_frozen(database: sqlite3.Connection, session_id: str) -> None:
    """Rebuild and re-freeze `session_id`'s prompt when it already has one (for example after a
    Teammate's description, name, or primary status is updated)."""
    session = find_session(database, session_id)
    if session is None or frozen_system_prompt(database, session_id) is None:
        return
    prompt = rebuilt(database, session_id, model=session.model)
    freeze_system_prompt(database, session_id, prompt)


def rebuild_every(database: sqlite3.Connection) -> None:
    """Every stored session's frozen prompt built again (`rebuilt`) for the model it was frozen
    for, from the memory and the Rolodex as they are now: after Forget everything no session
    left, a brief's or a routine run's, keeps a copy of what was forgotten."""
    frozen_for = database.execute(
        "SELECT id, model FROM sessions WHERE system_prompt_hash IS NOT NULL"
    ).fetchall()
    with one_look():
        for session_id, model in frozen_for:
            prompt = rebuilt(database, session_id, model=model)
            freeze_system_prompt(database, session_id, prompt)


class _Home(TypedDict):
    cloud_computer: bool
    task_folder: str | None


def _home(database: sqlite3.Connection, session_id: str, now: datetime) -> _Home:
    if not has_cloud_computer():
        return {"cloud_computer": False, "task_folder": None}
    return {
        "cloud_computer": True,
        "task_folder": task_folders.folder_if_named(database, session_id, now=now),
    }


def narrowed(
    database: sqlite3.Connection,
    session_id: str,
    pinned: tuple[str, list[JsonObject], list[JsonObject]],
    allowed: Collection[str],
    rebuild: Callable[[str], str],
) -> tuple[str, list[JsonObject], list[JsonObject]]:
    """The session's prompt, tools and catalog (`pinned`) narrowed to `allowed`, frozen so: the
    prompt is built once per session (`rebuild`), so a later run narrowed alike keeps it."""
    prompt, tools, catalog = pinned
    narrow, narrow_catalog = narrow_tools(tools, catalog, allowed)
    if (narrow, narrow_catalog) == (tools, catalog):
        return pinned
    freeze_tools(database, session_id, narrow)
    freeze_tool_catalog(database, session_id, narrow_catalog)
    prompt = rebuild(session_id)
    freeze_system_prompt(database, session_id, prompt)
    return prompt, narrow, narrow_catalog
