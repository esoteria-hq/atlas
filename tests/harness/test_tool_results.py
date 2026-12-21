"""Tool-result spilling respects the step's offered Read/SearchFiles tools and keeps paginated
readers like ReadRolodexFile intact."""

import json
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.harness.compression import Compressor
from atlas.harness.control import RunControl
from atlas.harness.loop import RunContext, ToolAnswers
from atlas.harness.openai_transport import OpenAITransport
from atlas.harness.tool_results import TURN_CHARS, SaveOptions, save_result
from atlas.harness.tool_step import run_tool
from atlas.memory.store import MemoryStore
from atlas.store import saved_results, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message, ToolCall, add_message, create_session
from atlas.tools.registry import CatalogContext, ToolContext, ToolOutcome
from atlas.tools.tool_context import RunContext as ToolRunContext

NOW = datetime(2026, 12, 21, 5, 0, tzinfo=UTC)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _run(
    database: sqlite3.Connection,
    *,
    catalog_offered: frozenset[str] = frozenset(),
    tool_answers: ToolAnswers | None = None,
) -> RunContext:
    session_id = uuid.uuid4().hex
    create_session(database, session_id, source="chat", model="deepseek-flash", now=NOW.timestamp())
    message_id = add_message(database, session_id, Message("user", "Check"), now=NOW.timestamp())
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Check calendar and rolodex",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=NOW.timestamp(),
    )
    transport = OpenAITransport(None, model="deepseek-flash", profile="dana")
    compressor = Compressor(
        database,
        transport,
        threshold_tokens=100_000,
        effort="high",
        clock=lambda: NOW,
        rebuild_prompt=lambda _sid: "system prompt",
    )
    tool_context = ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=database,
        run_state=ToolRunContext(task=task),
        catalog=CatalogContext(offered=catalog_offered),
    )
    return RunContext(
        connection=database,
        transport=transport,
        session_id=session_id,
        instructions="system prompt",
        tools=[],
        effort="high",
        clock=lambda: NOW,
        zone=None,
        tool_context=tool_context,
        control=RunControl(),
        compressor=compressor,
        tool_answers=tool_answers,
    )


def _sent_content(database: sqlite3.Connection, session_id: str, call_id: str) -> str:
    row = database.execute(
        "SELECT COALESCE(api_content, content) FROM messages WHERE session_id=? AND tool_call_id=?",
        (session_id, call_id),
    ).fetchone()
    assert row is not None and row[0] is not None
    return str(row[0])


def _payload(lines: int, body: str = "Event detail for team sync and roadmap review.") -> str:
    return "\n".join(f"[{n:04d}] {body}" for n in range(lines))


def test_20kb_output_spills_compactly_when_read_and_search_offered(
    database: sqlite3.Connection,
) -> None:
    run = _run(database)
    text = _payload(400)
    assert 19_000 < len(text.encode()) < 23_000
    call = ToolCall("call-cal", "ListCalendarEvents", "{}")

    save_result(
        run,
        call,
        ToolOutcome(text, True, "Listed calendar events."),
        SaveOptions(offered=frozenset({"ListCalendarEvents", "Read", "SearchFiles"})),
    )

    sent = _sent_content(database, run.session_id, "call-cal")
    assert sent.startswith("[Saved result: tool result call-cal; saved/")
    assert len(sent.encode()) <= 9_000
    header = sent.splitlines()[0]
    assert "Read with offset " in header and "SearchFiles finds words in it.]" in header
    found = re.search(r"saved/([a-z0-9-]+)\.txt", header)
    assert found is not None
    assert "\n".join(saved_results.lines(run.session_id, found[1])) == text


