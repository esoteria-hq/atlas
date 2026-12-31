"""Scripted fake of the providers a user brings their own model key to (`atlas.model_providers`),
served to the real SDKs in-process as one httpx2 transport (`own_model.use_http`): each provider's
key check, which takes only the keys in `keys`, and the Messages API, streaming each scripted
reply as Anthropic's server-sent events, and Gemini's `streamGenerateContent`, streaming it as
Gemini's chunks (its key check and a refused key answer 400 `API_KEY_INVALID`, as Google's do).
OpenAI's Responses API, for the user's own OpenAI key, goes to `openai` (a `FakeOpenAI`) when one
is given. A request with no tools is a side call (a chat's title, a summary) and takes
`side_reply`, never a scripted reply meant for a run. Each provider's model list answers as its
API reference documents one (`provider_model_lists.LISTS`), and Save's small call to try a model
(`model_tries`) is answered on its own, refused for a model in `missing`, `toolless` or
`unthinking` as that provider refuses one, never taking a reply scripted for a run.

    fake = FakeProviders(keys={"sk-ant-good-key"})
    fake.reply("Hel", "lo")                               # one text block, two deltas
    fake.reply(Thinking("Checking the calendar"), ToolUse("Calendar", {"day": "today"}))
    fake.reply(ToolUse("SendToUser", chunks=('{"content": "Hel', hold, 'lo"}')))
    fake.fail(401)                                        # the next call refused
    fake.reply("Hel", StreamError("overloaded_error"))    # an error event after a 200 began
    fake.reply("Acme", Stopped("model_context_window_exceeded"))  # the reply's stop reason
    fake.fail(Quota("day"))                               # Gemini's free tier used up today
    fake.busy.add("AIza-a-key")                           # every call on it: Google's 503
    fake.side_reply = HIGH_DEMAND                         # every side call refused so
    fake.requests                                        # each Messages request: (headers, body)
    fake.missing.add("gpt-6-lunar")                       # no such model for any key
    fake.toolless.add("deepseek-flash")                   # a model that takes no tools
    fake.unthinking.add("gpt-4o")                         # refuses a chat's reasoning settings
    fake.tries                                           # each model tried: "<host> <model>"
"""

import gzip
import json
from collections.abc import AsyncIterator, Collection, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal, cast

import httpx2
import zstandard

from atlas.harness.model_tries import TRY_TOOL
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.holds import Hold
from tests.fakes.provider_model_lists import (
    LISTS,
    no_such_model,
    refuses_thinking,
    takes_no_tools,
)

EAGER = "eager_input_streaming"


@dataclass(frozen=True)
class Thinking:
    text: str
    signature: str = "sig-1"


@dataclass(frozen=True)
class ToolUse:
    """A tool call. `chunks` writes its input as raw pieces of JSON, with Holds between them, as
    Anthropic does for a tool with `eager_input_streaming`; for any other tool it holds the input
    back until all of it is written. `closed=False` leaves the call's block open."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict[str, Any])
    id: str = "toolu_1"
    chunks: tuple[str | Hold, ...] = ()
    closed: bool = True

    def written(self, *, eager: bool) -> tuple[str | Hold, ...]:
        if not self.chunks:
            return (json.dumps(self.arguments),)
        if eager:
            return self.chunks
        holds = [chunk for chunk in self.chunks if isinstance(chunk, Hold)]
        return (*holds, "".join(chunk for chunk in self.chunks if isinstance(chunk, str)))


@dataclass(frozen=True)
class StreamError:
    """An `error` event mid-stream, as Anthropic sends one after answering 200."""

    kind: str


@dataclass(frozen=True)
class Stopped:
    """The reply's stop reason, in place of `end_turn` or `tool_use`."""

    reason: str


type Part = str | Thinking | ToolUse | StreamError | Stopped


@dataclass(frozen=True)
class GoogleError:
    """An error as Google answers one: its HTTP status, its status code and its words."""

    status: int
    code: str
    message: str

    def answer(self) -> httpx2.Response:
        return _google_error(self.status, self.code, self.message)


