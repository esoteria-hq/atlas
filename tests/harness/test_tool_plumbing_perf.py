"""Performance and behavioral invariants for Area 3 tool and harness plumbing."""

import asyncio
import base64
import json
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import zstandard

from atlas.connections.reach import Reach, reach_by_id
from atlas.harness import auto_review, compressed_http, gemini_transport
from atlas.harness.auto_review import Excerpt, ProposedAction, Reviewer, RuleSentences, Verdict
from atlas.harness.delegation import Delegations, StartChild
from atlas.harness.gemini_transport import GeminiTransport
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.integrations.providers import Providers
from atlas.memory.store import MemoryStore
from atlas.pictures import Picture
from atlas.store import action_reviews, sessions, tasks
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.sessions import Message, ToolCall
from atlas.store.usage import Usage
from atlas.tools import connector_actions, permission_gate
from atlas.tools.action_decision.before_a_call import decide_call
from atlas.tools.action_decision.decision import RunsNow
from atlas.tools.call_targets import Found, Target
from atlas.tools.connected import using
from atlas.tools.registry import (
    DecisionContext,
    JsonObject,
    RunContext,
    ServiceContext,
    ToolContext,
)
from tests.fakes.fake_brex import FakeBrex

pytestmark = pytest.mark.anyio

NOW = 1791532800.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


