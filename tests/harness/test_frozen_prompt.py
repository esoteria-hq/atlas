"""A session's rebuilt prompt reads as its frozen one did, for the same task family."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

from atlas.harness import frozen_prompt
from atlas.harness.prompt import Trigger
from atlas.store import sessions, task_folders, tasks
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer

STARTED = datetime(2026, 10, 23, 9, 0, tzinfo=UTC)
# Said only by the standard Doing the work, never by the chat family's.
STANDARD_WORK = "Produce what was asked for"


def test_a_root_chat_off_the_chat_surface_keeps_its_sections_when_rebuilt() -> None:
    with closing(connect()) as database:
        sessions.create_session(
            database,
            "routine-chat",
            source="chat",
            model="gpt-6-luna",
            now=STARTED.timestamp(),
            surface="routine",
        )
        frozen, _ = frozen_prompt.frozen(
            database,
            "routine-chat",
            trigger="chat",
            toolset="chat",
            instructions=None,
            now=STARTED,
            zone=None,
            surface="routine",
            model="gpt-6-luna",
        )
        message = sessions.add_message(
            database, "routine-chat", sessions.Message("user", "Look"), now=STARTED.timestamp()
        )
        tasks.begin(
            database,
            session_id="routine-chat",
            message_id=message,
            instruction="Look",
            trigger="chat",
            toolset="chat",
            owner="engine",
            now=STARTED.timestamp(),
        )
        rebuilt = frozen_prompt.rebuilt(database, "routine-chat", model="gpt-6-luna")
    assert STANDARD_WORK in frozen
    assert STANDARD_WORK in rebuilt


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


def test_a_chat_is_frozen_with_its_task_folder_once_the_profile_has_a_cloud_computer() -> None:
    name_cloud_computer()
    with closing(connect()) as database:
        sessions.create_session(
            database, "named", source="chat", model="gpt-6-luna", now=STARTED.timestamp()
        )
        sessions.set_title(database, "named", "Acme renewal", source="rep")
        task_folders.folder_of(database, "named", now=STARTED)
        sessions.create_session(
            database, "unnamed", source="chat", model="gpt-6-luna", now=STARTED.timestamp()
        )

        named, unnamed = _frozen_chat(database, "named"), _frozen_chat(database, "unnamed")

    # Your cloud computer names the chat's folder where Shell starts, as Grok Bot's names
    # /workspace; until it has one, the folder is this task's.
    assert "Shell starts in this task's folder, ~/chats/Acme renewal/, in /data/home" in named
    assert "Shell starts in this task's folder in /data/home (shown as ~)" in unnamed
    assert "<task>" not in named


def test_a_chat_without_a_cloud_computer_is_told_no_home_folder() -> None:
    with closing(connect()) as database:
        sessions.create_session(
            database, "plain", source="chat", model="gpt-6-luna", now=STARTED.timestamp()
        )

        prompt = _frozen_chat(database, "plain")

    # No folder of its own where there is no cloud computer to hold one: it is told it has none.
    assert "This Atlas has no cloud computer yet" in prompt
    assert "Shell starts in this task's folder" not in prompt
    assert "<task>" not in prompt


def test_a_job_works_at_the_top_of_the_home_folder() -> None:
    name_cloud_computer()
    with closing(connect()) as database:
        sessions.create_session(
            database, "nightly", source="job", model="gpt-6-luna", now=STARTED.timestamp()
        )

        assert task_folders.folder_of(database, "nightly", now=STARTED) == "~"
        # A routine's run, as the scheduler starts one: it reads the chat's prompt.
        prompt, _ = frozen_prompt.frozen(
            database,
            "nightly",
            trigger="job",
            toolset="routine",
            instructions=None,
            now=STARTED,
            zone=None,
            surface="routine",
            model="gpt-6-luna",
            subagent=("routineRun", False),
        )

    assert "Shell starts at the top of the home folder, ~/ in /data/home" in prompt


def _pin_by_old_names(database: sqlite3.Connection, session_id: str) -> None:
    """Pin the session's tools as a release before each rename did: the Subagent tools as
    subagent_start, subagent_status, subagent_message and subagent_stop, and ReadFeed as
    feed_read."""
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