@dataclass(frozen=True)
class Quota:
    """Gemini's 429 for a free tier's quota used up: its requests a day, or a minute; or, for a
    model the free tier doesn't include ("none"), every free-tier quota at once, each with no
    `quotaValue` (probed on gemini-4-carbon: "limit: 0"). Google names the quota in a
    QuotaFailure and the wait in a RetryInfo, a daily one's included."""

    per: Literal["day", "minute", "none"]
    retry_delay: str = "31s"

    def answer(self) -> httpx2.Response:
        violations: list[dict[str, Any]]
        if self.per == "none":
            violations = [
                {"quotaId": f"Generate{what}PerModelPer{span}-FreeTier"}
                for what in ("ContentInputTokens", "Requests")
                for span in ("Minute", "Day")
            ]
        else:
            quota = "PerDay" if self.per == "day" else "PerMinute"
            violations = [
                {
                    "quotaMetric": (
                        "generativelanguage.googleapis.com/generate_content_free_tier_requests"
                    ),
                    "quotaId": f"GenerateRequests{quota}PerProjectPerModel-FreeTier",
                    "quotaValue": "20",
                }
            ]
        return _google_error(
            429,
            "RESOURCE_EXHAUSTED",
            "You exceeded your current quota, please check your plan and billing details.",
            None,
            {"@type": f"{_RPC}.QuotaFailure", "violations": violations},
            {"@type": f"{_RPC}.RetryInfo", "retryDelay": self.retry_delay},
        )


# A scripted failure answered as Google's own.
type Refusal = GoogleError | Quota

# Google's 503 for a model too busy to answer (gemini-3.8-flash, for half an hour).
HIGH_DEMAND = GoogleError(
    503,
    "UNAVAILABLE",
    "This model is currently experiencing high demand. Spikes in demand are usually temporary."
    " Please try again later.",
)

GOOGLE = "generativelanguage.googleapis.com"
# What Google answers, with a 400, for a key it doesn't take.
KEY_NOT_VALID = "API key not valid. Please pass a valid API key."
_RPC = "type.googleapis.com/google.rpc"


