"""Scripted fake of the providers a user brings their own model key to (`atlas.model_providers`),
served to the real SDKs in-process as one httpx2 transport (`own_model.use_http`): each provider's
key check, which takes only the keys in `keys`, and the Messages API, streaming each scripted
reply as Anthropic's server-sent events. OpenAI's Responses API, for the user's own OpenAI key,
goes to `openai` (a `FakeOpenAI`) when one is given. A request with no tools is a side call (a
chat's title, a summary) and takes `side_reply`, never a scripted reply meant for a run.

    fake = FakeProviders(keys={"sk-ant-good-key"})
    fake.reply("Hel", "lo")                               # one text block, two deltas
    fake.reply(Thinking("Checking the calendar"), ToolUse("Calendar", {"day": "today"}))
    fake.fail(401)                                        # the next call refused
    fake.reply("Hel", StreamError("overloaded_error"))    # an error event after a 200 began
    fake.reply("Acme", Stopped("model_context_window_exceeded"))  # the reply's stop reason
    fake.requests                                        # each Messages request: (headers, body)
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx2

from tests.fakes.fake_openai import FakeOpenAI


@dataclass(frozen=True)
class Thinking:
    text: str
    signature: str = "sig-1"


@dataclass(frozen=True)
class ToolUse:
    name: str
    arguments: dict[str, Any]
    id: str = "toolu_1"


@dataclass(frozen=True)
class StreamError:
    """An `error` event mid-stream, as Anthropic sends one after answering 200."""

    kind: str


@dataclass(frozen=True)
class Stopped:
    """The reply's stop reason, in place of `end_turn` or `tool_use`."""

    reason: str


type Part = str | Thinking | ToolUse | StreamError | Stopped


@dataclass
class FakeProviders(httpx2.AsyncBaseTransport):
    keys: set[str] = field(default_factory=set[str])
    openai: FakeOpenAI | None = None
    requests: list[tuple[httpx2.Headers, dict[str, Any]]] = field(
        default_factory=list[tuple[httpx2.Headers, dict[str, Any]]]
    )
    checks: list[str] = field(default_factory=list[str])
    # Each Responses API call's address and headers, its body in `openai.requests`.
    responses: list[tuple[str, httpx2.Headers]] = field(
        default_factory=list[tuple[str, httpx2.Headers]]
    )
    # The hosts whose key check can't be reached, as a network down or a provider away.
    unreachable: set[str] = field(default_factory=set[str])
    side_reply: str = "Pilot outcome"
    # What a run's call takes when nothing is scripted (a fixture's model); None: a 400.
    fallback: tuple[Part, ...] | None = None
    _script: list[tuple[Any, ...] | int] = field(default_factory=list[tuple[Any, ...] | int])

    def reply(self, *parts: Part) -> None:
        self._script.append(parts)

    def fail(self, status: int) -> None:
        self._script.append(status)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if request.method == "GET":
            self.checks.append(f"{request.url.host}{path}")
            if request.url.host in self.unreachable:
                raise httpx2.ConnectError("scripted: unreachable", request=request)
            return httpx2.Response(200 if _key(request.headers) in self.keys else 401, json={})
        if path.endswith("/responses") and self.openai is not None:
            self.responses.append((f"{request.url.host}{path}", request.headers))
            return await self.openai.handle_async_request(request)
        body = json.loads(request.content)
        self.requests.append((request.headers, body))
        if _key(request.headers) not in self.keys:
            return _error(401, "invalid x-api-key")
        if "tools" not in body:
            scripted: tuple[Any, ...] | int = (self.side_reply,)
        elif not self._script:
            if self.fallback is None:
                return _error(400, "unscripted request")
            scripted = self.fallback
        else:
            scripted = self._script.pop(0)
        if isinstance(scripted, int):
            return _error(scripted, "scripted failure")
        events = "".join(_sse(event) for event in _events(body["model"], scripted))
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, content=events.encode()
        )


def _key(headers: httpx2.Headers) -> str:
    return headers.get("x-api-key") or headers.get("authorization", "").removeprefix("Bearer ")


def _error(status: int, message: str) -> httpx2.Response:
    return httpx2.Response(
        status, json={"type": "error", "error": {"type": "error", "message": message}}
    )


def _sse(event: dict[str, Any]) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


def _events(model: str, parts: tuple[Any, ...]) -> Iterator[dict[str, Any]]:
    yield {
        "type": "message_start",
        "message": {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 120, "output_tokens": 1, "cache_read_input_tokens": 80},
        },
    }
    index, open_text, used_tools, stop = 0, False, False, None
    for part in parts:
        if isinstance(part, StreamError):
            yield {"type": "error", "error": {"type": part.kind, "message": "scripted"}}
            return
        if isinstance(part, Stopped):
            stop = part.reason
            continue
        if isinstance(part, str):
            if not open_text:
                yield _start(index, {"type": "text", "text": ""})
                open_text = True
            yield _delta(index, {"type": "text_delta", "text": part})
            continue
        if open_text:
            yield {"type": "content_block_stop", "index": index}
            index, open_text = index + 1, False
        if isinstance(part, Thinking):
            yield _start(index, {"type": "thinking", "thinking": "", "signature": ""})
            yield _delta(index, {"type": "thinking_delta", "thinking": part.text})
            yield _delta(index, {"type": "signature_delta", "signature": part.signature})
        else:
            used_tools = True
            yield _start(index, {"type": "tool_use", "id": part.id, "name": part.name, "input": {}})
            yield _delta(
                index, {"type": "input_json_delta", "partial_json": json.dumps(part.arguments)}
            )
        yield {"type": "content_block_stop", "index": index}
        index += 1
    if open_text:
        yield {"type": "content_block_stop", "index": index}
    yield {
        "type": "message_delta",
        "delta": {
            "stop_reason": stop or ("tool_use" if used_tools else "end_turn"),
            "stop_sequence": None,
        },
        "usage": {"output_tokens": 42},
    }
    yield {"type": "message_stop"}


def _start(index: int, block: dict[str, Any]) -> dict[str, Any]:
    return {"type": "content_block_start", "index": index, "content_block": block}


def _delta(index: int, delta: dict[str, Any]) -> dict[str, Any]:
    return {"type": "content_block_delta", "index": index, "delta": delta}
