"""Red-first tests for Round-2 Group 4 harness P1s (P1.22, P1.23, P1.24)."""

import asyncio
import sqlite3
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import anthropic
import httpx2
import pytest

from atlas import config
from atlas.harness import (
    claude_once,
    claude_turns,
    codex_once,
    codex_program,
    codex_turns,
    generate_content_transport,
    messages_transport,
)
from atlas.harness import loop as harness_loop
from atlas.harness.compression import CompressionPlan, Compressor
from atlas.harness.model_errors import ModelError, ModelTooSlow
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.harness.own_model import NOTHING
from atlas.store.db import connect
from atlas.store.sessions import Message, StoredMessage, add_message, create_session
from tests.fakes.clock import MovableClock

NOW = 1_794_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _req() -> ModelRequest:
    return ModelRequest(
        instructions="Be helpful",
        history=[Message("user", "Hello")],
        effort="low",
        answer_tokens=256,
        cache_scope="test",
        runs_own=True,
    )


def _shape() -> OpenAITransport:
    return OpenAITransport(None, model=config.language_model().model, profile="test")


def test_p1_22_messages_transport_rejects_truncated_sse_stream_without_stop_reason() -> None:
    sse = (
        'event: message_start\ndata: {"type":"message_start","message":{"id":"m1","type":"message",'
        '"role":"assistant","model":"claude-sonnet-4-6","content":[],"stop_reason":null,'
        '"stop_sequence":null,"usage":{"input_tokens":5,"output_tokens":1}}}\n\n'
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"text","text":""}}\n\n'
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
        '"delta":{"type":"text_delta","text":"Half a reply"}}\n\n'
    )

    def truncated(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=sse.encode(),
        )

    async def run() -> None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(truncated)) as http:
            client = anthropic.AsyncAnthropic(api_key="sk-ant-test-1234567890", http_client=http)
            transport = messages_transport.MessagesTransport(
                client,
                shape=_shape(),
                model="claude-sonnet-4-6",
                name="Anthropic",
                price=NOTHING,
                budget=200_000,
                database=None,
                clock=MovableClock(datetime.fromtimestamp(NOW, tz=UTC)),
            )
            with pytest.raises(ModelError) as exc_info:
                _ = [part async for part in transport.stream(_req())]
            assert exc_info.value.retryable is True

    asyncio.run(run())


def test_p1_22_generate_content_transport_rejects_truncated_and_malformed_sse() -> None:
    truncated_sse = (
        'data: {"candidates":[{"content":{"role":"model","parts":[{"text":"Half"}]}}]}\n\n'
    )
    malformed_sse = "data: {not-valid-json\n\n"

    async def check(body: str) -> None:
        def respond(_request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=body.encode(),
            )

        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as http:
            transport = generate_content_transport.GenerateContentTransport(
                http,
                key="gm-test-key-1234567890",
                base_url="https://generativelanguage.googleapis.com/v1beta",
                shape=_shape(),
                model="gemini-3.1-pro",
                name="Google",
                price=NOTHING,
                budget=200_000,
                database=None,
                clock=MovableClock(datetime.fromtimestamp(NOW, tz=UTC)),
            )
            with pytest.raises(ModelError) as exc_info:
                _ = [part async for part in transport.stream(_req())]
            assert exc_info.value.retryable is True

    asyncio.run(check(truncated_sse))
    asyncio.run(check(malformed_sse))