@dataclass
class FakeProviders(httpx2.AsyncBaseTransport):
    keys: set[str] = field(default_factory=set[str])
    openai: FakeOpenAI | None = None
    requests: list[tuple[httpx2.Headers, dict[str, Any]]] = field(
        default_factory=list[tuple[httpx2.Headers, dict[str, Any]]]
    )
    checks: list[str] = field(default_factory=list[str])
    # Every address asked, its query included, as the provider's logs would keep it.
    addresses: list[str] = field(default_factory=list[str])
    # Each Responses API call's address and headers, its body in `openai.requests`.
    responses: list[tuple[str, httpx2.Headers]] = field(
        default_factory=list[tuple[str, httpx2.Headers]]
    )
    # The hosts whose key check can't be reached, as a network down or a provider away.
    unreachable: set[str] = field(default_factory=set[str])
    side_reply: "str | Refusal" = "Pilot outcome"
    # The keys the provider takes whose every model call it answers as too busy (HIGH_DEMAND).
    busy: set[str] = field(default_factory=set[str])
    # What a run's call takes when nothing is scripted (a fixture's model); None: a 400.
    fallback: tuple[Part, ...] | None = None
    # Each provider's model list, by its host and path.
    lists: dict[str, dict[str, Any]] = field(default_factory=lambda: dict(LISTS))
    # Models no provider has, and models that take no tools.
    missing: set[str] = field(default_factory=set[str])
    toolless: set[str] = field(default_factory=set[str])
    # Models that refuse a call asking for reasoning effort or thinking, as a chat's calls do.
    unthinking: set[str] = field(default_factory=set[str])
    # Whether it refuses a call with a tool that asks for `eager_input_streaming`.
    refuses_eager: bool = False
    # What the provider answers a try of a model for another reason, by the model.
    refusals: dict[str, httpx2.Response] = field(default_factory=dict[str, httpx2.Response])
    tries: list[str] = field(default_factory=list[str])
    _script: list[tuple[Any, ...] | int | Refusal] = field(
        default_factory=list[tuple[Any, ...] | int | Refusal]
    )

    def reply(self, *parts: Part) -> None:
        self._script.append(parts)

    def fail(self, status: "int | Refusal") -> None:
        self._script.append(status)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        self.addresses.append(str(request.url))
        if request.method == "GET":
            self.checks.append(f"{request.url.host}{path}")
            if request.url.host in self.unreachable:
                raise httpx2.ConnectError("scripted: unreachable", request=request)
            endpoint = f"{request.url.host}{path}"
            if endpoint == "openrouter.ai/api/v1/models":
                return httpx2.Response(200, json=self.lists.get(endpoint, {}))
            if _key(request.headers) in self.keys | self.busy:
                return httpx2.Response(200, json=self.lists.get(endpoint, {}))
            if request.url.host == GOOGLE:
                return _google_error(400, "INVALID_ARGUMENT", KEY_NOT_VALID, "API_KEY_INVALID")
            return httpx2.Response(401, json={})
        raw = _decoded(request, await request.aread())
        if _a_try(raw):
            return self._tried(request, raw)
        if path.endswith("/responses") and self.openai is not None:
            self.responses.append((f"{request.url.host}{path}", request.headers))
            return await self.openai.handle_async_request(request)
        body = json.loads(raw)
        self.requests.append((request.headers, body))
        google = request.url.host == GOOGLE
        if _key(request.headers) in self.busy:
            return HIGH_DEMAND.answer() if google else _error(503, "overloaded")
        if _key(request.headers) not in self.keys:
            if google:
                return _google_error(400, "INVALID_ARGUMENT", KEY_NOT_VALID, "API_KEY_INVALID")
            return _error(401, "invalid x-api-key")
        if self.refuses_eager and any(EAGER in tool for tool in body.get("tools", [])):
            return _error(400, f"tools.0.custom.{EAGER}: Extra inputs are not permitted")
        if "tools" not in body:
            side = self.side_reply
            scripted: tuple[Any, ...] | int | Refusal = (side,) if isinstance(side, str) else side
        elif not self._script:
            if self.fallback is None:
                return _error(400, "unscripted request")
            scripted = self.fallback
        else:
            scripted = self._script.pop(0)
        if isinstance(scripted, GoogleError | Quota):
            return scripted.answer()
        if isinstance(scripted, int):
            if google:
                return _google_error(scripted, "UNAVAILABLE", "scripted failure")
            return _error(scripted, "scripted failure")
        if google:
            chunks = "".join(f"data: {json.dumps(chunk)}\r\n\r\n" for chunk in _chunks(scripted))
            return httpx2.Response(
                200, headers={"content-type": "text/event-stream"}, content=chunks.encode()
            )
        eager = {tool["name"] for tool in body.get("tools", []) if tool.get(EAGER)}
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_streamed(_events(body["model"], scripted, eager)),
        )

    def _tried(self, request: httpx2.Request, raw: bytes) -> httpx2.Response:
        host, path = request.url.host, request.url.path
        body = json.loads(raw)
        model = body.get("model") or path.rsplit("/", 1)[-1].removesuffix(":generateContent")
        self.tries.append(f"{host} {model}")
        if _key(request.headers) not in self.keys:
            return _error(401, "invalid x-api-key")
        if model in self.missing:
            return no_such_model(host, model)
        if model in self.toolless:
            return takes_no_tools(host, model)
        if model in self.refusals:
            return self.refusals[model]
        if model in self.unthinking and _thinks(body):
            return refuses_thinking(host)
        call = {"word": "ready"}
        if host == GOOGLE:
            said = {"functionCall": {"name": TRY_TOOL, "args": call}}
            return httpx2.Response(
                200, json={"candidates": [{"content": {"role": "model", "parts": [said]}}]}
            )
        if path.endswith("/responses"):
            item = {
                "type": "function_call",
                "call_id": "call_1",
                "name": TRY_TOOL,
                "arguments": json.dumps(call),
            }
            return httpx2.Response(
                200, json={"id": "resp_1", "status": "completed", "output": [item]}
            )
        used = {"type": "tool_use", "id": "toolu_1", "name": TRY_TOOL, "input": call}
        return httpx2.Response(
            200, json={"type": "message", "content": [used], "stop_reason": "tool_use"}
        )


