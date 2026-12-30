"""SSE framing and Responses API stream simulation for `FakeOpenAI`."""

import json
import time
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx2

from tests.fakes.holds import Hold, Quiet
from tests.fakes.schema_fit import misfit

type Json = dict[str, Any]


@dataclass(frozen=True)
class Reasoning:
    """A reasoning item; its encrypted content is returned only when the request includes it.

    With a `hold`, the stream waits there after the item starts and before it is done, as while
    the model is still reasoning.
    """

    encrypted_content: str
    hold: Hold | Quiet | None = None
    # The summary parts it streams, as OpenAI words them ("**Heading**\n\nWhat it weighs"), only
    # when the request asks for summaries.
    summary: tuple[str, ...] = ()
    # Kimi's: the summary is the reasoning itself, streamed whether asked for or not, and nothing
    # comes encrypted.
    plain: bool = False
    # DeepSeek's: the summary's texts stream as the reasoning's own text (reasoning_text content
    # parts), whether asked for or not, with no summary and nothing encrypted.
    as_text: bool = False


@dataclass(frozen=True)
class ToolCall:
    """A function call. A `str` arguments is sent verbatim, so a test can send malformed JSON; a
    callable is given the request it answers, so the call can name an id an earlier tool returned
    (`tests/api/open_item_cards.py`). `chunks` streams raw argument deltas (with optional Holds)
    instead of one delta event."""

    name: str
    arguments: Json | str | Callable[[Json], Json] = field(default_factory=dict[str, Any])
    call_id: str | None = None
    chunks: tuple[str | Hold, ...] = field(default=(), kw_only=True)


type Part = str | Json | Reasoning | ToolCall | Hold | Quiet


@dataclass(frozen=True)
class Usage:
    """Token counts reported for one reply, mapped one-to-one onto the API's usage object."""

    input_tokens: int = 100
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 20
    reasoning_tokens: int = 0

    def to_json(self) -> Json:
        return {
            "input_tokens": self.input_tokens,
            "input_tokens_details": {
                "cached_tokens": self.cached_tokens,
                "cache_write_tokens": self.cache_write_tokens,
            },
            "output_tokens": self.output_tokens,
            "output_tokens_details": {"reasoning_tokens": self.reasoning_tokens},
            "total_tokens": self.input_tokens + self.output_tokens,
        }


@dataclass(frozen=True)
class Reply:
    parts: tuple[Part, ...]
    usage: Usage
    # Closing the response waits here, after its last event: a connection slow to close.
    closing: Hold | None = None
    # Why OpenAI stopped the reply before finishing it (`max_output_tokens`): it ends with
    # response.incomplete, not response.completed.
    incomplete: str | None = None
    # The stream ends after its parts with neither: a connection dropped mid-reply.
    cut: bool = False
    # Sent as scripted though it breaks the request's strict schema, as a provider that doesn't
    # keep to strict mode can.
    off_schema: bool = False
    scripted_at: float = field(default_factory=time.monotonic)

    def holds(self) -> list[Hold]:
        """Every hold the reply's stream waits at."""
        holds = [part for part in self.parts if isinstance(part, Hold)]
        holds += [
            part.hold
            for part in self.parts
            if isinstance(part, Reasoning) and isinstance(part.hold, Hold)
        ]
        holds += [
            chunk
            for part in self.parts
            if isinstance(part, ToolCall)
            for chunk in part.chunks
            if isinstance(chunk, Hold)
        ]
        return holds + ([self.closing] if self.closing else [])


async def final_response(events: AsyncIterator[Json]) -> Json:
    async for event in events:
        if event.get("type") in ("response.completed", "response.incomplete"):
            return event["response"]
    raise AssertionError("a scripted reply always ends with response.completed")


class SseStream(httpx2.AsyncByteStream):
    def __init__(
        self, events: AsyncIterator[Json], closing: Hold | None, holder: str | None
    ) -> None:
        self._events = events
        self._closing = closing
        self._holder = holder

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for event in self._events:
            if "comment" in event:
                yield f": {event['comment']}\n\n".encode()
            else:
                yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode()

    async def aclose(self) -> None:
        if self._closing is not None:
            await self._closing.reach(session=self._holder)


