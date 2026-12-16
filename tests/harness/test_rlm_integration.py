"""End-to-end integration tests for RLM engine mode in Atlas (`token_trials: {rlm_engine: on}`)."""

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import cast

import pytest

from atlas import paths
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete, MessageSent, RunEvent
from atlas.harness.rlm_repl import clear_all_workspaces
from atlas.harness.rlm_runtime import last_metrics
from atlas.store import emergency_stop
from atlas.store.db import connect
from atlas.store.sessions import Message, active_history, add_message, create_session
from atlas.tools.registry import ToolOutcome
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)


def _model(name: str = "gpt-6-luna") -> LanguageModelConfig:
    return LanguageModelConfig(
        model=name,
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="high",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=250_000,
    )


def _enable_rlm(extra_yaml: str = "") -> None:
    paths.config_file().write_text(
        "token_trials:\n  rlm_engine: true\n" + extra_yaml,
        encoding="utf-8",
    )


def _tool_names_sent(request: dict[str, object]) -> set[str]:
    tools = request.get("tools")
    if not isinstance(tools, list):
        return set()
    items = cast(list[object], tools)
    names: set[str] = set()
    for item in items:
        if isinstance(item, dict):
            mapping = cast(dict[str, object], item)
            if "name" in mapping:
                names.add(str(mapping["name"]))
    return names


def _request_input_text(request: dict[str, object]) -> str:
    return json.dumps(request.get("input", []), ensure_ascii=False)