def test_p1_23_claude_and_codex_once_enforce_first_token_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fast_policy = config.execution_policy().model_copy(
        update={
            "model_first_token_seconds": 0.05,
            "model_idle_seconds": 0.05,
        }
    )

    def fake_policy() -> config.ExecutionPolicy:
        return fast_policy

    monkeypatch.setattr(config, "execution_policy", fake_policy)

    class _HangingClaude:
        async def query(self, _prompt: str) -> None:
            return None

        async def receive_response(self) -> AsyncIterator[Any]:
            await asyncio.sleep(0.3)
            yield None

    @asynccontextmanager
    async def fake_open_claude(_opts: Any) -> AsyncIterator[_HangingClaude]:
        yield _HangingClaude()

    monkeypatch.setattr(claude_turns, "open_session", fake_open_claude)
    with pytest.raises(ModelTooSlow):
        asyncio.run(
            claude_once.reply(
                _req(),
                {"instructions": "hi", "input": []},
                Path("/usr/bin/claude"),
                "program",
            )
        )

    class _HangingCodexConn:
        async def request(self, _method: str, _params: Any) -> dict[str, Any]:
            return {"turn": {"id": "t1"}}

        async def next(self) -> dict[str, Any] | None:
            await asyncio.sleep(0.3)
            return None

    class _OpenedCodex:
        account = "chatgpt"
        plan = "pro"
        version = "0.172.0"
        connection = _HangingCodexConn()

    @asynccontextmanager
    async def fake_open_codex(*_args: Any, **_kwargs: Any) -> AsyncIterator[_OpenedCodex]:
        yield _OpenedCodex()

    async def fake_start_thread(*_args: Any, **_kwargs: Any) -> tuple[str, str]:
        return ("th-1", "gpt-5.4")

    monkeypatch.setattr(codex_program, "opened", fake_open_codex)
    monkeypatch.setattr(codex_program, "start_thread", fake_start_thread)
    with pytest.raises(ModelTooSlow):
        asyncio.run(
            codex_once.reply(
                _req(),
                {"instructions": "hi", "input": []},
                Path("/usr/bin/codex"),
                "program",
            )
        )


def test_p1_23_claude_and_codex_turns_apply_timeouts_in_stream_readers() -> None:
    claude_src = Path(claude_turns.__file__).read_text()
    codex_src = Path(codex_turns.__file__).read_text()
    assert "asyncio.timeout" in claude_src
    assert "asyncio.timeout" in codex_src


def test_p1_24_compaction_prune_uses_effective_capacity_and_avoids_unmatched_compacting(
    database: sqlite3.Connection,
) -> None:
    create_session(database, "sess-1", source="chat", model="small-model", now=NOW)
    m1_id = add_message(
        database,
        "sess-1",
        Message("tool", "x" * 20_000, tool_call_id="c1", tool_name="ReadEmail"),
        now=NOW,
    )
    _ = add_message(database, "sess-1", Message("user", "recent"), now=NOW + 1)
    compacted_msg = StoredMessage(
        id=m1_id,
        message=Message("tool", "x" * 20_000, tool_call_id="c1", tool_name="ReadEmail"),
    )

    class _SmallTransport:
        def usable_tokens(self, _answer: int, _reasoning: int) -> int:
            return 100_000

    compressor = Compressor(
        database,
        cast(OpenAITransport, _SmallTransport()),
        threshold_tokens=600_000,
        effort="low",
        rebuild_prompt=lambda _sid: "prompt",
        clock=MovableClock(datetime.fromtimestamp(NOW + 10, tz=UTC)),
    )
    plan = CompressionPlan(
        previous_summary=None,
        compacted=[compacted_msg],
        trigger="threshold",
        input_tokens=180_000,
    )
    assert hasattr(plan, "limit"), "CompressionPlan must carry effective limit"
    limited_plan = replace(plan, limit=100_000)  # pyright: ignore[reportCallIssue] - tested field added by fix
    assert (
        compressor._pruned_instead("sess-1", limited_plan) is False  # pyright: ignore[reportPrivateUsage] - tests prune threshold bug
    )

    class _PruneOnlyCompressor:
        def try_prune(self, _sid: str, _plan: CompressionPlan) -> bool:
            return True

        async def compress(self, _sid: str, _plan: CompressionPlan) -> None:
            return None

    fake_run = cast(
        Any,
        type("_Run", (), {"compressor": _PruneOnlyCompressor(), "session_id": "sess-1"})(),
    )

    async def collect() -> list[Any]:
        return [
            ev
            async for ev in harness_loop._compress(fake_run, plan)  # pyright: ignore[reportPrivateUsage] - tests Compacting event symmetry
        ]

    events = asyncio.run(collect())
    assert events == [], f"Expected no unmatched Compacting() event when pruned, got {events}"
