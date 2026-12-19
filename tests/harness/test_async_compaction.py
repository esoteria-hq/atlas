"""Early compaction: a summary begun at 70% of the limit, written from the run's own request so the
provider's cache serves it, and applied when ready without a wait at the limit."""

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from atlas.harness.async_compaction import AsyncCompactor
from atlas.harness.compression import Compressor
from atlas.harness.compression_text import SUMMARIZER_INSTRUCTIONS
from atlas.harness.openai_transport import (
    ContextOverflow,
    ModelReply,
    ModelRequest,
    OpenAITransport,
)
from atlas.store.db import connect
from atlas.store.frozen_prompts import freeze_system_prompt
from atlas.store.sessions import Message, active_history, add_message, create_session

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
CHECKPOINT = "## Active task\nFinish the renewal.\n\n## Decisions\nKeep the discount."


class _Transport:
    """Answers each summary call with a checkpoint, once `gate` is set when one is given."""

    model = "gpt-6-luna"

    def __init__(self, gate: asyncio.Event | None = None) -> None:
        self.requests: list[ModelRequest] = []
        self.gate = gate
        self.overflow = False

    def usable_tokens(self, _answer: int, _reasoning: int) -> int:
        return 1_000_000

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        if self.overflow and request.instructions != SUMMARIZER_INSTRUCTIONS:
            raise ContextOverflow("too large")
        if self.gate is not None:
            await self.gate.wait()
        return ModelReply(self.model, CHECKPOINT)


def _compressor(
    connection: sqlite3.Connection, transport: _Transport, threshold: int
) -> Compressor:
    return Compressor(
        connection,
        cast(OpenAITransport, transport),
        threshold_tokens=threshold,
        effort="high",
        clock=lambda: NOW,
        rebuild_prompt=lambda _sid: "rebuilt prompt",
    )


def _session(
    connection: sqlite3.Connection, session_id: str = "s1", *, frozen: bool = True
) -> list[int]:
    """Three exchanges of 400 characters each, the last user message beginning the tail."""
    create_session(connection, session_id, source="chat", model="gpt-6-luna", now=NOW.timestamp())
    if frozen:
        freeze_system_prompt(connection, session_id, "frozen system prompt")
    ids = [
        add_message(connection, session_id, Message(role, f"{role} {n} " + "x" * 392), now=n)
        for n in range(3)
        for role in ("user", "assistant")
    ]
    return ids


def _tokens(connection: sqlite3.Connection, session_id: str) -> int:
    # What the next request is estimated at, as the plan of an overflowed session records it.
    plan = _compressor(connection, _Transport(), 1_000_000).plan(session_id, overflowed=True)
    assert plan is not None
    return plan.input_tokens


@pytest.fixture
def connection(isolated_home: Path) -> Iterator[sqlite3.Connection]:
    del isolated_home
    with closing(connect()) as opened:
        yield opened


async def _settled(compactor: AsyncCompactor, compressor: Compressor, session_id: str):
    for _ in range(100):
        if (done := compactor.consume_ready(compressor, session_id)) is not None:
            return done
        await asyncio.sleep(0)
    raise AssertionError("the early summary never finished")


def test_plan_early_is_due_from_70_percent_up_to_the_limit(connection: sqlite3.Connection) -> None:
    _session(connection)
    estimated = _tokens(connection, "s1")
    for threshold, due in (
        (estimated * 2, False),  # 50%
        (int(estimated / 0.69), False),  # just under 70%
        (int(estimated / 0.75), True),
        (estimated + 1, True),  # just under the limit
        (estimated, False),  # at the limit `plan` takes over
        (estimated - 100, False),
    ):
        compressor = _compressor(connection, _Transport(), threshold)
        early = compressor.plan_early("s1")
        assert (early is not None) == due, threshold
        if early is not None:
            assert early.trigger == "early"
            assert early.limit == threshold
            assert early.input_tokens == estimated
            assert early.revision is not None
        assert (compressor.plan("s1") is not None) == (threshold <= estimated)


async def test_summary_reuses_the_runs_prefix_and_asks_last(connection: sqlite3.Connection) -> None:
    ids = _session(connection)
    transport = _Transport()
    compressor = _compressor(connection, transport, 10_000)
    plan = compressor.plan("s1", overflowed=True)
    assert plan is not None

    prepared = await compressor.prepare("s1", plan)

    assert prepared is not None and prepared.reply.text == CHECKPOINT
    [request] = transport.requests
    assert request.instructions == "frozen system prompt"
    assert request.cache_scope == "s1"
    assert not request.calls_allowed
    *prefix, asked = request.history
    assert prefix == [stored.message for stored in plan.compacted]
    assert asked.role == "user"
    assert f"message {ids[-3]}" in asked.content
    assert "## Active task" in asked.content
    assert "[source message_id=" in asked.content