def _decoded(request: httpx2.Request, raw: bytes) -> bytes:
    encoding = request.headers.get("content-encoding", "").strip().lower()
    if encoding == "zstd":
        with zstandard.ZstdDecompressor().stream_reader(raw) as reader:
            return reader.read()
    if encoding == "gzip":
        return gzip.decompress(raw)
    return raw


def _a_try(content: bytes) -> bool:
    """Whether the request is Save's small call to try a model, by the one tool it offers."""
    try:
        body = json.loads(content)
    except ValueError:
        return False
    if not isinstance(body, dict):
        return False
    tools = cast("list[dict[str, Any]]", cast("dict[str, Any]", body).get("tools") or [])
    names = [
        one.get("name")
        for each in tools
        for one in cast("list[dict[str, Any]]", each.get("functionDeclarations") or [each])
    ]
    return names == [TRY_TOOL]


def _thinks(body: dict[str, Any]) -> bool:
    """Whether the call asks for reasoning effort or thinking, in any provider's words."""
    generation = cast("dict[str, Any]", body.get("generationConfig") or {})
    return bool({"reasoning", "output_config", "thinking"} & body.keys()) or (
        "thinkingConfig" in generation
    )


def _key(headers: httpx2.Headers) -> str:
    return (
        headers.get("x-api-key")
        or headers.get("x-goog-api-key")
        or headers.get("authorization", "").removeprefix("Bearer ")
    )


def _google_error(
    status: int, code: str, message: str, reason: str | None = None, *details: dict[str, Any]
) -> httpx2.Response:
    """An error as Google's APIs answer one (google.rpc.Status), with its ErrorInfo's reason."""
    info = [{"@type": f"{_RPC}.ErrorInfo", "reason": reason}] if reason else []
    error = {"code": status, "message": message, "status": code, "details": [*info, *details]}
    return httpx2.Response(status, json={"error": error})


def _error(status: int, message: str) -> httpx2.Response:
    return httpx2.Response(
        status, json={"type": "error", "error": {"type": "error", "message": message}}
    )


def _sse(event: dict[str, Any]) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"


async def _streamed(events: Iterator[dict[str, Any] | Hold]) -> AsyncIterator[bytes]:
    for event in events:
        if isinstance(event, Hold):
            await event.reach()
        else:
            yield _sse(event).encode()


def _events(
    model: str, parts: tuple[Any, ...], eager: Collection[str]
) -> Iterator[dict[str, Any] | Hold]:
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
            for chunk in part.written(eager=part.name in eager):
                if isinstance(chunk, Hold):
                    yield chunk
                else:
                    yield _delta(index, {"type": "input_json_delta", "partial_json": chunk})
            if not part.closed:
                index += 1
                continue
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


def _chunks(parts: tuple[Any, ...]) -> Iterator[dict[str, Any]]:
    """`parts` as Gemini streams them, one part a chunk: a thought as a `thought` part, a call
    whole, the signature on the first call of the reply or, with none, on an empty last part."""
    signed, finish = False, "STOP"
    for part in parts:
        match part:
            case Thinking(text=text):
                yield _candidate({"text": text, "thought": True})
            case ToolUse():
                call: dict[str, Any] = {"name": part.name, "args": part.arguments}
                said: dict[str, Any] = {
                    "functionCall": {"id": part.id, **call} if part.id else call
                }
                if not signed:
                    said["thoughtSignature"], signed = f"sig-{part.id or part.name}", True
                yield _candidate(said)
            case Stopped(reason=reason):
                finish = reason
            case str():
                yield _candidate({"text": part})
            case _:
                pass
    last = _candidate({"text": ""} if signed else {"text": "", "thoughtSignature": "sig-text"})
    last["candidates"][0]["finishReason"] = finish
    last["usageMetadata"] = {
        "promptTokenCount": 120,
        "cachedContentTokenCount": 80,
        "candidatesTokenCount": 30,
        "thoughtsTokenCount": 12,
        "totalTokenCount": 162,
    }
    yield last


def _candidate(part: dict[str, Any]) -> dict[str, Any]:
    return {"candidates": [{"content": {"role": "model", "parts": [part]}, "index": 0}]}
