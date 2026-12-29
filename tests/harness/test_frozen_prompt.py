"""A session's rebuilt prompt reads as its frozen one did, for the same task family."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from atlas.harness import frozen_prompt
from atlas.harness.prompt import Trigger
from atlas.store import sessions
from atlas.store.db import connect

STARTED = datetime(2026, 10, 23, 9, 0, tzinfo=UTC)
STANDARD_WORK = "Produce what was asked for"


def _frozen_chat(
    database: sqlite3.Connection,
    session_id: str,
    *,
    trigger: Trigger = "chat",
    toolset: str = "chat",
) -> str:
    return frozen_prompt.frozen(
        database,
        session_id,
        trigger=trigger,
        toolset=toolset,
        instructions=None,
        now=STARTED,
        zone=None,
        surface=None,
        model="gpt-6-luna",
    )[0]


def _pin_by_old_names(database: sqlite3.Connection, session_id: str) -> None:
    from atlas.store.frozen_prompts import (
        freeze_tool_catalog,
        freeze_tools,
        frozen_tool_catalog,
        frozen_tools,
    )

    old = {
        "Task": "subagent_start",
        "CheckSubagent": "subagent_status",
        "MessageSubagent": "subagent_message",
        "StopSubagent": "subagent_stop",
        "ReadFeed": "feed_read",
    }
    for read, freeze in (
        (frozen_tools, freeze_tools),
        (frozen_tool_catalog, freeze_tool_catalog),
    ):
        pinned = read(database, session_id)
        freeze(database, session_id, [{**t, "name": old.get(t["name"], t["name"])} for t in pinned])


def _pinned_after_next_run(database: sqlite3.Connection, session_id: str) -> frozenset[str]:
    from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
    from atlas.tools.registry import capability_names

    _frozen_chat(database, session_id)
    return capability_names(
        frozen_tools(database, session_id), frozen_tool_catalog(database, session_id)
    )


def test_a_session_pinned_by_old_tool_names_is_offered_the_tools_as_named_now() -> None:
    with closing(connect()) as database:
        sessions.create_session(
            database, "old-chat", source="chat", model="gpt-6-luna", now=STARTED.timestamp()
        )
        _frozen_chat(database, "old-chat")
        _pin_by_old_names(database, "old-chat")

        names = _pinned_after_next_run(database, "old-chat")

    assert {"Task", "CheckSubagent", "MessageSubagent", "StopSubagent", "ReadFeed"} <= names
    assert not {"subagent_start", "subagent_status", "subagent_stop", "feed_read"} & names


def test_an_older_prompt_pinned_by_old_tool_names_is_offered_the_tools_as_named_now() -> None:
    from atlas.store.frozen_prompts import set_prompt_version

    with closing(connect()) as database:
        sessions.create_session(
            database, "older", source="chat", model="gpt-6-luna", now=STARTED.timestamp()
        )
        _frozen_chat(database, "older")
        _pin_by_old_names(database, "older")
        set_prompt_version(database, "older", "2026-10-29-reviewed-routine-sends")

        names = _pinned_after_next_run(database, "older")

    assert {"Task", "CheckSubagent", "MessageSubagent", "StopSubagent", "ReadFeed"} <= names
    assert not {"subagent_start", "subagent_status", "subagent_stop", "feed_read"} & names
