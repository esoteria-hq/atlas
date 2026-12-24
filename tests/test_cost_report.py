"""`atlas cost`: what a completed run costs with its Subagents and side calls, where that money
went by source and billing type, and how often each tool is called and fails."""

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing
from datetime import UTC, date, datetime

import pytest

from atlas.cli import main
from atlas.cost_report import report
from atlas.harness.pricing import price_of
from atlas.store import allowances, research_charges, runs, tasks, traces
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session, delete_session
from atlas.store.usage import Task, Usage, record_usage
from tests.fakes.clock import MovableClock

NOW = 1_800_000_000.0
DAY = 24 * 60 * 60
PROMPT = "You're Atlas. " * 400
TOOLS = [{"type": "function", "name": "WebSearch", "description": "Search the web. " * 200}]
NOTE = {"type": "message", "role": "developer", "content": "[CURRENT TASK]\n" + "state " * 300}
CONTEXT = {
    "type": "message",
    "role": "developer",
    "content": "<session_context>\nConversation started: Monday.\n" + "memory " * 200,
}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _task(
    database: sqlite3.Connection, session_id: str, *, toolset: str, parent: str | None = None
) -> tasks.Task:
    create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
    message_id = add_message(database, session_id, Message("user", "Find Acme's CFO"), now=NOW)
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Find Acme's CFO",
        trigger="chat",
        toolset=toolset,
        owner="test",
        now=NOW,
        parent_id=parent,
    )


def _run(
    database: sqlite3.Connection,
    task: tasks.Task,
    *,
    ending: runs.Ending = "answered",
    prompt_version: str = "v",
) -> runs.Running:
    running = runs.begin(
        database,
        session_id=task.session_id,
        task_id=task.id,
        trigger="chat",
        toolset=task.toolset,
        surface="chat",
        prompt_version=prompt_version,
        model="gpt-6-luna",
        now=NOW,
    )
    runs.end(database, running.id, ending=ending, detail=None, usage=Usage(), now=NOW + 5)
    return running


def _call(
    database: sqlite3.Connection,
    running: runs.Running,
    body: dict[str, object],
    usage: Usage,
    *,
    kind: Task = "run",
) -> None:
    usage = price_of("gpt-6-luna").bill(
        input_tokens=usage.input_tokens,
        cached_tokens=usage.cached_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        output_tokens=usage.output_tokens,
        reasoning_tokens=usage.reasoning_tokens,
    )
    token = runs.current.set(running)
    try:
        begun = traces.begin(database, body, model="gpt-6-luna", now=NOW + 1)
        traces.ended(
            begun,
            status="answered",
            output=traces.Output("Dana Ruiz is Acme's CFO."),
            usage=usage,
            first_token_at=None,
            now=NOW + 2,
        )
        record_usage(
            database,
            running.session_id,
            task=kind,
            model="gpt-6-luna",
            usage=usage,
            now=NOW + 2,
            call_id=begun.id if begun else None,
        )
    finally:
        runs.current.reset(token)


def _tool(database: sqlite3.Connection, running: runs.Running, name: str, output: str) -> None:
    token = runs.current.set(running)
    try:
        traces.tool_called(
            database,
            call_id=f"call-{name}-{output[:8]}",
            name=name,
            arguments="{}",
            output=output,
            ok=True,
            summary=name,
            started_at=NOW + 1,
            now=NOW + 2,
        )
    finally:
        runs.current.reset(token)


def _body(*history: Mapping[str, object]) -> dict[str, object]:
    return {
        "model": "gpt-6-luna",
        "instructions": PROMPT,
        "tools": TOOLS,
        "input": [CONTEXT, *history, NOTE],
        "stream": True,
    }


def _chat_with_a_subagent(database: sqlite3.Connection) -> None:
    root_task = _task(database, "chat-1", toolset="chat")
    root = _run(database, root_task)
    asked = {"type": "message", "role": "user", "content": "Find Acme's CFO"}
    _call(database, root, _body(asked), Usage(input_tokens=6_000, output_tokens=500))
    _call(
        database,
        root,
        _body(asked, {"type": "function_call_output", "call_id": "c1", "output": "x" * 4_000}),
        Usage(input_tokens=1_500, cached_tokens=5_500, output_tokens=300, reasoning_tokens=200),
    )
    _call(
        database,
        root,
        {"model": "gpt-6-luna", "instructions": "Title it.", "input": [asked]},
        Usage(input_tokens=200, output_tokens=10),
        kind="title",
    )
    _tool(database, root, "WebSearch", '{"results": []}')
    _tool(database, root, "WebSearch", '{"error": "Tavily timed out"}')
    child = _run(database, _task(database, "child-1", toolset="child", parent=root_task.id))
    _call(database, child, _body(asked), Usage(input_tokens=6_000, output_tokens=400))
    _tool(database, child, "WebFetch", '{"content": "Dana Ruiz, CFO"}')
    abandoned = _run(database, _task(database, "chat-2", toolset="chat"), ending="stopped")
    _call(database, abandoned, _body(asked), Usage(input_tokens=6_000, output_tokens=100))


