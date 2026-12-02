"""Run kinds as the prompt tests build them: a kind as the API resolves it (`kind`), a kind's
system prompt with the tools a session of it pins (`built`), and a kind's frozen prompt and tools
built as the API builds them (`prompt_of`)."""

import sqlite3
import uuid
from collections.abc import Collection
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from atlas.harness import frozen_prompt
from atlas.harness.prompt import Surface, Trigger, build_system_prompt
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from atlas.store.run_kind import KINDS, RunKind, kind_of
from atlas.tools.registry import capability_names, kind_tools, narrow_tools
from atlas.tools.subagent_types import SubagentType, manifests

STARTED = datetime(2026, 11, 6, 9, 0, tzinfo=UTC)


def kind(toolset: str, subagent_type: str | None = None, *, subagent: bool = False) -> RunKind:
    """The kind of a run of `toolset` (and type), as the API's runs resolve it."""
    return kind_of(toolset, subagent_type, subagent=subagent)


def own_tools(
    found: RunKind,
    pinned: Collection[str] | None = None,
    *,
    narrowed_to: Collection[str] | None = None,
) -> frozenset[str]:
    """Every tool a new session of `found` pins (`registry.kind_tools`), or, with `pinned`, a
    stored session that pinned those is rebuilt with: a root keeps its to-do list, Notepad tools
    and the user's voice whatever it pinned. `narrowed_to`: then narrowed as a Subagent's run is
    to the tools its delegation permits (`registry.narrow_tools`, as `frozen_prompt.narrowed`)."""
    tools, catalog = kind_tools(found, pinned=None if pinned is None else frozenset(pinned))
    if narrowed_to is not None:
        tools, catalog = narrow_tools(tools, catalog, narrowed_to)
    return capability_names(tools, catalog)


def manifest_of(subagent_type: SubagentType) -> frozenset[str]:
    """What a Subagent of `subagent_type` is given of every tool a run may have
    (`subagent_types.manifests`), which its delegation narrows it to."""
    every = frozenset[str]().union(*(own_tools(each) for each in KINDS))
    return manifests(every)[subagent_type].gives


def built(
    toolset: str,
    subagent_type: str | None = None,
    *,
    trigger: Trigger,
    surface: Surface | None = None,
    subagent: bool = False,
    pinned: Collection[str] | None = None,
    narrowed_to: Collection[str] | None = None,
    **options: Any,
) -> str:
    """The system prompt of a run the API starts this way, with its own tools (`own_tools`):
    `build_system_prompt` with no database. `options` are its other inputs (`instructions`,
    `cloud_computer`, `zone`, ...), the model, start and zone defaulting to the tests' own."""
    found = kind_of(toolset, subagent_type, subagent=subagent)
    inputs: dict[str, Any] = {"model": "gpt-6-luna", "started_at": STARTED, "zone": None}
    return build_system_prompt(
        **{**inputs, **options},
        kind=found,
        trigger=trigger,
        surface=surface,
        tool_names=own_tools(found, pinned, narrowed_to=narrowed_to),
    )


def prompt_of(
    database: sqlite3.Connection | None,
    session_id: str,
    *,
    trigger: Trigger,
    toolset: str,
    surface: Surface | None = None,
    subagent_type: str | None = None,
    instructions: str | None = None,
) -> tuple[str, frozenset[str]]:
    """The frozen prompt of a new session of a run the API starts this way, and every tool it
    may use, built as `Agent.run` builds them (`frozen_prompt.frozen`); in a database of its own
    when `database` is None."""
    if database is None:
        with closing(connect()) as own:
            return prompt_of(
                own,
                # A session of its own, never one an earlier call froze.
                f"{session_id}-{uuid.uuid4().hex}",
                trigger=trigger,
                toolset=toolset,
                surface=surface,
                subagent_type=subagent_type,
                instructions=instructions,
            )
    prompt, tools = frozen_prompt.frozen(
        database,
        session_id,
        trigger=trigger,
        toolset=toolset,
        instructions=instructions,
        now=STARTED,
        zone=None,
        surface=surface,
        model="gpt-6-luna",
        subagent=(subagent_type, False),
    )
    return prompt, capability_names(tools, frozen_tool_catalog(database, session_id))