async def test_standard_mode_unchanged_when_rlm_trial_off(fake_openai: FakeOpenAI) -> None:
    clear_all_workspaces()
    big_text = "NEEDLE_STANDARD_123 " + ("a" * 12_000)
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Saw the whole prompt.", "end_turn": True},
        )
    )
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("std-1", big_text, trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    req = fake_openai.requests[0]
    assert "RLMExecute" not in _tool_names_sent(req)
    assert "Recursive Language Model (RLM)" not in prompt_sent(req)
    assert "NEEDLE_STANDARD_123" in _request_input_text(req)
    assert ("a" * 5_000) in _request_input_text(req)


async def test_rlm_offloads_large_user_context_and_stitches_answer_via_rlm_var(
    fake_openai: FakeOpenAI,
) -> None:
    clear_all_workspaces()
    _enable_rlm("rlm:\n  offload_user_chars: 1000\n")
    needle_block = "\n".join(
        [f"ROW_{i:04d}: filler payload text here" for i in range(120)]
        + ["ROW_SECRET: PROJECT_ORION_BUDGET=$428,900"]
        + [f"ROW_{i:04d}: trailing filler payload" for i in range(120, 240)]
    )
    assert len(needle_block) > 5_000

    fake_openai.reply(
        ToolCall(
            "RLMExecute",
            {
                "description": "Search offloaded context for secret row",
                "code": (
                    "import re\n"
                    "m = re.search(r'PROJECT_ORION_BUDGET=\\$[0-9,]+', ctx)\n"
                    "val = m.group(0) if m else 'MISSING'\n"
                    "set_answer('Verified finding: ' + val + ' | ' + ('Z' * 1500))\n"
                    "print('found:', val)"
                ),
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "{{rlm_var:_answer}}", "end_turn": True},
        )
    )

    events: list[RunEvent] = []
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("rlm-offload-1", needle_block, trigger="chat", toolset="chat")
        async for ev in run.events:
            events.append(ev)
        await agent.aclose()
        stored = active_history(connection, "rlm-offload-1")

    req0 = fake_openai.requests[0]
    assert "RLMExecute" in _tool_names_sent(req0)
    assert "Recursive Language Model (RLM)" in prompt_sent(req0)
    assert "PROJECT_ORION_BUDGET=$428,900" not in _request_input_text(req0)
    assert "RLM Offloaded User Context" in _request_input_text(req0)
    assert "PROJECT_ORION_BUDGET=$428,900" in stored[0].message.content

    sent_events = [e for e in events if isinstance(e, MessageSent)]
    assert len(sent_events) == 1
    delivered = sent_events[0].message.content
    assert delivered.startswith("Verified finding: PROJECT_ORION_BUDGET=$428,900 | ")
    assert ("Z" * 1500) in delivered

    metrics = last_metrics("rlm-offload-1")
    assert metrics is not None
    assert metrics.repl_cells == 1
    assert metrics.offloaded_user_chars >= len(needle_block)


async def test_rlm_offloads_large_tool_outputs_into_repl_variables(
    fake_openai: FakeOpenAI,
) -> None:
    clear_all_workspaces()
    _enable_rlm("rlm:\n  offload_tool_chars: 500\n")

    huge_payload = json.dumps(
        {
            "items": [{"id": i, "note": f"entry {i} filler text"} for i in range(40)]
            + [{"id": 999, "note": "HIDDEN_INVOICE_TOTAL=$99,450"}]
            + [{"id": i, "note": f"trailing {i} filler"} for i in range(40, 80)]
        }
    )
    assert len(huge_payload) > 2_000

    fake_openai.reply(ToolCall("RecallMemory", {"query": "invoices"}))
    fake_openai.reply(
        ToolCall(
            "RLMExecute",
            {
                "code": (
                    "hit = [x for x in _out_1['items'] if x['id'] == 999][0]\n"
                    "print('EXTRACTED:', hit['note'])"
                ),
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Invoice total is $99,450.", "end_turn": True},
        )
    )

    def _answers(name: str, _args: str) -> ToolOutcome:
        if name == "RecallMemory":
            return ToolOutcome(huge_payload, True, "Recalled invoices")
        return ToolOutcome('{"ok":true}', True, "ok")

    # Note: Agent.tool_answers bypasses dispatch for RecallMemory; use real execution for RLMExecute
    # by testing via a real SearchRolodex / RecallMemory or checking RLMExecute directly.
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
            tool_answers=_answers,
        )
        run = agent.run("rlm-tool-offload-1", "Check invoices", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    # Request 1 (after RecallMemory returned huge_payload) must NOT contain the hidden middle entry!
    req1_text = _request_input_text(fake_openai.requests[1])
    assert "RLM Offloaded Tool Output (RecallMemory)" in req1_text
    assert "_out_1" in req1_text
    assert "HIDDEN_INVOICE_TOTAL=$99,450" not in req1_text
    metrics = last_metrics("rlm-tool-offload-1")
    assert metrics is not None
    assert metrics.offloaded_tool_chars == len(huge_payload)


async def test_rlm_llm_query_llm_batch_and_recursive_depth2_with_budget(
    fake_openai: FakeOpenAI,
) -> None:
    clear_all_workspaces()
    _enable_rlm("rlm:\n  max_depth: 2\n  max_subcalls: 10\n  max_concurrency: 4\n")

    fake_openai.reply(
        "LABEL_A",
        when=lambda body: (
            "Item A" in _request_input_text(body) and "focused sub-LM" in prompt_sent(body)
        ),
    )
    fake_openai.reply(
        "LABEL_B",
        when=lambda body: (
            "Item B" in _request_input_text(body) and "focused sub-LM" in prompt_sent(body)
        ),
    )
    fake_openai.reply(
        "ALPHA-99",
        when=lambda body: (
            "Confirm code" in _request_input_text(body) and "focused sub-LM" in prompt_sent(body)
        ),
    )
    fake_openai.reply(
        ToolCall(
            "RLMExecute",
            {
                "code": (
                    "sub = llm_query('Confirm code', context=ctx)\n"
                    "set_answer('CHILD_VERIFIED:' + sub)"
                ),
            },
        ),
        when=lambda body: "recursive child RLM worker" in prompt_sent(body),
    )

    fake_openai.reply(
        ToolCall(
            "RLMExecute",
            {
                "description": "Batch sub-LMs and recursive child RLM",
                "code": (
                    "batch = llm_batch(['Item A', 'Item B'])\n"
                    "child = rlm_query('Extract code', 'header\\nCODE=ALPHA-99\\nfooter')\n"
                    "print('BATCH:', batch)\n"
                    "print('CHILD:', child)"
                ),
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Batch + recursive child done.", "end_turn": True},
        )
    )

    complete: MessageComplete | None = None
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("rlm-rec-1", "Run batch and recursion", trigger="chat", toolset="chat")
        async for ev in run.events:
            if isinstance(ev, MessageComplete):
                complete = ev
        await agent.aclose()
        usage_rows = connection.execute(
            "SELECT COUNT(*) FROM usage WHERE session_id='rlm-rec-1'"
        ).fetchone()

    assert complete is not None
    assert complete.status == "complete"
    metrics = last_metrics("rlm-rec-1")
    assert metrics is not None
    assert metrics.subcalls == 4
    assert metrics.recursive_calls == 1
    assert metrics.max_depth_reached == 2
    assert usage_rows is not None and int(usage_rows[0]) >= 6
    turn2_in = _request_input_text(fake_openai.requests[-1])
    assert "LABEL_A" in turn2_in and "LABEL_B" in turn2_in
    assert "CHILD_VERIFIED:ALPHA-99" in turn2_in


async def test_rlm_budget_cap_stops_runaway_subcalls(fake_openai: FakeOpenAI) -> None:
    clear_all_workspaces()
    _enable_rlm("rlm:\n  max_subcalls: 2\n")

    fake_openai.reply(
        "ok-0",
        when=lambda body: (
            "q0" in _request_input_text(body) and "focused sub-LM" in prompt_sent(body)
        ),
    )
    fake_openai.reply(
        "ok-1",
        when=lambda body: (
            "q1" in _request_input_text(body) and "focused sub-LM" in prompt_sent(body)
        ),
    )
    fake_openai.reply(
        ToolCall(
            "RLMExecute",
            {
                "code": ("out = [llm_query(f'q{i}') for i in range(4)]\nprint(out)"),
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Synthesized under cap.", "end_turn": True},
        )
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("rlm-cap-1", "Test cap", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    metrics = last_metrics("rlm-cap-1")
    assert metrics is not None
    assert metrics.subcalls == 2
    last_in = _request_input_text(fake_openai.requests[-1])
    assert "RLM subcall budget reached (2 calls)" in last_in


async def test_rlm_ptc_routes_through_shared_action_decision(
    fake_openai: FakeOpenAI,
) -> None:
    clear_all_workspaces()
    _enable_rlm()

    fake_openai.reply(
        ToolCall(
            "RLMExecute",
            {
                "code": (
                    "r1 = atlas_tool('RecallMemory', query='tables')\n"
                    "r2 = atlas_tool('SendToUser', type='text', content='bypass')\n"
                    "print('R1_OK:', 'error' not in r1, 'R2_BLOCKED:', 'error' in r2)"
                ),
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "PTC tested.", "end_turn": True},
        )
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("rlm-ptc-1", "Remember preference", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        steps = connection.execute(
            "SELECT name, status FROM task_steps WHERE task_id IN "
            "(SELECT id FROM tasks WHERE session_id='rlm-ptc-1')"
        ).fetchall()
        await agent.aclose()

    step_names = [row[0] for row in steps]
    assert "RLMExecute" in step_names
    assert "RecallMemory" in step_names
    last_in = _request_input_text(fake_openai.requests[-1])
    assert "R1_OK: True R2_BLOCKED: True" in last_in


async def test_rlm_respects_emergency_stop(fake_openai: FakeOpenAI) -> None:
    clear_all_workspaces()
    _enable_rlm()

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        emergency_stop.engage(connection, reason="test", now=NOW.timestamp())
        run = agent.run("rlm-estop-1", "Try memory write", trigger="chat", toolset="chat")
        events = [ev async for ev in run.events]
        await agent.aclose()

    assert any(isinstance(ev, MessageComplete) for ev in events)
    assert len(fake_openai.requests) == 0


async def test_rlm_session_messages_reads_precompacted_history(fake_openai: FakeOpenAI) -> None:
    clear_all_workspaces()
    _enable_rlm()

    fake_openai.reply(
        ToolCall(
            "RLMExecute",
            {
                "code": (
                    "msgs = session_messages(0, 20)\n"
                    "found = [m['content'] for m in msgs if 'ARCHIVE_FACT_77' in m['content']]\n"
                    "print('FOUND_PRECOMPACT:', found)"
                ),
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Retrieved archived fact.", "end_turn": True},
        )
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        create_session(
            connection, "rlm-hist-1", source="chat", model="gpt-6-luna", now=NOW.timestamp()
        )
        mid = add_message(
            connection,
            "rlm-hist-1",
            Message("user", "Earlier note: ARCHIVE_FACT_77=blue-whale"),
            now=NOW.timestamp(),
        )
        connection.execute("UPDATE messages SET active=0, compacted=1 WHERE id=?", (mid,))
        connection.commit()

        run = agent.run("rlm-hist-1", "Check archived fact", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    last_in = _request_input_text(fake_openai.requests[-1])
    assert "ARCHIVE_FACT_77=blue-whale" in last_in


async def test_rlm_strips_reaction_prefix_from_json_ctx_and_blocks_card_ptc(
    fake_openai: FakeOpenAI,
) -> None:
    clear_all_workspaces()
    _enable_rlm("rlm:\n  offload_user_chars: 500\n")
    json_payload = json.dumps({"records": [{"id": i, "v": "payload"} for i in range(40)]})

    fake_openai.reply(
        ToolCall(
            "RLMExecute",
            {
                "code": (
                    "import json\n"
                    "data = json.loads(ctx)\n"
                    "blocked = atlas_tool('DraftExternalMessage', channel='email', "
                    "to=['a@example.com'], subject='Hi', body='Test')\n"
                    "print('PARSED:', len(data['records']), 'CARD_BLOCKED:', 'error' in blocked)"
                ),
            },
        )
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Parsed cleanly.", "end_turn": True},
        )
    )

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("rlm-json-1", json_payload, trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    last_in = _request_input_text(fake_openai.requests[-1])
    assert "PARSED: 40 CARD_BLOCKED: True" in last_in


def test_send_stream_parser_suppresses_rlm_var_placeholder() -> None:
    from atlas.harness.send_stream import SendStreamParser

    parser = SendStreamParser()
    raw = '{"type":"text","content":"Report:\\n{{rlm_var:_answer}}","end_turn":true}'
    emitted: list[str] = []
    retracted = False
    for idx in range(0, len(raw), 5):
        upd = parser.feed(raw[idx : idx + 5])
        if upd.delta:
            emitted.append(upd.delta)
        if upd.retract:
            retracted = True
            emitted.clear()
    assert retracted is True or "{{rlm_var:" not in "".join(emitted)
    assert not parser.emitted
