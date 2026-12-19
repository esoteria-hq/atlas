"""Regression tests proving O(1) SQLite queries and O(N) text/thought accumulation on
streaming hot paths while preserving supersession semantics and byte-for-byte identical replies."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest
from openai.types.responses import (
    Response,
    ResponseCompletedEvent,
    ResponseOutputMessage,
    ResponseOutputText,
    ResponseReasoningSummaryPartDoneEvent,
    ResponseTextDeltaEvent,
    ResponseUsage,
)
from openai.types.responses.response_reasoning_summary_part_done_event import Part as SummaryPart
from openai.types.responses.response_usage import InputTokensDetails, OutputTokensDetails

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.call_so_far import SoFar
from atlas.harness.events import (
    MessageComplete,
    MessageDelta,
    MessageSentDelta,
    RunEvent,
    Thinking,
)
from atlas.harness.generate_content_transport import GenerateContentTransport
from atlas.harness.messages_transport import MessagesTransport
from atlas.harness.openai_stream_events import ModelReply, StreamAccumulator, TextDelta
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.harness.pricing import Price
from atlas.harness.status_lines import (
    StatusLineDirector,
    StatusLineRuntime,
    StatusUpdate,
)
from atlas.one_off_tasks import OneOffTasks
from atlas.store import sessions, tasks, waits
from atlas.store.db import connect
from atlas.store.sessions import Message, ToolCall

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)


class _NoopTimer:
    def cancel(self) -> None:
        pass


class _NoopStatusTransport:
    model = "gpt-5.4"

    async def reply(self, request: ModelRequest) -> ModelReply:
        del request
        raise AssertionError("side-call transport should not run during scripted stream")


async def _noop_aclose() -> None:
    pass


class _ScriptedResponsesStream:
    response = SimpleNamespace(stream=None)
    _iterator = SimpleNamespace(aclose=_noop_aclose)

    def __init__(self, events: list[object], on_step: Any = None) -> None:
        self._events = events
        self._on_step = on_step
        self._index = 0

    async def __aenter__(self) -> _ScriptedResponsesStream:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        pass

    async def close(self) -> None:
        pass

    def __aiter__(self) -> _ScriptedResponsesStream:
        return self

    async def __anext__(self) -> object:
        if self._index >= len(self._events):
            raise StopAsyncIteration
        if self._on_step is not None:
            self._on_step(self._index)
        event = self._events[self._index]
        self._index += 1
        return event


class _ScriptedOpenAI:
    api_key = "sk-test-stream-hotpath"

    def __init__(self, events: list[object], on_step: Any = None) -> None:
        self._events = events
        self._on_step = on_step
        self.responses = SimpleNamespace(create=self._create)

    async def _create(self, **_kwargs: object) -> _ScriptedResponsesStream:
        return _ScriptedResponsesStream(self._events, self._on_step)


def _model_config() -> LanguageModelConfig:
    return LanguageModelConfig(
        model="gpt-6-luna",
        effort=Efforts(
            run="medium",
            compression_summary="low",
            memory_upkeep="low",
            title="none",
            rolodex="low",
            vision="low",
        ),
        compress_at_tokens=250_000,
    )


def _text_stream_events(count: int, *, include_thinking: bool = False) -> list[object]:
    chunks = [f"tok{i:04d} " for i in range(count)]
    events: list[object] = []
    seq = 0
    for i, chunk in enumerate(chunks):
        if include_thinking and i % 10 == 0:
            events.append(
                ResponseReasoningSummaryPartDoneEvent(
                    type="response.reasoning_summary_part.done",
                    item_id="rs_1",
                    output_index=0,
                    part=SummaryPart(type="summary_text", text=f"Thought step {i}"),
                    sequence_number=seq,
                    summary_index=i // 10,
                )
            )
            seq += 1
        events.append(
            ResponseTextDeltaEvent(
                type="response.output_text.delta",
                content_index=0,
                delta=chunk,
                item_id="msg_1",
                logprobs=[],
                output_index=1,
                sequence_number=seq,
            )
        )
        seq += 1
    full_text = "".join(chunks)
    completed = Response(
        id="resp_1",
        created_at=NOW.timestamp(),
        model="gpt-6-luna",
        object="response",
        output=[
            ResponseOutputMessage(
                id="msg_1",
                type="message",
                role="assistant",
                status="completed",
                content=[ResponseOutputText(type="output_text", text=full_text, annotations=[])],
            )
        ],
        parallel_tool_calls=False,
        status="completed",
        tool_choice="auto",
        tools=[],
        usage=ResponseUsage(
            input_tokens=100,
            input_tokens_details=InputTokensDetails(cached_tokens=0, cache_write_tokens=0),
            output_tokens=count,
            output_tokens_details=OutputTokensDetails(reasoning_tokens=0),
            total_tokens=100 + count,
        ),
    )
    events.append(
        ResponseCompletedEvent(type="response.completed", response=completed, sequence_number=seq)
    )
    return events


def _begin_task(
    database: sqlite3.Connection,
    *,
    session_id: str,
    instruction: str,
    owner: str,
    parent_id: str | None = None,
    trigger: str = "chat",
    toolset: str = "chat",
    description: str = "",
) -> tasks.Task:
    if sessions.find_session(database, session_id) is None:
        sessions.create_session(
            database, session_id, source="chat", model="gpt-6-luna", now=NOW.timestamp()
        )
    msg_id = sessions.add_message(
        database, session_id, Message("user", instruction), now=NOW.timestamp()
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction=instruction,
        trigger=trigger,
        toolset=toolset,
        owner=owner,
        now=NOW.timestamp(),
        parent_id=parent_id,
        description=description,
    )


async def test_streaming_1000_deltas_uses_o1_sqlite_queries_in_agent_and_status_lines() -> None:
    stream_events = _text_stream_events(1000, include_thinking=True)
    last_event_index = len(stream_events) - 1
    with closing(connect()) as db:
        mid_stream_queries: list[str] = []

        def _toggle_trace(index: int) -> None:
            if index == 2:
                db.set_trace_callback(mid_stream_queries.append)
            elif index == last_event_index:
                db.set_trace_callback(None)

        fake_client = _ScriptedOpenAI(stream_events, on_step=_toggle_trace)
        agent = Agent(
            db,
            fake_client,  # pyright: ignore[reportArgumentType] - minimal scripted OpenAI client
            language_model=_model_config(),
            profile="dana",
            clock=lambda: NOW,
        )
        root = _begin_task(db, session_id="s-root", instruction="Root research", owner=agent.owner)
        mid = _begin_task(
            db,
            session_id="s-mid",
            instruction="Middle helper",
            owner=agent.owner,
            parent_id=root.id,
            toolset="child",
            description="Middle helper",
        )
        db.execute(
            "UPDATE tasks SET status='waiting', wait_reason=? WHERE id=?",
            (waits.CHILDREN, root.id),
        )
        run = agent.run(
            "s-leaf",
            "Inspect contract",
            trigger="chat",
            toolset="child",
            parent_id=mid.id,
            description="Leaf helper",
        )

        try:
            emitted = [ev async for ev in run.events]
        finally:
            db.set_trace_callback(None)
            await agent.aclose()

        deltas = [ev.text for ev in emitted if isinstance(ev, MessageDelta)]
        assert len(deltas) == 1000
        assert isinstance(emitted[-1], MessageComplete) and emitted[-1].status == "complete"
        task_selects = [q for q in mid_stream_queries if "FROM tasks WHERE id=" in q]
        assert len(task_selects) <= 2, (
            f"expected O(1) task lookups mid-stream, got {len(task_selects)}"
        )


async def test_status_lines_observe_stream_uses_o1_sqlite_queries_for_depth3_subagent() -> None:
    with closing(connect()) as db:
        statuses: list[StatusUpdate] = []
        one_offs = OneOffTasks()
        director = StatusLineDirector(
            db,
            _NoopStatusTransport(),
            StatusLineRuntime(
                effort="none",
                clock=lambda: NOW,
                on_status=lambda _sid, upd: statuses.append(upd),
                one_offs=one_offs,
                schedule=lambda _delay, _cb: _NoopTimer(),
            ),
        )
        root = _begin_task(db, session_id="s-root", instruction="Root", owner="owner-1")
        mid = _begin_task(
            db,
            session_id="s-mid",
            instruction="Mid",
            owner="owner-1",
            parent_id=root.id,
            toolset="child",
            description="Mid",
        )
        leaf = _begin_task(
            db,
            session_id="s-leaf",
            instruction="Leaf",
            owner="owner-1",
            parent_id=mid.id,
            toolset="child",
            description="Leaf",
        )
        db.execute(
            "UPDATE tasks SET status='waiting', wait_reason=? WHERE id=?",
            (waits.CHILDREN, root.id),
        )

        events: list[RunEvent] = [
            Thinking(f"Thought step {i}")
            if i % 5 == 0
            else MessageSentDelta("c1", f"s{i}")
            if i % 7 == 0
            else MessageDelta(f"d{i}")
            for i in range(1000)
        ]

        async def _source() -> AsyncIterator[RunEvent]:
            for ev in events:
                yield ev
            yield MessageComplete("complete", "Done.")

        queries: list[str] = []
        db.set_trace_callback(queries.append)
        try:
            seen = [ev async for ev in director.observe_stream(leaf, _source())]
        finally:
            db.set_trace_callback(None)
            director.close()
            await one_offs.aclose()

        assert len(seen) == 1001
        task_selects = [q for q in queries if "FROM tasks WHERE id=" in q]
        assert len(task_selects) < 15, f"expected O(1) chat_root lookups, got {len(task_selects)}"


@pytest.mark.parametrize("via_second_connection", [False, True])
async def test_agent_catches_mid_stream_supersession_immediately(
    via_second_connection: bool,
) -> None:
    stream_events = _text_stream_events(12)
    task_id_box: list[str] = []

    with closing(connect()) as db:

        def _supersede_at_step(index: int) -> None:
            if index != 3 or not task_id_box:
                return
            if via_second_connection:
                with closing(connect()) as other:
                    tasks.correct(
                        other, task_id_box[0], "New direction", now=NOW.timestamp() + 1, batch=1
                    )
            else:
                db.execute("UPDATE tasks SET epoch = epoch + 1 WHERE id = ?", (task_id_box[0],))

        fake_client = _ScriptedOpenAI(stream_events, on_step=_supersede_at_step)
        agent = Agent(
            db,
            fake_client,  # pyright: ignore[reportArgumentType] - minimal scripted OpenAI client
            language_model=_model_config(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("s-super", "Run task", trigger="job", toolset="proactive")
        current = tasks.current(db, "s-super")
        assert current is not None
        task_id_box.append(current.id)

        try:
            emitted = [ev async for ev in run.events]
        finally:
            await agent.aclose()

        deltas = [ev.text for ev in emitted if isinstance(ev, MessageDelta)]
        assert deltas == ["tok0000 ", "tok0001 ", "tok0002 "]
        assert isinstance(emitted[-1], MessageComplete)
        assert emitted[-1].status == "interrupted"


async def test_agent_catches_already_superseded_task_before_first_delta() -> None:
    stream_events = _text_stream_events(5)
    fake_client = _ScriptedOpenAI(stream_events)
    with closing(connect()) as db:
        agent = Agent(
            db,
            fake_client,  # pyright: ignore[reportArgumentType] - minimal scripted OpenAI client
            language_model=_model_config(),
            profile="dana",
            clock=lambda: NOW,
        )
        run = agent.run("s-pre", "Run task", trigger="job", toolset="proactive")
        current = tasks.current(db, "s-pre")
        assert current is not None
        db.execute("UPDATE tasks SET owner = 'other-owner' WHERE id = ?", (current.id,))

        try:
            emitted = [ev async for ev in run.events]
        finally:
            await agent.aclose()

        assert [ev for ev in emitted if isinstance(ev, MessageDelta)] == []
        assert isinstance(emitted[-1], MessageComplete) and emitted[-1].status == "interrupted"


class _ScriptedAnthropicStream:
    def __init__(self, events: list[Any], final_msg: Any) -> None:
        self._events = events
        self._final_msg = final_msg
        self._index = 0

    async def __aenter__(self) -> _ScriptedAnthropicStream:
        self._index = 0
        return self

    async def __aexit__(self, *_exc: object) -> None:
        pass

    def __aiter__(self) -> _ScriptedAnthropicStream:
        return self

    async def __anext__(self) -> Any:
        if self._index >= len(self._events):
            raise StopAsyncIteration
        ev = self._events[self._index]
        self._index += 1
        return ev

    async def get_final_message(self) -> Any:
        return self._final_msg


async def test_messages_transport_stream_accumulation_matches_expected_reply() -> None:
    text_chunks = [f"chunk-{i:04d} " for i in range(1500)]

    def _dump_thinking(**_kw: object) -> dict[str, str]:
        return {"type": "thinking", "thinking": "Planning reply", "signature": "sig-1"}

    events: list[Any] = [
        SimpleNamespace(
            type="content_block_start", index=0, content_block=SimpleNamespace(type="thinking")
        ),
        SimpleNamespace(
            type="content_block_stop",
            index=0,
            content_block=SimpleNamespace(
                type="thinking",
                thinking="Planning reply",
                signature="sig-1",
                model_dump=_dump_thinking,
            ),
        ),
        *(SimpleNamespace(type="text", text=chunk) for chunk in text_chunks),
        SimpleNamespace(
            type="content_block_start",
            index=1,
            content_block=SimpleNamespace(type="tool_use", id="toolu_1", name="Read"),
        ),
        SimpleNamespace(
            type="content_block_stop",
            index=1,
            content_block=SimpleNamespace(
                type="tool_use", id="toolu_1", name="Read", input={"path": "a.txt"}
            ),
        ),
    ]
    final_msg = SimpleNamespace(
        stop_reason="end_turn",
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=200,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
        ),
    )

    def _open_stream(**_kw: object) -> _ScriptedAnthropicStream:
        return _ScriptedAnthropicStream(events, final_msg)

    client = SimpleNamespace(messages=SimpleNamespace(stream=_open_stream))
    shape = OpenAITransport(None, model="gpt-6-luna", profile="dana")
    price = Price(
        input=Decimal("3.0"),
        cached=Decimal("0.3"),
        output=Decimal("15.0"),
        long_context_above=200_000,
        long_context_input=Decimal("6.0"),
        long_context_output=Decimal("22.5"),
        cache_write=Decimal("3.75"),
    )
    transport = MessagesTransport(
        client,  # pyright: ignore[reportArgumentType] - minimal scripted stream client
        model="claude-sonnet-4-6",
        shape=shape,
        price=price,
        budget=200_000,
        database=None,
        name="Anthropic",
        clock=lambda: NOW,
    )
    request = ModelRequest(
        "Help the user.",
        [Message("user", "Write output.")],
        "medium",
        4000,
        cache_scope="perf-test",
        runs_own=True,
    )

    reply = await transport.reply(request)

    assert reply.text == "".join(text_chunks)
    assert reply.reasoning_items == [
        {"type": "thinking", "thinking": "Planning reply", "signature": "sig-1"}
    ]
    assert reply.tool_calls == [ToolCall("toolu_1", "Read", '{"path":"a.txt"}')]
    assert reply.usage == price.bill(
        input_tokens=100,
        cached_tokens=0,
        cache_write_tokens=0,
        output_tokens=200,
        reasoning_tokens=0,
    )


async def test_generate_content_transport_accumulates_thoughts_and_text_identically() -> None:
    thought_chunks = [f"thought-{i:04d} " for i in range(1000)]
    text_chunks = [f"word-{i:04d} " for i in range(1000)]
    sse_payloads: list[dict[str, Any]] = [
        {"candidates": [{"content": {"parts": [{"thought": True, "text": chunk}]}}]}
        for chunk in thought_chunks
    ]
    sse_payloads.extend(
        {"candidates": [{"content": {"parts": [{"text": chunk}]}}]} for chunk in text_chunks
    )
    sse_payloads.append(
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "functionCall": {"id": "fc_1", "name": "Read", "args": {"a": 1}},
                                "thoughtSignature": "sig-fc-1",
                            }
                        ]
                    },
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 50,
                "candidatesTokenCount": 25,
                "thoughtsTokenCount": 10,
            },
        }
    )
    body = "".join(f"data: {json.dumps(item)}\n\n" for item in sse_payloads).encode("utf-8")

    def _handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body)

    shape = OpenAITransport(None, model="gpt-6-luna", profile="dana")
    price = Price(
        input=Decimal("1.0"),
        cached=Decimal("0.1"),
        output=Decimal("5.0"),
        long_context_above=200_000,
        long_context_input=Decimal("2.0"),
        long_context_output=Decimal("10.0"),
        cache_write=Decimal("0.0"),
    )
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(_handler)) as http:
        transport = GenerateContentTransport(
            http,
            key="AIzaSy-test",
            base_url="https://generativelanguage.googleapis.com/v1beta",
            shape=shape,
            model="gemini-2.5-pro",
            price=price,
            budget=200_000,
            database=None,
            name="Gemini",
            clock=lambda: NOW,
        )
        request = ModelRequest(
            "Help the user.",
            [Message("user", "Write output.")],
            "medium",
            4000,
            cache_scope="perf-test",
            runs_own=True,
            reasoning_summary="auto",
        )
        parts = [part async for part in transport.stream(request)]

    reply = parts[-1]
    assert isinstance(reply, ModelReply)
    assert reply.text == "".join(text_chunks)
    assert reply.tool_calls == [ToolCall("fc_1", "Read", '{"a":1}')]
    assert reply.reasoning_items == [
        {"type": "thought_signature", "call_id": "fc_1", "signature": "sig-fc-1"}
    ]
    assert [getattr(p, "text", None) for p in parts if type(p).__name__ == "ReasoningThought"] == [
        "".join(thought_chunks)
    ]


def test_so_far_and_stream_accumulator_preserve_text_and_streamed_contract() -> None:
    so_far = SoFar("gpt-6-luna", text="prefix:")
    chunks = [f"p{i}" for i in range(1000)]
    for chunk in chunks:
        so_far.add(TextDelta(chunk))
    expected = "prefix:" + "".join(chunks)
    assert so_far.text == expected
    assert so_far.kept().content == expected
    so_far.text = "replaced"
    assert so_far.text == "replaced"
    so_far.add(TextDelta("!"))
    assert so_far.text == "replaced!"

    acc = StreamAccumulator(ModelReply("gpt-6-luna", text=""), "OpenAI")
    for i, chunk in enumerate(chunks):
        part = acc.step(
            ResponseTextDeltaEvent(
                type="response.output_text.delta",
                content_index=0,
                delta=chunk,
                item_id="msg_1",
                logprobs=[],
                output_index=0,
                sequence_number=i,
            )
        )
        assert part == TextDelta(chunk)
    assert acc.streamed == "".join(chunks)
    assert acc.streamed == "".join(chunks)