async def test_read_only_target_tool_calls_find_once_through_permission_gate_and_target_of(
    database: sqlite3.Connection,
    fake_brex: FakeBrex,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = save_connection(
        database,
        provider="brex",
        address="ops@northwind.io",
        name="Northwind",
        scopes=(),
        now=NOW,
    )
    context = ToolContext(
        session_id="s-read-target",
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        services=ServiceContext(providers=Providers(fake_brex.provider())),
    )
    reach = reach_by_id(using(context), connection.id)
    assert isinstance(reach, Reach)

    find_calls = 0

    async def find(args: JsonObject, ctx: ToolContext) -> Found[dict[str, str]]:
        nonlocal find_calls
        find_calls += 1
        return Found([reach], {"app": str(args.get("app", "brex"))})

    target = Target(find, lambda _error: None)

    def resolve_target(_name: str) -> Target[dict[str, str]]:
        return target

    monkeypatch.setattr(connector_actions, "target_of", resolve_target)

    args: JsonObject = {"app": "brex", "action": "list_accounts"}
    gated = await permission_gate.apply_level("RunFinanceRead", args, context)

    assert isinstance(gated, ToolContext)
    assert gated.action.permission_level is None
    assert gated.action.review_required is False
    assert find_calls == 1

    resolved = await target.of(args, gated)

    assert resolved is not None
    assert resolved.reach.connection.id == connection.id
    assert resolved.data == {"app": "brex"}
    assert find_calls == 1


class _DelayedChunkTransport:
    model = "gpt-6-luna"

    def __init__(
        self,
        *,
        delays_by_chunk: dict[int, float],
        decisions_by_chunk: dict[int, dict[str, Any]],
    ) -> None:
        self._delays = delays_by_chunk
        self._decisions = decisions_by_chunk
        self.calls = 0

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.calls += 1
        text = request.history[0].content
        start = text.index("<proposed_tool_call")
        inner = text[text.index(">", start) + 1 : text.index("</proposed_tool_call>")]
        proposed = json.loads(inner)
        chunk_number = int(proposed["review_chunk"]["chunk"])
        await asyncio.sleep(self._delays.get(chunk_number, 0.04))
        payload = self._decisions.get(
            chunk_number,
            {
                "blocked_effect": "none",
                "outbound_authorization": "not_outbound",
                "decision": "ALLOW",
                "reason": f"Chunk {chunk_number} safe.",
            },
        )
        call = ToolCall(f"c-{chunk_number}", "classify_auto_review_action", json.dumps(payload))
        usage = Usage(input_tokens=100, output_tokens=20)
        return ModelReply(self.model, "", tool_calls=[call], usage=usage)


async def test_check_chunks_runs_six_chunks_concurrently_with_identical_verdict_and_usage(
    database: sqlite3.Connection,
) -> None:
    rules = RuleSentences(
        allow_automatically=("Rule A", "Rule B"),
        ask_first=(),
    )
    decisions = {
        1: {
            "blocked_effect": "none",
            "outbound_authorization": "not_outbound",
            "decision": "ALLOW",
            "reason": "Chunk 1 ok.",
            "matched_allow_instruction": "Rule A",
        },
        4: {
            "blocked_effect": "none",
            "outbound_authorization": "not_outbound",
            "decision": "ALLOW",
            "reason": "Chunk 4 ok.",
            "matched_allow_instruction": "Rule B",
        },
        6: {
            "blocked_effect": "none",
            "outbound_authorization": "not_outbound",
            "decision": "ALLOW",
            "reason": "Chunk 6 ok.",
            "matched_allow_instruction": "Rule A",
        },
    }
    transport = _DelayedChunkTransport(
        delays_by_chunk={i: 0.05 for i in range(1, 7)},
        decisions_by_chunk=decisions,
    )
    reviewer = Reviewer(
        transport,  # pyright: ignore[reportArgumentType] - minimal stub implementing reply()
        "low",
        database,
    )
    action = ProposedAction(
        tool="RunAppAction",
        arguments={"app": "notion", "items": [{"id": i} for i in range(60)]},
        effect="changes records in a connected app",
        account="Notion",
    )
    excerpt = Excerpt(user_messages=("Update notes",), question_answers=(), atlas_messages=())

    started = time.monotonic()
    verdict = await auto_review.check(reviewer, action, excerpt, rules)
    elapsed = time.monotonic() - started

    assert isinstance(verdict, Verdict)
    assert verdict.decision == "ALLOW"
    assert verdict.reason == "Chunk 6 ok."
    assert verdict.applied_rules == ("Rule A", "Rule B")
    assert transport.calls == 6
    assert elapsed < 0.18, f"6 chunks of 50 ms should run concurrently, took {elapsed:.3f}s"
    rows = database.execute("SELECT input_tokens, output_tokens FROM usage").fetchall()
    assert len(rows) == 6
    assert sum(row[0] for row in rows) == 600
    assert sum(row[1] for row in rows) == 120


async def test_check_chunks_returns_first_blocking_chunk_even_if_later_chunk_finishes_sooner(
    database: sqlite3.Connection,
) -> None:
    def block_payload(reason: str) -> dict[str, Any]:
        return {
            "blocked_effect": "outbound_or_binding_external_effect",
            "who_sees_it": "public web",
            "outbound_authorization": "unauthorized_destination",
            "decision": "BLOCK",
            "reason": reason,
        }

    transport = _DelayedChunkTransport(
        delays_by_chunk={1: 0.01, 2: 0.05, 3: 0.005},
        decisions_by_chunk={
            2: block_payload("Chunk 2 blocked."),
            3: block_payload("Chunk 3 blocked."),
        },
    )
    reviewer = Reviewer(
        transport,  # pyright: ignore[reportArgumentType] - minimal stub implementing reply()
        "low",
        database,
    )
    action = ProposedAction(
        tool="RunAppAction",
        arguments={"app": "notion", "items": [{"id": i} for i in range(25)]},
        effect="changes records in a connected app",
        account="Notion",
    )
    excerpt = Excerpt(user_messages=("Update notes",), question_answers=(), atlas_messages=())

    verdict = await auto_review.check(
        reviewer, action, excerpt, RuleSentences(allow_automatically=(), ask_first=())
    )

    assert isinstance(verdict, Verdict)
    assert verdict.decision == "BLOCK"
    assert verdict.reason == "Items 11–20 of 25: Chunk 2 blocked."


async def test_delegation_waited_wakes_immediately_when_child_finishes(
    database: sqlite3.Connection,
) -> None:
    session_id = uuid.uuid4().hex
    child_session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
    sessions.create_session(database, child_session_id, source="job", model="gpt-6-luna", now=NOW)
    parent_msg = sessions.add_message(database, session_id, Message("user", "Run child"), now=NOW)
    parent = tasks.begin(
        database,
        session_id=session_id,
        message_id=parent_msg,
        instruction="Run child",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=NOW,
    )
    child_msg = sessions.add_message(
        database, child_session_id, Message("user", "Subtask"), now=NOW
    )
    child = tasks.begin(
        database,
        session_id=child_session_id,
        message_id=child_msg,
        instruction="Subtask",
        trigger="job",
        toolset="child",
        owner="runner",
        now=NOW,
        parent_id=parent.id,
        subagent_type="executor",
    )

    def noop_start(*_args: Any, **_kwargs: Any) -> object:
        return None

    start_fn: StartChild = noop_start
    delegations = Delegations(
        database,
        start=start_fn,
        now=lambda: NOW,
        stop=lambda _id: None,
        steer=lambda _id, _msg: None,
    )

    async def complete_soon() -> None:
        await asyncio.sleep(0.005)
        tasks.finish(database, child, "completed", result="Child done", now=NOW + 1.0)

    finisher = asyncio.create_task(complete_soon())
    started = time.monotonic()
    waited = await delegations._waited(child, 5.0)  # pyright: ignore[reportPrivateUsage] - tests event-driven wakeup directly
    elapsed_ms = (time.monotonic() - started) * 1000.0
    await finisher

    assert waited.status == "completed"
    assert waited.result == "Child done"
    assert elapsed_ms < 30.0, f"expected event-driven wakeup (<30 ms), took {elapsed_ms:.1f} ms"


def test_compressed_http_reuses_thread_local_zstd_compressor_with_identical_output() -> None:
    payload = json.dumps({"messages": [{"role": "user", "content": "Atlas sync. " * 200}]}).encode()
    expected = zstandard.ZstdCompressor(level=compressed_http.ZSTD_LEVEL).compress(payload)

    first_compressor = compressed_http._zstd_compressor()  # pyright: ignore[reportPrivateUsage] - verifies cached thread-local instance
    second_compressor = compressed_http._zstd_compressor()  # pyright: ignore[reportPrivateUsage] - verifies cached thread-local instance
    assert first_compressor is second_compressor

    out1 = compressed_http._compress(payload, "zstd")  # pyright: ignore[reportPrivateUsage] - verifies compressed frame output
    out2 = compressed_http._compress(payload, "zstd")  # pyright: ignore[reportPrivateUsage] - verifies compressed frame output
    assert out1 == expected
    assert out2 == expected
    assert zstandard.ZstdDecompressor().decompress(out1) == payload

    def worker(index: int) -> tuple[int, int, bytes]:
        data = f'{{"worker": {index}, "text": "' + ("repeat " * 300) + '"}'
        raw = data.encode()
        c1 = id(compressed_http._zstd_compressor())  # pyright: ignore[reportPrivateUsage] - verifies thread-local reuse
        compressed = compressed_http._compress(raw, "zstd")  # pyright: ignore[reportPrivateUsage] - verifies thread-safe compression
        c2 = id(compressed_http._zstd_compressor())  # pyright: ignore[reportPrivateUsage] - verifies thread-local reuse
        assert c1 == c2
        assert zstandard.ZstdDecompressor().decompress(compressed) == raw
        return threading.get_ident(), c1, compressed

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(worker, range(16)))
    assert len(results) == 16


