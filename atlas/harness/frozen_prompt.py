"""A session's frozen prompt and pinned tools: made on its first run, built again when the main
instructions' version or the configured model changes, and narrowed once for a run that may use
only some of its tools."""

import sqlite3
from collections.abc import Callable, Collection
from dataclasses import replace
from datetime import UTC, datetime
from typing import TypedDict, cast
from zoneinfo import ZoneInfo

from atlas.config import has_cloud_computer, rep_timezone
from atlas.harness.chat_instructions import chat_facts
from atlas.harness.prompt import (
    Surface,
    Trigger,
    build_system_prompt,
    prompt_version,
    size_built,
)
from atlas.model_providers import PromptSize
from atlas.store import model_keys, task_folders, tasks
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
from atlas.store.sessions import JsonObject, create_session, find_session
from atlas.tool_names import OLD_TOOL_NAMES, current_names
from atlas.tools.registry import (
    CALL_DYNAMIC_TOOL,
    GET_DYNAMIC_TOOLS,
    RETIRED,
    ToolContext,
    capability_names,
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


def _working(
    database: sqlite3.Connection, kind: RunKind, devices: object | None
) -> frozenset[str] | None:
    """A sealed run's tools that work now (`registry.tools_connected`: a connection or a Mac with
    the app on serves each), less the Mac tools no Mac on the device line serves now
    (`registry.off_the_line`, as work the user didn't ask for), as it is pinned: it finds no other
    tool and has nobody to ask to connect one, so a tool for a source that isn't there could only
    fail, and its prompt names only the sources it can read. None for every other kind, whose run
    reaches the rest through discovery."""
    if not kind.sealed:
        return None
    names = tools_connected(database, tools_in(kind.toolset)) - RETIRED
    return names - off_the_line(names, devices, asked=False)


def prompt_size(database: sqlite3.Connection, kind: RunKind) -> PromptSize:
    """The prompt a session of `kind` is built with: the user's chat's follows the model its calls
    go out on (`model_keys.prompt_size`); every other kind's is the full one."""
    return model_keys.prompt_size(database) if kind.users_chat else "full"


def frozen_size(database: sqlite3.Connection, session_id: str) -> PromptSize:
    """The prompt the session's frozen prompt was built with, as its stored prompt version says
    (`prompt.size_built`): a provider saved or removed since doesn't change it until the session
    is built again at its next run."""
    session = find_session(database, session_id)
    return size_built(session.prompt_version if session else None)


def _sent(
    pinned: tuple[list[JsonObject], list[JsonObject]], kind: RunKind, size: PromptSize
) -> list[JsonObject]:
    """The tools a session of `kind` sends on the prompt of `size`, of its `pinned` tools and
    catalog: on the slim prompt, the catalog's core tools (`defined_tools`, the user's files
    among them while Files serves them) and the two dynamic tools; every other tool stays in
    the catalog, found with GetDynamicTools."""
    tools, catalog = pinned
    if size == "full":
        return tools
    core = defined_tools(kind.toolset, size)
    bridges = [tool for tool in tools if tool["name"] in (GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL)]
    return [tool for tool in catalog if tool["name"] in core] + bridges


def on_the_line(
    tools: list[JsonObject], catalog: list[JsonObject], run: ToolContext
) -> tuple[list[JsonObject], ToolContext]:
    """A session's pinned tools as the run starting now offers them, and its tool context with the
    catalog it offers and the definitions it leaves out (`ToolContext.left_out`): each Mac tool no
    Mac on the device line serves now (`registry.off_the_line`), so a sleeping Mac is never
    called, and, in work the user didn't ask for (`ToolContext.asked_by_the_user`), the tools that
    read the Mac's documents while none of its folders is open to Atlas; the same lists while every
    one is served, so the prompt cache holds. Never stored: a later run offers them again once the
    Mac is back or a folder opens, and this run runs a call to one once that is so. A run that
    isn't Atlas's own work (`Run.atlas_own`) is offered no card's `quiet`, which only that work
    may use (`registry.without_quiet`): tools are pinned before the work's origin is stored, and
    a session's origin stays its own, so its every run is offered the same."""
    if not run.run.atlas_own:
        tools, catalog = without_quiet(tools), without_quiet(catalog)
    names = capability_names(tools, catalog)
    away = off_the_line(names, run.devices, asked=run.asked_by_the_user)
    if not away:
        return tools, replace(run, tool_catalog=catalog)
    left_out = tuple(tool for tool in [*tools, *catalog] if tool["name"] in away)
    offered = [tool for tool in catalog if tool["name"] not in away]
    return [tool for tool in tools if tool["name"] not in away], replace(
        run, tool_catalog=offered, left_out=left_out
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
) -> tuple[str, list[JsonObject]]:
    """The session's frozen prompt and pinned tools, made on its first run (a session stored
    before any ran, such as a chat Atlas started to say something in, is made so too). The prompt
    is built again, for the session's own start date, when the version of the main instructions
    stored with the session isn't `prompt_version(size)` (the instructions' fingerprint, the token
    trials switched on and `+slim` for the slim prompt) or `model` isn't the one it was frozen
    for: its skill list is held to a share of that model's context window. A rebuilt session
    takes the run's own `instructions` when the run gives them (a page's question always does),
    so it reads the current words, not those it was first made with. A session pinned with a
    tool's old name (`atlas.tool_names`) is pinned again with the tool as it is named now (a root
    task's with its whole toolset), and its prompt built again. A sealed run is pinned only the
    tools that work now, the Mac's only while a Mac in `devices` serves them (`_working`). The
    tools are the user's own work's (`pinned_for_the_user`, `from_atlas` saying Atlas's words
    begin the run) or other work's.
    The user's chat on the user's own model server is built slim (`prompt_size`), and built
    again at its next run when the user moves to or from one; until then it is what its stored
    version says (`frozen_size`)."""
    session = find_session(database, session_id)
    users_own = pinned_for_the_user(
        database,
        session_id,
        trigger=trigger,
        toolset=toolset,
        parent_id=parent_id,
        from_atlas=from_atlas,
    )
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
            )
        kind = kind_of(toolset, subagent[0], subagent=parent_id is not None)
        size = prompt_size(database, kind)
        tools, catalog = kind_tools(
            kind,
            working=_working(database, kind, devices),
            users_own=users_own,
            unserved=unserved_sent(database, toolset),
        )
        tools = _sent((tools, catalog), kind, size)
        freeze_tools(database, session_id, tools)
        freeze_tool_catalog(database, session_id, catalog)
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
            chat_facts=chat_facts(database),
            size=size,
            **_home(database, session_id, now),
        )
        freeze_system_prompt(database, session_id, prompt)
        set_prompt_version(database, session_id, prompt_version(size))
        return prompt, tools
    size = prompt_size(database, kind_of(toolset, subagent[0], subagent=parent_id is not None))
    _refreshed(
        database,
        session_id,
        session.model != model or session.prompt_version != prompt_version(size),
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
    """Pin a stored session's tools and build its prompt again when it is `stale` (frozen for
    another model or prompt version) or pins a tool by an old name, for its kind
    (`kind_tools`); else leave it be."""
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
    size = prompt_size(database, kind)
    tools, catalog = kind_tools(
        kind,
        pinned=pinned,
        renamed=renamed,
        users_own=users_own,
        unserved=unserved_sent(database, toolset),
    )
    tools = _sent((tools, catalog), kind, size)
    freeze_tools(database, session_id, tools)
    freeze_tool_catalog(database, session_id, catalog)
    set_session_model(database, session_id, model)
    if instructions is not None:
        set_session_instructions(database, session_id, instructions)
    prompt = rebuilt(database, session_id, model=model, toolset=toolset)
    freeze_system_prompt(database, session_id, prompt)
    set_prompt_version(database, session_id, prompt_version(size))


def rebuilt(
    database: sqlite3.Connection,
    session_id: str,
    *,
    model: str,
    parent_id: str | None = None,
    toolset: str | None = None,
    subagent: tuple[str | None, bool] = (None, False),
) -> str:
    """The stored session's system prompt built afresh for `model`: memory and SOUL.md as they
    are now, the session's own start date and trigger instructions, its pinned tools' sections,
    and the connector guides of what the user has connected now. `toolset` is the run's, else its
    current task's; a Subagent's type and readonly are `subagent`'s, else its current task's. The
    user's chat is built slim on the user's own model server (`prompt_size`)."""
    session = find_session(database, session_id)
    assert session is not None, "only a stored session is rebuilt"
    tools = frozen_tools(database, session_id)
    task = tasks.current(database, session_id)
    kind = kind_of(
        toolset or (task.toolset if task else ""),
        subagent[0] or (task.subagent_type if task else None),
        subagent=parent_id is not None,
    )
    return build_system_prompt(
        kind=kind,
        trigger=session.source,
        model=model,
        started_at=datetime.fromtimestamp(session.started_at, UTC),
        zone=rep_timezone(),
        tool_names=capability_names(tools, frozen_tool_catalog(database, session_id)),
        instructions=session.instructions,
        surface=cast(Surface | None, session.surface),
        readonly=subagent[1] or bool(task and task.readonly),
        connected=connected_connectors(database),
        chat_facts=chat_facts(database),
        size=prompt_size(database, kind),
        **_home(database, session_id, datetime.fromtimestamp(session.started_at, UTC)),
    )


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
    """Whether the profile has a cloud computer, and the session's task folder there: a
    routine's is named when the routine is, a chat's only once the chat first uses the cloud
    computer (`task_folders`)."""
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