def test_20kb_output_with_read_only_mentions_read_without_searchfiles(
    database: sqlite3.Connection,
) -> None:
    run = _run(database)
    text = _payload(400)
    call = ToolCall("call-tr", "ReadTranscript", "{}")

    save_result(
        run,
        call,
        ToolOutcome(text, True, "Read transcript."),
        SaveOptions(offered=frozenset({"ReadTranscript", "Read"})),
    )

    sent = _sent_content(database, run.session_id, "call-tr")
    assert sent.startswith("[Saved result: tool result call-tr; saved/")
    assert len(sent.encode()) <= 9_000
    assert "Read with offset " in sent.splitlines()[0]
    assert "SearchFiles" not in sent


def test_readless_run_keeps_20kb_inline_and_spills_over_40kb_without_read_hints(
    database: sqlite3.Connection,
) -> None:
    offered = frozenset({"ListCalendarEvents", "ReadRolodexFile", "UpdateRolodex"})
    run = _run(database)
    medium = _payload(400)
    large = _payload(900)
    assert 19_000 < len(medium.encode()) < 23_000
    assert len(large.encode()) > 40_000

    save_result(
        run,
        ToolCall("call-med", "ListCalendarEvents", "{}"),
        ToolOutcome(medium, True, "Listed events."),
        SaveOptions(offered=offered),
    )
    save_result(
        run,
        ToolCall("call-big", "ListCalendarEvents", "{}"),
        ToolOutcome(large, True, "Listed many events."),
        SaveOptions(offered=offered),
    )

    assert _sent_content(database, run.session_id, "call-med") == medium
    spilled = _sent_content(database, run.session_id, "call-big")
    assert spilled.startswith("[Saved result: tool result call-big; saved/")
    assert "Only the start and the end are below.]" in spilled.splitlines()[0]
    assert "\n[Middle left out]\n" in spilled
    assert "Read" not in spilled and "SearchFiles" not in spilled and "read it from" not in spilled


def test_read_rolodex_file_is_not_double_spilled(database: sqlite3.Connection) -> None:
    run = _run(database)
    payload = json.dumps(
        {
            "path": "companies/acme.md",
            "version": 7,
            "total_lines": 500,
            "text": _payload(560, "Acme timeline note and meeting record."),
        }
    )
    assert 24_000 < len(payload.encode()) < 30_000

    save_result(
        run,
        ToolCall("call-rolodex", "ReadRolodexFile", '{"path":"companies/acme.md"}'),
        ToolOutcome(payload, True, "Read companies/acme.md."),
        SaveOptions(offered=frozenset({"ReadRolodexFile", "Read", "SearchFiles"})),
    )

    sent = _sent_content(database, run.session_id, "call-rolodex")
    assert sent == payload
    assert json.loads(sent)["version"] == 7


def test_turn_chars_preview_respects_offered_capabilities(database: sqlite3.Connection) -> None:
    run = _run(database)
    run.turn_chars = TURN_CHARS - 500
    text = _payload(400)

    save_result(
        run,
        ToolCall("call-preview-readless", "ListCalendarEvents", "{}"),
        ToolOutcome(text, True, "Listed events."),
        SaveOptions(offered=frozenset({"ListCalendarEvents"})),
    )

    sent = _sent_content(database, run.session_id, "call-preview-readless")
    assert "None of it is shown here.]" in sent
    assert "Read" not in sent and "SearchFiles" not in sent


@pytest.mark.anyio
async def test_run_tool_threads_offered_set_into_save_result(
    database: sqlite3.Connection,
) -> None:
    text = _payload(400)
    run = _run(
        database,
        catalog_offered=frozenset(),
        tool_answers=lambda _name, _args: ToolOutcome(text, True, "Read transcript."),
    )
    call = ToolCall("call-step", "ReadTranscript", "{}")

    events = [event async for event in run_tool(run, call, frozenset({"ReadTranscript", "Read"}))]

    assert len(events) == 1
    sent = _sent_content(database, run.session_id, "call-step")
    assert sent.startswith("[Saved result: tool result call-step; saved/")
    assert len(sent.encode()) <= 9_000
    assert "Read with offset " in sent.splitlines()[0]
    assert "SearchFiles" not in sent