@dataclass
class _OpenMessage:
    item: Json
    output_index: int
    text: str = ""

    def at(self) -> Json:
        return {"item_id": self.item["id"], "output_index": self.output_index, "content_index": 0}


class ResponseStream:
    def __init__(
        self,
        request: Json,
        reply: Reply,
        ids: Iterator[int],
        holder: str | None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._request = request
        self._holder = holder
        self._reply = reply
        self._ids = ids
        self._now = now
        self._id = self._new_id("resp")
        self._sequence = 0
        self._output: list[Json] = []
        self._message: _OpenMessage | None = None

    async def events(self) -> AsyncIterator[Json]:
        yield self._event("response.created", response=self._response("in_progress"))
        yield self._event("response.in_progress", response=self._response("in_progress"))
        for part in self._reply.parts:
            if isinstance(part, Hold):
                await part.reach(session=self._holder)
                continue
            if isinstance(part, Quiet):
                async for line in part.lines():
                    yield line
                continue
            if isinstance(part, Reasoning) and part.hold is not None:
                async for event in self._held_reasoning(part):
                    yield event
                continue
            if isinstance(part, ToolCall):
                for event in self._close_message():
                    yield event
                async for event in self._stream_call(part):
                    yield event
                continue
            rendered = (
                self._text(_as_text(part))
                if isinstance(part, str | dict)
                else [*self._close_message(), *self._reasoning(part)]
            )
            for event in rendered:
                yield event
        for event in self._close_message():
            yield event
        if self._reply.cut:
            return
        if self._reply.incomplete is not None:
            stopped = {
                **self._response("incomplete"),
                "incomplete_details": {"reason": self._reply.incomplete},
                "usage": self._reply.usage.to_json(),
            }
            yield self._event("response.incomplete", response=stopped)
            return
        completed = {**self._response("completed"), "usage": self._reply.usage.to_json()}
        yield self._event("response.completed", response=completed)

    def _text(self, delta: str) -> list[Json]:
        events: list[Json] = []
        if self._message is None:
            item: Json = {
                "id": self._new_id("msg"),
                "type": "message",
                "role": "assistant",
                "status": "in_progress",
                "content": [],
            }
            self._message = _OpenMessage(item, self._add(item))
            events += [
                self._item_event("response.output_item.added", self._message.output_index, item),
                self._event(
                    "response.content_part.added", **self._message.at(), part=_output_text("")
                ),
            ]
        self._message.text += delta
        at = self._message.at()
        return [*events, self._event("response.output_text.delta", **at, delta=delta, logprobs=[])]

    def _close_message(self) -> list[Json]:
        message, self._message = self._message, None
        if message is None:
            return []
        at, text = message.at(), message.text
        done = {**message.item, "status": "completed", "content": [_output_text(text)]}
        return [
            self._event("response.output_text.done", **at, text=text, logprobs=[]),
            self._event("response.content_part.done", **at, part=_output_text(text)),
            self._done(message.output_index, done),
        ]

    async def _held_reasoning(self, part: Reasoning) -> AsyncIterator[Json]:
        added, *middle, done = self._reasoning(part)
        for event in [*self._close_message(), added]:
            yield event
        if isinstance(part.hold, Quiet):
            async for line in part.hold.lines():
                yield line
        elif part.hold is not None:
            await part.hold.reach(session=self._holder)
        for event in (*middle, done):
            yield event

    def _reasoning(self, part: Reasoning) -> list[Json]:
        # The added event carries no encrypted content: only the done item is complete.
        item: Json = {"id": self._new_id("rs"), "type": "reasoning", "summary": []}
        index = self._add(item)
        included = "reasoning.encrypted_content" in self._request.get("include", [])
        if part.as_text:
            content = [{"type": "reasoning_text", "text": text} for text in part.summary]
            return [
                self._item_event("response.output_item.added", index, item),
                *(
                    e
                    for at, text in enumerate(part.summary)
                    for e in self._reasoning_text(index, item, at, text)
                ),
                self._done(index, {**item, "content": content, "encrypted_content": None}),
            ]
        encrypted = included and not part.plain
        asked = self._request.get("reasoning", {}).get("summary") not in (None, "none")
        texts = part.summary if asked or part.plain else ()
        done = {
            **item,
            "summary": [{"type": "summary_text", "text": text} for text in texts],
            "encrypted_content": part.encrypted_content if encrypted else None,
        }
        return [
            self._item_event("response.output_item.added", index, item),
            *(e for at, text in enumerate(texts) for e in self._summary(index, item, at, text)),
            self._done(index, done),
        ]

    def _reasoning_text(self, index: int, item: Json, at: int, text: str) -> list[Json]:
        where = {"item_id": item["id"], "output_index": index, "content_index": at}
        return [
            self._event("response.reasoning_text.delta", **where, delta=text),
            self._event("response.reasoning_text.done", **where, text=text),
        ]

    def _summary(self, index: int, item: Json, at: int, text: str) -> list[Json]:
        where = {"item_id": item["id"], "output_index": index, "summary_index": at}
        part = {"type": "summary_text", "text": text}
        return [
            self._event(
                "response.reasoning_summary_part.added", **where, part={**part, "text": ""}
            ),
            self._event("response.reasoning_summary_text.delta", **where, delta=text),
            self._event("response.reasoning_summary_text.done", **where, text=text),
            self._event("response.reasoning_summary_part.done", **where, part=part),
        ]

    async def _stream_call(self, part: ToolCall) -> AsyncIterator[Json]:
        if part.chunks:
            chunks: tuple[str | Hold, ...] = part.chunks
            arguments = "".join(chunk for chunk in chunks if isinstance(chunk, str))
        else:
            value = part.arguments(self._request) if callable(part.arguments) else part.arguments
            arguments = value if isinstance(value, str) else json.dumps(value)
            chunks = (arguments,)
        item: Json = {
            "id": self._new_id("fc"),
            "type": "function_call",
            "call_id": part.call_id or self._new_id("call"),
            "name": part.name,
            "arguments": "",
            "status": "in_progress",
        }
        index = self._add(item)
        at = {"item_id": item["id"], "output_index": index}
        yield self._item_event("response.output_item.added", index, item)
        for chunk in chunks:
            if isinstance(chunk, Hold):
                await chunk.reach(session=self._holder)
            else:
                yield self._event("response.function_call_arguments.delta", **at, delta=chunk)
        yield self._event("response.function_call_arguments.done", **at, arguments=arguments)
        yield self._done(index, {**item, "arguments": arguments, "status": "completed"})

    def _add(self, item: Json) -> int:
        self._output.append(item)
        return len(self._output) - 1

    def _done(self, index: int, item: Json) -> Json:
        self._output[index] = item
        return self._item_event("response.output_item.done", index, item)

    def _item_event(self, type_: str, index: int, item: Json) -> Json:
        return self._event(type_, output_index=index, item=item)

    def _event(self, type_: str, **fields: Any) -> Json:
        event = {"type": type_, "sequence_number": self._sequence, **fields}
        self._sequence += 1
        return event

    def _response(self, status: str) -> Json:
        request = self._request
        return {
            "id": self._id,
            "object": "response",
            "created_at": self._now(),
            "status": status,
            "model": request.get("model"),
            "output": list(self._output) if status == "completed" else [],
            "parallel_tool_calls": request.get("parallel_tool_calls", True),
            "tool_choice": request.get("tool_choice", "auto"),
            "tools": request.get("tools", []),
            "text": request.get("text", {"format": {"type": "text"}}),
            "usage": None,
        }

    def _new_id(self, prefix: str) -> str:
        return f"{prefix}_fake_{next(self._ids)}"


def _output_text(text: str) -> Json:
    return {"type": "output_text", "text": text, "annotations": [], "logprobs": []}


def _as_text(part: str | Json) -> str:
    return part if isinstance(part, str) else json.dumps(part)


def off_schema(request: Json, reply: Reply) -> str | None:
    wanted: Json = request.get("text", {}).get("format", {})
    if reply.off_schema or wanted.get("type") != "json_schema" or not wanted.get("strict"):
        return None
    text = "".join(_as_text(p) for p in reply.parts if isinstance(p, str | dict))
    try:
        value: object = json.loads(text)
    except json.JSONDecodeError:
        return f"The scripted reply isn't JSON, so it doesn't fit the request's schema: {text!r}"
    why = misfit(value, wanted["schema"], "the reply")
    return None if why is None else f"The scripted reply doesn't fit the request's schema: {why}"