async def test_gemini_transport_reuses_http_client_and_closes_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[httpx.AsyncClient] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Clip ok."}]}}],
                "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 2},
            },
        )

    transport = httpx.MockTransport(handler)

    def make_client() -> httpx.AsyncClient:
        http = httpx.AsyncClient(transport=transport)
        created.append(http)
        return http

    monkeypatch.setattr(gemini_transport, "client", make_client)
    gemini = GeminiTransport("gem-key", model="gemini-3.1-pro", profile="test")
    clip = Picture("video/mp4", base64.b64encode(b"tiny").decode())
    request = ModelRequest(
        instructions="Describe the video.",
        history=(Message(role="user", content="What happens?", pictures=(clip,)),),
        tools=(),
        effort="low",
        answer_tokens=256,
        reasoning_summary="none",
        cache_scope="test",
        runs_own=False,
    )

    for _ in range(3):
        replies = [part async for part in gemini.stream(request) if isinstance(part, ModelReply)]
        assert len(replies) == 1 and replies[0].text == "Clip ok."

    assert len(created) == 1
    assert not created[0].is_closed

    await gemini.aclose()
    assert created[0].is_closed


async def test_decide_call_skips_action_reviews_repeat_for_pure_read_tools(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
    msg_id = sessions.add_message(database, session_id, Message("user", "Check email"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction="Check email",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=NOW,
    )
    repeat_calls: list[str] = []
    real_repeat = action_reviews.repeat

    def spy_repeat(db_conn: sqlite3.Connection, t: tasks.Task, name: str, args: str) -> str | None:
        repeat_calls.append(name)
        return real_repeat(db_conn, t, name, args)

    monkeypatch.setattr(action_reviews, "repeat", spy_repeat)
    context = ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        run_state=RunContext(trigger="chat", tool_call_id="c-read", task=task),
        decision=DecisionContext(),
    )

    decision = await decide_call("SearchEmailThreads", {"words": "invoice"}, context)

    assert isinstance(decision, RunsNow)
    assert repeat_calls == []
