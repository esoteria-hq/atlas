"""Cache-preserving anchored inline tool disclosure, multi-turn OpenAI/Anthropic prefix invariance,
direct concrete invocation, and deterministic Before-vs-After proof."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.messages_transport import messages_request
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.harness.tool_disclosure import (
    DISCLOSURE_OPEN,
    apply_disclosures,
    find_anchors,
)
from atlas.store.db import connect
from atlas.store.sessions import (
    DisplayMetadata,
    JsonObject,
    Message,
    StoredNote,
)
from atlas.store.sessions import (
    ToolCall as StoredCall,
)
from atlas.tools.registry import definitions
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

pytestmark = pytest.mark.anyio

MONDAY = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)


def _model() -> LanguageModelConfig:
    return LanguageModelConfig(
        model="gpt-6-luna",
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


def _write_skill(home: Path, name: str, include_tools: str | None = None) -> None:
    root = home / "skills" / name
    root.mkdir(parents=True, exist_ok=True)
    extra = f"include_tools: {include_tools}\n" if include_tools else ""
    (root / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: Workflow {name}\n{extra}---\nFollow {name}.\n"
    )


def _sample_catalog() -> list[JsonObject]:
    return [
        {
            "type": "function",
            "name": "ListRolodexHistory",
            "description": "List recent Rolodex changes.",
            "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}},
            "strict": False,
        },
        {
            "type": "function",
            "name": "ListCanvases",
            "description": "List saved canvases.",
            "parameters": {"type": "object", "properties": {}},
            "strict": False,
        },
        {
            "type": "function",
            "name": "UpdateMemory",
            "description": "Update memory.",
            "parameters": {"type": "object", "properties": {}},
            "strict": False,
        },
    ]


def test_anchors_attach_after_tool_batch_and_never_split_or_duplicate() -> None:
    catalog = _sample_catalog()
    eager = {"Skill", "UpdateMemory", "GetDynamicTools", "CallDynamicTool"}
    history = [
        Message("user", "Run audit"),
        Message(
            "assistant",
            "",
            tool_calls=[
                StoredCall("c1", "Skill", '{"name": "audit"}'),
                StoredCall("c2", "UpdateMemory", "{}"),
            ],
        ),
        Message(
            "tool",
            json.dumps(
                {
                    "name": "audit",
                    "disclosed_tools": ["ListRolodexHistory", "UpdateMemory", "UnknownTool"],
                }
            ),
            tool_call_id="c1",
            tool_name="Skill",
            display_metadata=DisplayMetadata(ok=True),
        ),
        Message(
            "tool",
            json.dumps({"ok": True}),
            tool_call_id="c2",
            tool_name="UpdateMemory",
            display_metadata=DisplayMetadata(ok=True),
        ),
        Message(
            "assistant",
            "",
            tool_calls=[
                StoredCall("c3", "GetDynamicTools", '{"namespace": "atlas"}'),
            ],
        ),
        Message(
            "tool",
            json.dumps(
                {
                    "tools": [
                        {"name": "ListRolodexHistory", "parameters": {"type": "object"}},
                        {"name": "ListCanvases", "parameters": {"type": "object"}},
                    ]
                }
            ),
            tool_call_id="c3",
            tool_name="GetDynamicTools",
            display_metadata=DisplayMetadata(ok=True),
        ),
    ]

    anchors = find_anchors(history, catalog=catalog, eager_names=eager)

    assert len(anchors) == 2
    assert anchors[0].insertion_point == 3
    assert [d.name for d in anchors[0].disclosures] == ["ListRolodexHistory"]
    assert anchors[0].disclosures[0].source == "skill"
    assert anchors[1].insertion_point == 5
    assert [d.name for d in anchors[1].disclosures] == ["ListCanvases"]
    assert anchors[1].disclosures[0].source == "discovery"

    projected = apply_disclosures(history, catalog=catalog, eager_names=eager)
    assert history[3].notes == ()
    assert projected[2].notes == ()
    assert len(projected[3].notes) == 1
    assert projected[3].notes[0].trusted.startswith(DISCLOSURE_OPEN)
    assert "ListRolodexHistory" in projected[3].notes[0].trusted
    assert "UpdateMemory" not in projected[3].notes[0].trusted
    assert len(projected[5].notes) == 1
    assert "ListCanvases" in projected[5].notes[0].trusted
    assert "ListRolodexHistory" not in projected[5].notes[0].trusted
    assert '"parameters":' not in projected[5].notes[0].trusted
    assert "List saved canvases." not in projected[5].notes[0].trusted


def test_truncated_search_and_error_results_do_not_trigger_disclosure() -> None:
    catalog = _sample_catalog()
    history = [
        Message(
            "assistant",
            "",
            tool_calls=[
                StoredCall("c1", "GetDynamicTools", '{"pattern": "Rolodex"}'),
                StoredCall("c2", "Skill", '{"name": "broken"}'),
            ],
        ),
        Message(
            "tool",
            json.dumps(
                {"tools": [{"name": "ListRolodexHistory", "description": "short... [truncated]"}]}
            ),
            tool_call_id="c1",
            tool_name="GetDynamicTools",
            display_metadata=DisplayMetadata(ok=True),
        ),
        Message(
            "tool",
            json.dumps({"error": "failed", "disclosed_tools": ["ListRolodexHistory"]}),
            tool_call_id="c2",
            tool_name="Skill",
            display_metadata=DisplayMetadata(ok=False),
        ),
    ]

    assert find_anchors(history, catalog=catalog, eager_names=()) == []


def _minimal_frozen_tools() -> list[JsonObject]:
    return [
        {
            "type": "function",
            "name": "Skill",
            "description": "Load a skill.",
            "parameters": {"type": "object", "properties": {"name": {"type": "string"}}},
            "strict": False,
        },
        {
            "type": "function",
            "name": "GetDynamicTools",
            "description": "Discover tools.",
            "parameters": {"type": "object", "properties": {}},
            "strict": False,
        },
        {
            "type": "function",
            "name": "CallDynamicTool",
            "description": "Call dynamic tool.",
            "parameters": {"type": "object", "properties": {}},
            "strict": False,
        },
    ]


def _four_turn_histories() -> tuple[list[Message], ...]:
    turn1 = [Message("user", "Start audit.", notes=(StoredNote(trusted="[CURRENT TASK]\nAudit"),))]
    turn2 = [
        *turn1,
        Message(
            "assistant",
            "",
            tool_calls=[
                StoredCall("c1", "Skill", '{"name": "rolodex-audit"}'),
                StoredCall("c2", "Skill", '{"query": "nothing"}'),
            ],
        ),
        Message(
            "tool",
            json.dumps({"name": "rolodex-audit", "disclosed_tools": ["ListRolodexHistory"]}),
            tool_call_id="c1",
            tool_name="Skill",
            display_metadata=DisplayMetadata(ok=True),
        ),
        Message(
            "tool",
            json.dumps({"matches": []}),
            tool_call_id="c2",
            tool_name="Skill",
            display_metadata=DisplayMetadata(ok=True),
        ),
    ]
    turn3 = [
        *turn2,
        Message("assistant", "", tool_calls=[StoredCall("c3", "ListRolodexHistory", "{}")]),
        Message(
            "tool",
            json.dumps({"entries": []}),
            tool_call_id="c3",
            tool_name="ListRolodexHistory",
            display_metadata=DisplayMetadata(ok=True),
        ),
    ]
    turn4 = [
        *turn3,
        Message("assistant", "All clear."),
        Message(
            "user", "Now list canvases.", notes=(StoredNote(trusted="[CURRENT TASK]\nCanvas"),)
        ),
        Message("assistant", "", tool_calls=[StoredCall("c4", "Skill", '{"name": "canvas-work"}')]),
        Message(
            "tool",
            json.dumps(
                {
                    "name": "canvas-work",
                    "disclosed_tools": ["ListRolodexHistory", "ListCanvases"],
                }
            ),
            tool_call_id="c4",
            tool_name="Skill",
            display_metadata=DisplayMetadata(ok=True),
        ),
    ]
    return turn1, turn2, turn3, turn4


def test_multiturn_cache_prefix_invariance_openai_and_anthropic() -> None:
    catalog = _sample_catalog()
    frozen_tools = _minimal_frozen_tools()
    eager_names = {tool["name"] for tool in frozen_tools}
    transport = OpenAITransport(None, model="gpt-6-luna", profile="dana")

    openai_bodies: list[dict[str, Any]] = []
    anthropic_bodies: list[dict[str, Any]] = []
    for raw_history in _four_turn_histories():
        projected = apply_disclosures(raw_history, catalog=catalog, eager_names=eager_names)
        req = ModelRequest(
            "You are Atlas.",
            projected,
            "medium",
            1024,
            frozen_tools,
            cache_scope="s-cache",
            runs_own=True,
        )
        oai = transport.responses_body(req)
        openai_bodies.append(oai)
        anthropic_bodies.append(messages_request(oai, effort="medium", summaries=False))

    for before, after in zip(openai_bodies, openai_bodies[1:], strict=False):
        assert after["instructions"] == before["instructions"]
        assert after["tools"] == before["tools"]
        assert after["input"][: len(before["input"])] == before["input"]

    for before, after in zip(anthropic_bodies, anthropic_bodies[1:], strict=False):
        assert after["system"] == before["system"]
        assert after["tools"] == before["tools"]
        assert after["messages"][: len(before["messages"])] == before["messages"]

    for turn in anthropic_bodies[-1]["messages"]:
        if turn["role"] == "user":
            types = [block["type"] for block in turn["content"]]
            first_non_result = next(
                (i for i, kind in enumerate(types) if kind != "tool_result"), len(types)
            )
            assert all(kind != "tool_result" for kind in types[first_non_result:])

    t2_input = openai_bodies[1]["input"]
    c1_idx = next(
        i
        for i, item in enumerate(t2_input)
        if item.get("call_id") == "c1" and item["type"] == "function_call_output"
    )
    c2_idx = next(
        i
        for i, item in enumerate(t2_input)
        if item.get("call_id") == "c2" and item["type"] == "function_call_output"
    )
    disc_idx = next(
        i
        for i, item in enumerate(t2_input)
        if item.get("role") == "developer"
        and str(item.get("content", "")).startswith(DISCLOSURE_OPEN)
    )
    assert c2_idx == c1_idx + 1
    assert disc_idx == c2_idx + 1


async def test_skill_include_tools_enables_direct_invocation_end_to_end(
    isolated_home: Path,
    fake_openai: FakeOpenAI,
) -> None:
    _write_skill(isolated_home, "rolodex-audit", include_tools="ListRolodexHistory")

    fake_openai.reply(ToolCall("Skill", {"name": "rolodex-audit"}, call_id="load-1"))
    fake_openai.reply(ToolCall("ListRolodexHistory", {}, call_id="direct-1"))
    fake_openai.reply(ToolCall("SendToUser", {"content": "Audited directly.", "end_turn": True}))

    with closing(connect()) as db:
        agent = Agent(
            db,
            fake_openai.client(),
            language_model=_model(),
            profile="dana",
            clock=lambda: MONDAY,
        )
        run = agent.run("direct-session", "Audit my rolodex", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()

    requests = [
        body
        for body in fake_openai.requests
        if body.get("prompt_cache_key", "").endswith(":direct-session")
    ]
    assert len(requests) == 3

    top_names = {tool["name"] for tool in requests[0]["tools"]}
    assert "ListRolodexHistory" not in top_names
    assert all(req["tools"] == requests[0]["tools"] for req in requests)
    assert all(req["instructions"] == requests[0]["instructions"] for req in requests)

    for before, after in zip(requests, requests[1:], strict=False):
        assert after["input"][: len(before["input"])] == before["input"]

    disclosures = [
        item["content"]
        for item in requests[1]["input"]
        if item.get("role") == "developer"
        and str(item.get("content", "")).startswith(DISCLOSURE_OPEN)
    ]
    assert len(disclosures) == 1
    assert '"name": "ListRolodexHistory"' in disclosures[0]
    assert '"parameters":' in disclosures[0]

    direct_out = next(
        json.loads(item["output"])
        for item in requests[2]["input"]
        if item.get("type") == "function_call_output" and item.get("call_id") == "direct-1"
    )
    assert "error" not in direct_out


async def _run_before_flow(
    fake_openai: FakeOpenAI, session_id: str, when: datetime
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Baseline: skill without `include_tools`, then GetDynamicTools, CallDynamicTool, reply."""
    fake_openai.reply(ToolCall("Skill", {"name": "rolodex-legacy"}, call_id=f"{session_id}-skill"))
    fake_openai.reply(
        ToolCall(
            "GetDynamicTools",
            {"namespace": "atlas", "toolName": "ListRolodexHistory"},
            call_id=f"{session_id}-lookup",
        )
    )
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {"namespace": "atlas", "toolName": "ListRolodexHistory", "arguments": {}},
            call_id=f"{session_id}-exec",
        )
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Legacy audit complete.", "end_turn": True})
    )
    with closing(connect()) as db:
        agent = Agent(
            db, fake_openai.client(), language_model=_model(), profile="dana", clock=lambda: when
        )
        run = agent.run(session_id, "Audit rolodex history", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()
    reqs = [
        body
        for body in fake_openai.requests
        if body.get("prompt_cache_key", "").endswith(f":{session_id}")
    ]
    exec_out = next(
        json.loads(item["output"])
        for item in reqs[-1]["input"]
        if item.get("type") == "function_call_output"
        and item.get("call_id") == f"{session_id}-exec"
    )
    return reqs, exec_out


async def _run_after_flow(
    fake_openai: FakeOpenAI, session_id: str, when: datetime
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """After: skill with `include_tools` -> direct concrete tool call -> SendToUser."""
    fake_openai.reply(ToolCall("Skill", {"name": "rolodex-inline"}, call_id=f"{session_id}-skill"))
    fake_openai.reply(ToolCall("ListRolodexHistory", {}, call_id=f"{session_id}-exec"))
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Inline audit complete.", "end_turn": True})
    )
    with closing(connect()) as db:
        agent = Agent(
            db, fake_openai.client(), language_model=_model(), profile="dana", clock=lambda: when
        )
        run = agent.run(session_id, "Audit rolodex history", trigger="chat", toolset="chat")
        async for _ in run.events:
            pass
        await agent.aclose()
    reqs = [
        body
        for body in fake_openai.requests
        if body.get("prompt_cache_key", "").endswith(f":{session_id}")
    ]
    exec_out = next(
        json.loads(item["output"])
        for item in reqs[-1]["input"]
        if item.get("type") == "function_call_output"
        and item.get("call_id") == f"{session_id}-exec"
    )
    return reqs, exec_out


def _prefix_reuse_ratio(
    before_body: dict[str, Any], after_body: dict[str, Any], *, api: str
) -> float:
    """Exact provider-side prompt-cache prefix reuse fraction between consecutive requests.

    On both OpenAI Responses API and Anthropic Messages API, top-level `tools` and system
    instructions precede conversation messages in the cached prefix; mutating `tools` or
    `instructions`/`system` invalidates the entire prefix (0.0% reuse).
    """
    if api == "openai":
        if (
            before_body["instructions"] != after_body["instructions"]
            or before_body["tools"] != after_body["tools"]
        ):
            return 0.0
        before_items, after_items = before_body["input"], after_body["input"]
    else:
        if (
            before_body["system"] != after_body["system"]
            or before_body["tools"] != after_body["tools"]
        ):
            return 0.0
        before_items, after_items = before_body["messages"], after_body["messages"]
    if not before_items:
        return 1.0
    matched_bytes = 0
    total_bytes = sum(len(json.dumps(item, sort_keys=True).encode()) for item in before_items)
    for left, right in zip(before_items, after_items, strict=False):
        if left != right:
            break
        matched_bytes += len(json.dumps(left, sort_keys=True).encode())
    return matched_bytes / total_bytes if total_bytes else 1.0


async def test_before_vs_after_proof_turn_reduction_and_prompt_cache_preservation(
    isolated_home: Path,
    fake_openai: FakeOpenAI,
) -> None:
    """Deterministic Before-vs-After proof across 5 alternating runs:
    1. Turn count: Before (3 tool turns: Skill -> GetDynamicTools -> CallDynamicTool; 4 LLM calls)
       vs After (2 tool turns: Skill -> ListRolodexHistory; 3 LLM calls) = 33.3% fewer tool turns
       and 1 full LLM round-trip saved per skill-unlocked workflow, with 0 errors.
    2. Cache prefix preservation: mutating `request.tools` mid-conversation yields 0.0% cached
       prefix reuse after unlock, whereas anchored inline disclosure yields 100.0% byte-identical
       prefix reuse on BOTH OpenAI Responses API and Anthropic Messages API across all turns.
    """
    _write_skill(isolated_home, "rolodex-legacy")
    _write_skill(isolated_home, "rolodex-inline", include_tools="ListRolodexHistory")

    before_tool_turns: list[int] = []
    after_tool_turns: list[int] = []
    after_oai_reuse: list[float] = []
    after_ant_reuse: list[float] = []
    naive_oai_reuse: list[float] = []
    naive_ant_reuse: list[float] = []

    list_rolodex_schema = next(t for t in definitions("chat") if t["name"] == "ListRolodexHistory")

    for trial in range(5):
        when = MONDAY + timedelta(minutes=trial * 10)
        before_reqs, before_out = await _run_before_flow(fake_openai, f"before-{trial}", when)
        after_reqs, after_out = await _run_after_flow(fake_openai, f"after-{trial}", when)

        assert "error" not in before_out
        assert "error" not in after_out

        before_tool_turns.append(len(before_reqs) - 1)
        after_tool_turns.append(len(after_reqs) - 1)

        after_ant = [messages_request(req, effort="high", summaries=False) for req in after_reqs]
        for prev, curr in zip(after_reqs, after_reqs[1:], strict=False):
            after_oai_reuse.append(_prefix_reuse_ratio(prev, curr, api="openai"))
        for prev, curr in zip(after_ant, after_ant[1:], strict=False):
            after_ant_reuse.append(_prefix_reuse_ratio(prev, curr, api="anthropic"))

        mutated_oai_t2 = {**after_reqs[1], "tools": [*after_reqs[1]["tools"], list_rolodex_schema]}
        mutated_ant_t2 = messages_request(mutated_oai_t2, effort="high", summaries=False)
        naive_oai_reuse.append(_prefix_reuse_ratio(after_reqs[0], mutated_oai_t2, api="openai"))
        naive_ant_reuse.append(_prefix_reuse_ratio(after_ant[0], mutated_ant_t2, api="anthropic"))

    assert before_tool_turns == [3, 3, 3, 3, 3]
    assert after_tool_turns == [2, 2, 2, 2, 2]
    reduction = (before_tool_turns[0] - after_tool_turns[0]) / before_tool_turns[0]
    assert reduction == pytest.approx(1 / 3)

    assert all(ratio == 0.0 for ratio in naive_oai_reuse)
    assert all(ratio == 0.0 for ratio in naive_ant_reuse)

    assert all(ratio == 1.0 for ratio in after_oai_reuse)
    assert all(ratio == 1.0 for ratio in after_ant_reuse)