def test_a_completed_run_is_costed_with_its_subagents_and_side_calls(
    database: sqlite3.Connection,
) -> None:
    _chat_with_a_subagent(database)

    lines = report(database, days=7, now=NOW + DAY)

    [chat] = [line for line in lines if line.strip().startswith("chat ")]
    assert chat.split()[:4] == ["chat", "2", "1", "2.5"]
    every_call = sum(
        cost for (cost,) in database.execute("SELECT cost_usd FROM trace_calls").fetchall()
    )
    assert f"${every_call:.5f}" in chat
    assert not any(line.strip().startswith("child ") for line in lines)


def test_runs_under_token_trials_are_their_own_kind_so_they_compare_with_the_default(
    database: sqlite3.Connection,
) -> None:
    _chat_with_a_subagent(database)
    trial = _run(
        database, _task(database, "chat-3", toolset="chat"), prompt_version="v+skill_catalog_once"
    )
    asked = {"type": "message", "role": "user", "content": "Find Acme's CFO"}
    _call(database, trial, _body(asked), Usage(input_tokens=5_000, output_tokens=500))

    lines = report(database, days=7, now=NOW + DAY)

    [row] = [line for line in lines if line.strip().startswith("chat +skill_catalog_once")]
    assert row.split()[2:5] == ["1", "1", "1.0"]
    [default] = [line for line in lines if line.strip().startswith("chat ") and "+" not in line]
    assert default.split()[1] == "2"


def test_where_the_money_went_splits_each_call_by_source_and_billing_type(
    database: sqlite3.Connection,
) -> None:
    _chat_with_a_subagent(database)

    lines = report(database, days=7, now=NOW + DAY)

    sources = {line.split("  ")[1].strip(): line for line in _section(lines, "Where the money")}
    assert {
        "system prompt",
        "tool definitions",
        "user messages",
        "tool results",
        "task note (trusted)",
        "session context",
        "output: reasoning",
        "output: answer and calls",
        "side call: title",
    } <= set(sources)
    shares = [float(line.split()[-1].rstrip("%")) for line in sources.values()]
    assert sum(shares) == pytest.approx(100, abs=0.5)
    assert float(sources["system prompt"].split()[-6]) > 0


def test_each_tool_shows_the_share_of_runs_calling_it_and_how_often_it_fails(
    database: sqlite3.Connection,
) -> None:
    _chat_with_a_subagent(database)

    lines = report(database, days=7, now=NOW + DAY)

    tools = {line.split()[0]: line.split()[1:] for line in _section(lines, "Tools")}
    assert tools["WebSearch"] == ["50%", "2", "50%"]
    assert tools["WebFetch"] == ["50%", "1", "0%"]


def _charged(
    database: sqlite3.Connection, operation: str, units: int, usd: float | None, *, at: float
) -> None:
    reservation = f"r-{operation}-{at}-{units}-{usd}"
    database.execute(
        "INSERT INTO call_allowances(id,task_id,amount,status,created_at,actual_usd,kind)"
        " VALUES (?,NULL,?,?,?,?,'paid_tool')",
        (reservation, units * 0.008, "billed" if usd is not None else "uncertain", at, usd),
    )
    database.execute(
        "INSERT INTO research_charges(reservation_id,provider,connection_id,operation,unit_bound,"
        "provider_units,unit_usd,rate_date) VALUES (?,'tavily','profile-server-key',?,?,?,0.008,"
        "'2026-10-01')",
        (reservation, operation, units, units if usd is not None else None),
    )
    database.commit()