async def test_summary_falls_back_without_a_frozen_prompt_or_room(
    connection: sqlite3.Connection,
) -> None:
    _session(connection, "bare", frozen=False)
    _session(connection, "big")
    for session_id, overflow, calls in (("bare", False, 1), ("big", True, 2)):
        transport = _Transport()
        transport.overflow = overflow
        compressor = _compressor(connection, transport, 10_000)
        plan = compressor.plan(session_id, overflowed=True)
        assert plan is not None
        prepared = await compressor.prepare(session_id, plan)
        assert prepared is not None and prepared.reply.text == CHECKPOINT
        assert len(transport.requests) == calls
        last = transport.requests[-1]
        assert last.instructions == SUMMARIZER_INSTRUCTIONS
        assert last.cache_scope == "compression_summary"


async def test_ready_summary_applies_and_keeps_messages_added_meanwhile(
    connection: sqlite3.Connection,
) -> None:
    ids = _session(connection)
    gate = asyncio.Event()
    transport = _Transport(gate)
    compressor = _compressor(connection, transport, _tokens(connection, "s1") + 100)
    early = AsyncCompactor()
    try:
        assert early.maybe_start(compressor, "s1", None) is True
        assert early.maybe_start(compressor, "s1", None) is False  # one at a time
        assert early.consume_ready(compressor, "s1") is None  # still being written
        assert early.running

        later = [
            add_message(connection, "s1", Message("user", "Also cap it at 5%."), now=10),
            add_message(connection, "s1", Message("assistant", "Capped."), now=11),
        ]
        gate.set()
        compaction = await _settled(early, compressor, "s1")
    finally:
        await early.aclose()

    assert compaction.instructions == "rebuilt prompt"
    assert compaction.compacted_through == ids[-3]
    history = active_history(connection, "s1")
    assert history[0].message.summary and CHECKPOINT in history[0].message.content
    assert [stored.id for stored in history[1:]] == [*ids[-2:], *later]
    assert [stored.message.content for stored in history[-2:]] == [
        "Also cap it at 5%.",
        "Capped.",
    ]
    assert len(transport.requests) == 1
    assert not early.running


async def test_a_summary_going_at_the_limit_is_awaited_not_asked_again(
    connection: sqlite3.Connection,
) -> None:
    ids = _session(connection)
    gate = asyncio.Event()
    transport = _Transport(gate)
    compressor = _compressor(connection, transport, _tokens(connection, "s1") + 100)
    early = AsyncCompactor()
    try:
        assert early.maybe_start(compressor, "s1", None)
        waiting = asyncio.ensure_future(early.await_or_cancel(compressor, "s1"))
        await asyncio.sleep(0)
        assert not waiting.done()
        gate.set()
        compaction = await waiting
    finally:
        await early.aclose()

    assert compaction is not None and compaction.compacted_through == ids[-3]
    assert len(transport.requests) == 1


async def test_a_failed_summary_is_left_to_the_limit_and_not_tried_again(
    connection: sqlite3.Connection,
) -> None:
    _session(connection)
    transport = _Transport()

    async def broken(_request: ModelRequest) -> ModelReply:
        raise RuntimeError("provider down")

    transport.reply = broken  # pyright: ignore[reportAttributeAccessIssue] - swaps reply on test double
    compressor = _compressor(connection, transport, _tokens(connection, "s1") + 100)
    early = AsyncCompactor()
    assert early.maybe_start(compressor, "s1", None)
    assert await early.await_or_cancel(compressor, "s1") is None
    assert not early.running
    assert early.maybe_start(compressor, "s1", None) is False
    assert len(active_history(connection, "s1")) == 6


async def test_aclose_cancels_a_summary_going_and_leaks_no_task(
    connection: sqlite3.Connection,
) -> None:
    _session(connection)
    transport = _Transport(asyncio.Event())  # never set
    compressor = _compressor(connection, transport, _tokens(connection, "s1") + 100)
    early = AsyncCompactor()
    assert early.maybe_start(compressor, "s1", None)
    await asyncio.sleep(0)
    assert len(transport.requests) == 1

    await early.aclose()

    assert not early.running
    assert not [
        task for task in asyncio.all_tasks() if task.get_name().startswith("early compaction")
    ]
    assert len(active_history(connection, "s1")) == 6
