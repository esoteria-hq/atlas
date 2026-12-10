"""Unit tests for cache-sharing session forking, migration schema preservation, and call-time
clone tool enforcement."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas.harness import session_fork
from atlas.memory.store import MemoryStore
from atlas.source_refs import SourceRef
from atlas.store import tasks
from atlas.store.db import MIGRATIONS, connect, migrate, open_database
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tool_catalog,
    freeze_tools,
    frozen_system_prompt,
    frozen_tool_catalog,
    frozen_tools,
    set_prompt_version,
)
from atlas.store.sessions import (
    Message,
    StoredMessage,
    StoredNote,
    ToolCall,
    active_history,
    add_message,
    add_note,
    create_session,
    find_session,
    model_task_context,
)
from atlas.tools.registry import (
    CALL_DYNAMIC_TOOL,
    ToolContext,
    assemble_tools,
    capability_names,
    dispatch,
)
from atlas.tools.tool_context import CatalogContext, RunContext


@pytest.mark.no_database
def test_clone_migration_preserves_columns_indexes_trigger_and_accepts_clone(
    tmp_path: Path,
) -> None:
    clone_migration = "202612101202_clone_subagent_type.sql"
    prior = tmp_path / "prior-migrations"
    prior.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name != clone_migration:
            (prior / source.name).write_bytes(source.read_bytes())

    with closing(open_database()) as database:
        migrate(database, prior)
        columns_before = [row[1] for row in database.execute("PRAGMA table_info(tasks)")]
        indexes_before = sorted(
            row[0]
            for row in database.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='tasks'"
                " AND name NOT LIKE 'sqlite_autoindex_%'"
            )
        )
        trigger_before = database.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger'"
            " AND name='financial_source_direction'"
        ).fetchone()
        assert trigger_before is not None

        create_session(database, "s-parent", source="chat", model="gpt-6-luna", now=1.0)
        msg_id = add_message(database, "s-parent", Message("user", "Hello"), now=1.0)
        parent = tasks.begin(
            database,
            session_id="s-parent",
            message_id=msg_id,
            instruction="Hello",
            trigger="chat",
            toolset="chat",
            owner="owner",
            now=1.0,
        )
        database.execute("UPDATE tasks SET round_work = 1 WHERE id = ?", (parent.id,))

        applied = migrate(database)
        assert applied == [clone_migration]

        columns_after = [row[1] for row in database.execute("PRAGMA table_info(tasks)")]
        indexes_after = sorted(
            row[0]
            for row in database.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='tasks'"
                " AND name NOT LIKE 'sqlite_autoindex_%'"
            )
        )
        trigger_after = database.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger'"
            " AND name='financial_source_direction'"
        ).fetchone()
        assert columns_after == columns_before
        assert columns_after[-1] == "round_work"
        assert indexes_after == indexes_before
        assert trigger_after == trigger_before
        assert "financial_followed" in trigger_after[0]
        assert database.execute(
            "SELECT round_work FROM tasks WHERE id = ?", (parent.id,)
        ).fetchone() == (1,)

        create_session(database, "s-clone", source="job", model="gpt-6-luna", now=2.0)
        clone_msg = add_message(database, "s-clone", Message("user", "Subtask"), now=2.0)
        clone = tasks.begin(
            database,
            session_id="s-clone",
            message_id=clone_msg,
            instruction="Subtask",
            trigger="job",
            toolset="child",
            owner="owner",
            now=2.0,
            parent_id=parent.id,
            subagent_type="clone",
            description="Forked helper",
            readonly=True,
        )
        assert clone.subagent_type == "clone"
        assert clone.readonly == 1
        assert database.execute("PRAGMA foreign_key_check").fetchall() == []


def test_settled_prefix_excludes_current_task_call_and_unclosed_turns() -> None:
    u1 = StoredMessage(1, Message("user", "Turn 1"))
    a1 = StoredMessage(
        2, Message("assistant", "", tool_calls=(ToolCall("c1", "SearchPastChats", "{}"),))
    )
    t1 = StoredMessage(
        3, Message("tool", '{"ok":true}', tool_call_id="c1", tool_name="SearchPastChats")
    )
    a2 = StoredMessage(4, Message("assistant", "Found it."))
    u2 = StoredMessage(5, Message("user", "Turn 2"))
    a3_parallel = StoredMessage(
        6,
        Message(
            "assistant",
            "",
            tool_calls=(
                ToolCall("c2", "SendToUser", '{"content":"Working"}'),
                ToolCall("c3", "Task", '{"subagent_type":"clone"}'),
            ),
        ),
    )
    t2 = StoredMessage(
        7, Message("tool", '{"sent":true}', tool_call_id="c2", tool_name="SendToUser")
    )

    prefix = session_fork.settled_prefix(
        [u1, a1, t1, a2, u2, a3_parallel, t2], exclude_call_id="c3"
    )
    assert [m.id for m in prefix] == [1, 2, 3, 4, 5]

    prefix_without_id = session_fork.settled_prefix([u1, a1, t1, a2, u2, a3_parallel, t2])
    assert [m.id for m in prefix_without_id] == [1, 2, 3, 4, 5]

    a4_task = StoredMessage(
        8,
        Message("assistant", "", tool_calls=(ToolCall("c4", "Task", '{"subagent_type":"clone"}'),)),
    )
    prefix_multi_step = session_fork.settled_prefix([u1, a1, t1, a4_task], exclude_call_id="c4")
    assert [m.id for m in prefix_multi_step] == [1, 2, 3]


def test_fork_session_copies_prompt_tools_catalog_notes_and_addressed_user_messages() -> None:
    with closing(connect()) as database:
        parent, m1 = _seed_parent_session(database)
        _assert_forked_child_session(database, parent, m1)


def _seed_parent_session(database: sqlite3.Connection) -> tuple[tasks.Task, int]:
    create_session(
        database,
        "parent-sess",
        source="chat",
        model="gpt-6-luna",
        now=10.0,
        instructions="Custom instructions",
        surface="chat",
    )
    tools, catalog = assemble_tools("chat", users_own=True)
    freeze_system_prompt(database, "parent-sess", "FROZEN SYSTEM PROMPT EXACT BYTES")
    freeze_tools(database, "parent-sess", tools)
    freeze_tool_catalog(database, "parent-sess", catalog)
    set_prompt_version(database, "parent-sess", "v-test-fingerprint")

    m1 = add_message(
        database,
        "parent-sess",
        Message(
            "user", "Secret token is ZEBRA-42.", api_content="[time] Secret token is ZEBRA-42."
        ),
        now=10.0,
    )
    add_note(
        database, m1, StoredNote(evidence='{"k":"v"}', trusted="[CURRENT TASK] state 1"), now=10.0
    )
    parent = tasks.begin(
        database,
        session_id="parent-sess",
        message_id=m1,
        instruction="Secret token is ZEBRA-42.",
        trigger="chat",
        toolset="chat",
        owner="owner",
        now=10.0,
    )
    token = model_task_context.set(parent.id)
    try:
        add_message(
            database,
            "parent-sess",
            Message(
                "assistant",
                "",
                reasoning_items=({"type": "reasoning", "id": "rs_1", "summary": []},),
                reasoning_model="gpt-6-luna",
                tool_calls=(ToolCall("call-search", "SearchPastChats", '{"query":"zebra"}'),),
            ),
            now=11.0,
        )
        m3 = add_message(
            database,
            "parent-sess",
            Message(
                "tool",
                '{"hits":[]}',
                tool_call_id="call-search",
                tool_name="SearchPastChats",
                source_refs=(SourceRef("past_chat", "c1"),),
            ),
            now=12.0,
        )
        add_note(database, m3, StoredNote(news="[news line]"), now=12.0)
        add_message(
            database,
            "parent-sess",
            Message(
                "assistant",
                "",
                tool_calls=(ToolCall("call-task", "Task", '{"subagent_type":"clone"}'),),
            ),
            now=13.0,
        )
        forked = session_fork.fork_session(
            database,
            parent=parent,
            child_session_id="child-sess",
            now=14.0,
            exclude_call_id="call-task",
        )
    finally:
        model_task_context.reset(token)
    assert forked is True
    return parent, m1


def _assert_forked_child_session(database: sqlite3.Connection, parent: tasks.Task, m1: int) -> None:
    child_session = find_session(database, "child-sess")
    assert child_session is not None
    assert child_session.model == "gpt-6-luna"
    assert child_session.prompt_version == "v-test-fingerprint"
    assert frozen_system_prompt(database, "child-sess") == frozen_system_prompt(
        database, "parent-sess"
    )
    assert frozen_tools(database, "child-sess") == frozen_tools(database, "parent-sess")
    assert frozen_tool_catalog(database, "child-sess") == frozen_tool_catalog(
        database, "parent-sess"
    )

    parent_hashes = database.execute(
        "SELECT system_prompt_hash, tools_hash, tool_catalog_hash FROM sessions WHERE id = ?",
        ("parent-sess",),
    ).fetchone()
    child_hashes = database.execute(
        "SELECT system_prompt_hash, tools_hash, tool_catalog_hash FROM sessions WHERE id = ?",
        ("child-sess",),
    ).fetchone()
    assert child_hashes == parent_hashes

    assign_id = add_message(
        database,
        "child-sess",
        Message("user", "Verify code", api_content=session_fork.clone_assignment("Verify code")),
        now=15.0,
    )
    child_task = tasks.begin(
        database,
        session_id="child-sess",
        message_id=assign_id,
        instruction="Verify code",
        trigger="job",
        toolset="child",
        owner="owner",
        now=15.0,
        parent_id=parent.id,
        subagent_type="clone",
    )
    child_token = model_task_context.set(child_task.id)
    try:
        child_history = active_history(database, "child-sess")
    finally:
        model_task_context.reset(child_token)

    assert len(child_history) == 4
    assert [s.message.role for s in child_history] == ["user", "assistant", "tool", "user"]
    assert child_history[0].message.api_content == f"[t{m1}u] [time] Secret token is ZEBRA-42."
    assert len(child_history[0].message.notes) == 1
    assert child_history[0].message.notes[0].trusted == "[CURRENT TASK] state 1"
    assert child_history[1].message.reasoning_model == "gpt-6-luna"
    assert len(child_history[1].message.reasoning_items) == 1
    assert child_history[2].message.tool_call_id == "call-search"
    assert child_history[2].message.source_refs == (SourceRef("past_chat", "c1"),)
    assert child_history[2].message.notes[0].news == "[news line]"
    assert all(
        call.call_id != "call-task"
        for stored in child_history
        for call in stored.message.tool_calls
    )
    assert session_fork.cache_scope(database, child_task) == "parent-sess"


@pytest.mark.anyio
async def test_clone_call_time_enforcement_blocks_disallowed_tools_and_allows_work_tools() -> None:
    with closing(connect()) as database:
        await _run_call_time_enforcement_assertions(database)


async def _run_call_time_enforcement_assertions(database: sqlite3.Connection) -> None:
    now_dt = datetime(2026, 12, 10, tzinfo=UTC)
    now = now_dt.timestamp()
    create_session(database, "parent-s", source="chat", model="gpt-6-luna", now=now)
    pm = add_message(database, "parent-s", Message("user", "Help"), now=now)
    parent = tasks.begin(
        database,
        session_id="parent-s",
        message_id=pm,
        instruction="Help",
        trigger="chat",
        toolset="chat",
        owner="owner",
        now=now,
    )
    tools, catalog = assemble_tools("chat", users_own=True)
    # Include AskUserQuestion (offered in non-chat parents) to verify call-time refusal.
    proactive_tools, proactive_catalog = assemble_tools("proactive", users_own=False)
    ask_tool = next(
        t for t in [*proactive_tools, *proactive_catalog] if t["name"] == "AskUserQuestion"
    )
    catalog = [*catalog, ask_tool]
    offered = capability_names(tools, catalog)

    def make_clone_context(*, readonly: bool) -> ToolContext:
        sid = f"clone-{'ro' if readonly else 'rw'}"
        create_session(database, sid, source="job", model="gpt-6-luna", now=now)
        cm = add_message(database, sid, Message("user", "Check"), now=now)
        clone_task = tasks.begin(
            database,
            session_id=sid,
            message_id=cm,
            instruction="Check",
            trigger="job",
            toolset="child",
            owner="owner",
            now=now,
            parent_id=parent.id,
            subagent_type="clone",
            readonly=readonly,
        )
        return ToolContext(
            session_id=sid,
            memory=MemoryStore(session_id=sid, clock=lambda: now_dt),
            database=database,
            clock=lambda: now_dt,
            run_state=RunContext(trigger="job", tool_call_id="tc-1", task=clone_task),
            catalog=CatalogContext(offered=offered, tool_catalog=catalog),
        )

    rw_ctx = make_clone_context(readonly=False)
    for forbidden, expected_reason in [
        ("SendToUser", "Only the main agent talks to the user"),
        ("Task", "Subagents don't start Subagents"),
        ("AskUserQuestion", "Only the main agent talks to the user"),
        ("UpdateMemory", "only through the main agent"),
        ("DraftExternalMessage", "under the user's name"),
        ("TodoWrite", "Subagents don't start Subagents"),
    ]:
        outcome = await dispatch(forbidden, "{}", rw_ctx, offered=offered)
        assert outcome.ok is False, f"{forbidden} must be refused for clone"
        payload = json.loads(outcome.output)
        assert payload["category"] == "not_permitted"
        assert expected_reason in payload["error"]

    # Attempting to call a forbidden tool via CallDynamicTool is also deterministically refused.
    bridge_args = json.dumps(
        {
            "namespace": "atlas",
            "toolName": "UpdateRoutine",
            "arguments": {"action": "get", "routine_id": "r1"},
        }
    )
    via_bridge = await dispatch(CALL_DYNAMIC_TOOL, bridge_args, rw_ctx, offered=offered)
    assert via_bridge.ok is False
    assert "not permitted for a clone Subagent" in via_bridge.output

    # Allowed work tool succeeds.
    allowed = await dispatch("RecallMemory", '{"query":"budget"}', rw_ctx, offered=offered)
    assert allowed.ok is True

    # Readonly clone refuses mutating tools like WriteFile at call time.
    ro_ctx = make_clone_context(readonly=True)
    ro_write = await dispatch(
        "WriteFile", '{"path":"notes.txt","content":"hi"}', ro_ctx, offered=offered
    )
    assert ro_write.ok is False
    assert "changes nothing" in ro_write.output