def test_paid_web_research_is_its_own_line_beside_the_model(
    database: sqlite3.Connection,
) -> None:
    _charged(database, "web_retrieval", 1, 0.008, at=NOW)
    _charged(database, "web_retrieval", 1, 0.008, at=NOW + 60)
    _charged(database, "web_retrieval", 2, None, at=NOW + 120)
    _charged(database, "web_retrieval", 1, 0.008, at=NOW - 30 * DAY)

    lines = report(database, days=7, now=NOW + DAY)

    [tavily] = _section(lines, "Paid research by provider")
    assert tavily.split() == ["tavily", "web_retrieval", "3", "4", "0.03200"]
    assert lines[2] == "Paid research: $0.03200 in all, beside the model calls"


def researched(
    database: sqlite3.Connection,
    running: runs.Running,
    task_id: str | None,
    units: int,
    clock: MovableClock,
) -> None:
    """One paid web research call made inside `running` at `clock`'s time, the way every research
    call is charged: reserved under the run's task, recorded, then settled at its units."""
    price = research_charges.UnitPrice(date(2026, 10, 1), 0.008)
    scope = allowances.execution_allowance.set(
        allowances.ExecutionAllowance(database, task_id, clock)
    )
    run = runs.current.set(running)
    try:
        reservation = allowances.reserve(units * 0.008, kind="paid_tool")
        assert reservation is not None
        research_charges.record(
            reservation, "tavily", "profile-server-key", "web_retrieval", units, price
        )
        research_charges.settle(reservation, units, price, units)
    finally:
        runs.current.reset(run)
        allowances.execution_allowance.reset(scope)


def test_each_runs_paid_research_counts_toward_its_kind(
    database: sqlite3.Connection,
) -> None:
    clock = MovableClock(datetime.fromtimestamp(NOW, UTC))
    _run(database, _task(database, "chat-1", toolset="chat"))
    valuing = _task(database, "money-1", toolset="financial")
    money = _run(database, valuing)
    researched(database, money, valuing.id, 1, clock)
    researched(database, money, valuing.id, 1, clock)
    helper = _task(database, "child-1", toolset="child", parent=valuing.id)
    researched(database, _run(database, helper), helper.id, 2, clock)

    lines = report(database, days=7, now=NOW + DAY)

    assert "research $" in _heading(lines, "Per run")
    [financial] = [line for line in lines if line.strip().startswith("financial ")]
    [chat] = [line for line in lines if line.strip().startswith("chat ")]
    assert financial.split()[-1] == "$0.03200"
    assert chat.split()[-1] == "$0.00000"


def test_runs_before_the_window_are_left_out(database: sqlite3.Connection) -> None:
    _chat_with_a_subagent(database)

    lines = report(database, days=1, now=NOW + 10 * DAY)

    assert lines[0].startswith("Cost over the last 1 day: 0 runs")


def test_a_subagent_whose_assigning_chat_was_deleted_heads_its_own_run(
    database: sqlite3.Connection,
) -> None:
    _chat_with_a_subagent(database)
    delete_session(database, "chat-1", now=NOW)

    lines = report(database, days=7, now=NOW + DAY)

    [child] = [line for line in lines if line.strip().startswith("child ")]
    assert child.split()[1:3] == ["1", "1"]


def test_atlas_cost_prints_the_report(
    database: sqlite3.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    _chat_with_a_subagent(database)

    main(["cost", "--days", "36500"])

    assert "Where the money went" in capsys.readouterr().out


def test_virtual_compact_conversation_items_bucket_as_compaction_summaries(
    database: sqlite3.Connection,
) -> None:
    root = _run(database, _task(database, "chat-compact", toolset="chat"))
    call = {
        "type": "function_call",
        "call_id": "compact_conversation_0123456789abcdef",
        "name": "compact_conversation",
        "arguments": "{}",
    }
    output = {
        "type": "function_call_output",
        "call_id": "compact_conversation_0123456789abcdef",
        "output": "[CONTEXT SUMMARY]\nCompaction count: 1\n" + "summary " * 400,
    }
    _call(database, root, _body(call, output), Usage(input_tokens=8_000, output_tokens=200))

    lines = report(database, days=7, now=NOW + DAY)

    sources = {line.split("  ")[1].strip() for line in _section(lines, "Where the money")}
    assert "compaction summaries" in sources
    assert "tool calls (history)" not in sources
    assert "tool results" not in sources


def _heading(lines: list[str], heading: str) -> str:
    return lines[next(n for n, line in enumerate(lines) if line.startswith(heading)) + 1]


def _section(lines: list[str], heading: str) -> list[str]:
    start = next(n for n, line in enumerate(lines) if line.startswith(heading))
    rows: list[str] = []
    for line in lines[start + 2 :]:
        if not line.strip():
            break
        rows.append(line)
    return rows
