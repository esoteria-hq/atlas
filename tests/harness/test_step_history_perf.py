"""Pure-plumbing performance and behavioral-equivalence tests for step history, trace batching,
and rerun state recording."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from atlas.harness import loop, rerun_state
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.store import runs, tasks, trace_texts, traces
from atlas.store.db import connect, transaction
from atlas.store.sessions import (
    Message,
    StoredNote,
    active_history,
    add_message,
    add_note,
    create_session,
    model_task_context,
)
from atlas.store.usage import Usage


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as conn:
        yield conn


def _traced_sql(conn: sqlite3.Connection) -> list[str]:
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    return statements


def test_active_history_cache_hits_and_invalidates_across_writes_and_connections(
    database: sqlite3.Connection,
) -> None:
    create_session(database, "s1", source="chat", model="gpt-6-luna", now=1.0)
    first_id = add_message(database, "s1", Message("user", "hello"), now=1.0)
    add_note(database, first_id, StoredNote(trusted="note-1"), now=1.0)
    add_message(database, "s1", Message("assistant", "world"), now=2.0)

    baseline = active_history(database, "s1")
    assert len(baseline) == 2

    sql = _traced_sql(database)
    try:
        for _ in range(20):
            again = active_history(database, "s1")
            assert again == baseline
            again.append(again[0])
    finally:
        database.set_trace_callback(None)

    message_queries = [s for s in sql if "FROM messages" in s or "FROM message_notes" in s]
    assert message_queries == [], f"expected zero message/note queries on cache hits, got {sql}"
    assert len(active_history(database, "s1")) == 2

    add_message(database, "s1", Message("user", "same-conn update"), now=3.0)
    after_same_conn = active_history(database, "s1")
    assert len(after_same_conn) == 3
    assert after_same_conn[-1].message.content == "same-conn update"

    with closing(connect()) as other:
        add_message(other, "s1", Message("assistant", "other-conn update"), now=4.0)
    after_other_conn = active_history(database, "s1")
    assert len(after_other_conn) == 4
    assert after_other_conn[-1].message.content == "other-conn update"


def test_active_history_never_caches_uncommitted_rolled_back_writes(
    database: sqlite3.Connection,
) -> None:
    create_session(database, "s-tx", source="chat", model="gpt-6-luna", now=1.0)
    add_message(database, "s-tx", Message("user", "committed"), now=1.0)
    assert len(active_history(database, "s-tx")) == 1

    with pytest.raises(RuntimeError, match="rollback"), transaction(database):
        database.execute(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            ("s-tx", "user", "uncommitted", 2.0),
        )
        during_tx = active_history(database, "s-tx")
        assert len(during_tx) == 2
        raise RuntimeError("rollback")

    after_rollback = active_history(database, "s-tx")
    assert [m.message.content for m in after_rollback] == ["committed"]


def test_active_history_cache_separates_task_contexts(database: sqlite3.Connection) -> None:
    create_session(database, "s-task", source="chat", model="gpt-6-luna", now=1.0)
    m1 = add_message(database, "s-task", Message("user", "first"), now=1.0)
    t1 = tasks.begin(
        database,
        session_id="s-task",
        message_id=m1,
        instruction="first",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=1.0,
    )
    add_message(database, "s-task", Message("assistant", "t1 reply"), now=1.5, task_id=t1.id)
    m2 = add_message(database, "s-task", Message("user", "second"), now=2.0)
    t2 = tasks.begin(
        database,
        session_id="s-task",
        message_id=m2,
        instruction="second",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=2.0,
    )
    add_message(database, "s-task", Message("assistant", "t2 reply"), now=2.5, task_id=t2.id)

    token = model_task_context.set(t1.id)
    try:
        t1_history = [m.message.content for m in active_history(database, "s-task")]
    finally:
        model_task_context.reset(token)

    token = model_task_context.set(t2.id)
    try:
        t2_history = [m.message.content for m in active_history(database, "s-task")]
    finally:
        model_task_context.reset(token)

    assert "t1 reply" in t1_history and "t2 reply" not in t1_history
    assert "t2 reply" in t2_history and "t1 reply" not in t2_history


def test_traces_begin_batches_trace_texts_and_call_texts_over_120_items(
    database: sqlite3.Connection,
) -> None:
    create_session(database, "s-trace", source="chat", model="gpt-6-luna", now=1.0)
    items = [{"role": "user", "content": f"message number {i}"} for i in range(120)]
    tools = [
        {"type": "function", "name": f"tool_{i}", "description": f"Tool {i}"} for i in range(20)
    ]
    body = {"model": "gpt-6-luna", "instructions": "You are Atlas.", "input": items, "tools": tools}

    first = traces.begin(database, body, model="gpt-6-luna", now=1.0)
    assert first is not None
    assert traces.sent(database, first.id) == body

    body_turn_2 = {
        **body,
        "input": [*items, {"role": "user", "content": "turn 2 new message"}],
    }
    sql = _traced_sql(database)
    try:
        second = traces.begin(database, body_turn_2, model="gpt-6-luna", now=2.0)
    finally:
        database.set_trace_callback(None)

    assert second is not None
    assert traces.sent(database, second.id) == body_turn_2

    select_texts = [s for s in sql if "FROM trace_texts" in s]
    insert_texts = [s for s in sql if "INTO trace_texts" in s]
    insert_links = [s for s in sql if "INTO trace_call_texts" in s]
    assert len(select_texts) == 1, f"expected 1 batched SELECT, got {len(select_texts)}"
    assert len(insert_texts) == 1, f"expected 1 batched INSERT, got {len(insert_texts)}"
    assert len(insert_links) == 1, f"expected 1 batched call_texts INSERT, got {len(insert_links)}"


def test_trace_texts_secrets_cache_reflects_monkeypatched_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "cached-env-secret-value-999"
    assert secret not in trace_texts.secrets()
    monkeypatch.setenv("STEP_HISTORY_TEST_SECRET", secret)
    assert secret in trace_texts.secrets()
    assert secret in trace_texts.secrets()
    monkeypatch.delenv("STEP_HISTORY_TEST_SECRET")
    assert secret not in trace_texts.secrets()


def test_tool_called_parses_json_output_once(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_session(database, "s-tool", source="chat", model="gpt-6-luna", now=1.0)
    run = runs.begin(
        database,
        session_id="s-tool",
        task_id=None,
        trigger="chat",
        toolset="chat",
        surface="chat",
        prompt_version=None,
        model="gpt-6-luna",
        now=1.0,
    )
    failed_inside_calls = 0
    real_failed_inside = traces._failed_inside  # pyright: ignore[reportPrivateUsage] - spy on internal JSON parse count

    def counting_failed_inside(output: str) -> bool:
        nonlocal failed_inside_calls
        failed_inside_calls += 1
        return real_failed_inside(output)

    monkeypatch.setattr(traces, "_failed_inside", counting_failed_inside)
    token = runs.current.set(run)
    try:
        traces.tool_called(
            database,
            call_id="c-ok",
            name="search",
            arguments="{}",
            output='{"results": [1, 2, 3]}',
            ok=True,
            summary="ok",
            started_at=1.0,
            now=2.0,
        )
        assert failed_inside_calls == 1

        failed_inside_calls = 0
        traces.tool_called(
            database,
            call_id="c-fail-in",
            name="search",
            arguments="{}",
            output='{"ok": false, "reason": "bad"}',
            ok=True,
            summary="fail",
            started_at=2.0,
            now=3.0,
        )
        assert failed_inside_calls == 1
    finally:
        runs.current.reset(token)

    called = traces.tool_calls(database, run.id)
    assert [(c.call_id, c.ok, c.failed_in_its_result) for c in called] == [
        ("c-ok", True, False),
        ("c-fail-in", True, True),
    ]


def test_rerun_state_capture_single_message_query_and_incremental_redaction(
    database: sqlite3.Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_session(database, "s-rerun", source="chat", model="gpt-6-luna", now=1.0)
    first_id = add_message(database, "s-rerun", Message("user", "original ask"), now=1.0)
    for i in range(10):
        add_message(database, "s-rerun", Message("assistant", f"reply {i}"), now=2.0 + i)
    deactivated_id = add_message(database, "s-rerun", Message("user", "deactivated"), now=20.0)
    database.execute("UPDATE messages SET active = 0 WHERE id = ?", (deactivated_id,))
    database.commit()

    task = tasks.begin(
        database,
        session_id="s-rerun",
        message_id=first_id,
        instruction="original ask",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=1.0,
    )

    sql = _traced_sql(database)
    try:
        captured = rerun_state.capture(database, task)
    finally:
        database.set_trace_callback(None)

    session_message_queries = [
        s for s in sql if "FROM messages" in s and "session_id" in s and "WHERE id=" not in s
    ]
    assert len(session_message_queries) == 1, (
        f"expected 1 session messages query, got {len(session_message_queries)}"
    )
    assert [s for s in sql if "FROM message_notes" in s] == []
    captured_ids = [m["id"] for m in captured["messages"]]
    assert captured_ids == [m.id for m in active_history(database, "s-rerun")]
    assert deactivated_id not in captured_ids

    redacts: list[str] = []
    real_redact = trace_texts.redact

    def counting_redact(text: str) -> str:
        redacts.append(text)
        return real_redact(text)

    monkeypatch.setattr(trace_texts, "redact", counting_redact)

    run1 = runs.begin(
        database,
        session_id="s-rerun",
        task_id=task.id,
        trigger="chat",
        toolset="chat",
        surface="chat",
        prompt_version=None,
        model="gpt-6-luna",
        now=30.0,
        start=runs.Start(first_id, [], {}, state=captured),
    )
    redacts_after_turn1 = len(redacts)
    assert redacts_after_turn1 > 0

    add_message(database, "s-rerun", Message("user", "follow-up turn"), now=31.0)
    captured2 = rerun_state.capture(database, task)
    redacts.clear()
    run2 = runs.begin(
        database,
        session_id="s-rerun",
        task_id=task.id,
        trigger="chat",
        toolset="chat",
        surface="chat",
        prompt_version=None,
        model="gpt-6-luna",
        now=32.0,
        start=runs.Start(first_id, [], {}, state=captured2),
    )
    assert len(redacts) <= 3, f"expected only new items redacted, got {len(redacts)}"

    start1 = runs.start_of(database, run1.id)
    start2 = runs.start_of(database, run2.id)
    assert start1 is not None and start2 is not None
    assert start1.state["messages"] == captured["messages"]
    assert start2.state["messages"] == captured2["messages"]

    restore_home = tmp_path / "restore"
    restore_home.mkdir()
    copy_db = sqlite3.connect(restore_home / "atlas.db")
    try:
        database.backup(copy_db)
        rerun_state.restore(copy_db, restore_home, "s-rerun", start2.state)
        restored = [m.message.content for m in active_history(copy_db, "s-rerun")]
    finally:
        copy_db.close()
    assert restored == [m["content"] for m in captured2["messages"]]


def test_save_reply_reuses_last_request_without_rebuilding_model_request(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime
    from unittest.mock import MagicMock

    from atlas.harness.compression import Compressor
    from atlas.harness.control import RunControl
    from atlas.harness.request_size import input_tokens
    from atlas.tools.registry import ToolContext

    create_session(database, "s-loop", source="chat", model="gpt-6-luna", now=1.0)
    add_message(database, "s-loop", Message("user", "hello atlas"), now=1.0)

    transport = MagicMock()
    transport.model = "gpt-6-luna"

    def clock() -> datetime:
        return datetime.fromtimestamp(10.0, UTC)

    compressor = Compressor(
        database,
        transport,
        threshold_tokens=100_000,
        effort="medium",
        clock=clock,
        rebuild_prompt=lambda _sid: "instructions",
    )
    run = loop.RunContext(
        connection=database,
        transport=transport,
        session_id="s-loop",
        instructions="instructions",
        tools=(),
        effort="medium",
        clock=clock,
        zone=None,
        tool_context=ToolContext(memory=MagicMock(), database=database, session_id="s-loop"),
        control=RunControl(),
        compressor=compressor,
    )
    prebuilt = loop.model_request(run, grace=False)
    expected_tokens = input_tokens(prebuilt)
    run.last_request = (prebuilt, False)

    rebuilds = 0
    real_model_request = loop.model_request

    def counted_model_request(ctx: loop.RunContext, *, grace: bool) -> ModelRequest:
        nonlocal rebuilds
        rebuilds += 1
        return real_model_request(ctx, grace=grace)

    monkeypatch.setattr(loop, "model_request", counted_model_request)

    loop._save_reply(run, ModelReply(text="hi back", model="gpt-6-luna", usage=Usage()))  # pyright: ignore[reportPrivateUsage] - unit-testing reply request reuse directly

    assert rebuilds == 0
    assert run.last_request is None
    (stored_estimate,) = database.execute(
        "SELECT input_tokens FROM model_request_estimates"
    ).fetchone()
    assert stored_estimate == expected_tokens
