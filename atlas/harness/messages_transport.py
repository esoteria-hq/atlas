"""The Messages API's transport, for a user's own Anthropic or OpenRouter key
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md)."""

import asyncio
import json
import logging
import sqlite3
import time
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Collection
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, cast

import anthropic

from atlas import config
from atlas.config import Effort
from atlas.harness.fast_side_calls import reasoning_headroom
from atlas.harness.model_call_limits import Heard, Limits
from atlas.harness.model_errors import (
    ContextOverflow,
    InputTooLarge,
    ModelError,
    ModelNotSetUp,
    ModelTooSlow,
    OutputLimitReached,
    plainly,
)
from atlas.harness.openai_transport import (
    REASONING_HEADROOM_TOKENS,
    CallTraced,
    ModelReply,
    ModelRequest,
    ReasoningDone,
    ReasoningStarted,
    ReasoningThought,
    StreamPart,
    TextDelta,
    ToolCallArgsDelta,
    ToolCallDone,
    ToolCallStart,
)
from atlas.harness.pricing import Price
from atlas.harness.request_size import input_tokens
from atlas.harness.responses_errors import (
    EffortMode,
    EffortRefused,
    effective_effort,
    next_effort_mode,
    refuses_effort,
)
from atlas.model_providers import OPENROUTER_NO_TRAINING_PROVIDER
from atlas.store import allowances, traces
from atlas.store.sessions import JsonObject, ToolCall
from atlas.store.usage import Usage
from atlas.tools.registry import SEND_TO_USER

logger = logging.getLogger(__name__)

_EFFORTS: dict[Effort, str] = {
    "none": "low",
    "minimal": "low",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "xhigh": "xhigh",
    "max": "max",
    "ultra": "max",
}
_THINKING = ("thinking", "redacted_thinking")
_OUTPUT_LIMITS = ("max_tokens", "model_context_window_exceeded")
# Anthropic's error types, which OpenRouter sends too, as HTTP statuses.
_STREAM_ERRORS = {
    "invalid_request_error": 400,
    "authentication_error": 401,
    "permission_error": 403,
    "not_found_error": 404,
    "request_too_large": 413,
    "rate_limit_error": 429,
    "api_error": 500,
    "overloaded_error": 529,
}
_TOO_LONG = "prompt is too long"
# platform.claude.com/docs/en/agents-and-tools/tool-use/fine-grained-tool-streaming, read
# 2026-12-25: without it Anthropic holds each value of a tool's input back until it is all written.
_EAGER = "eager_input_streaming"
_CUT_OFF = "Atlas's reply was cut off before it finished."
_DECLINED = "The model declined to answer this. Try asking another way."


def messages_request(
    body: dict[str, Any],
    *,
    effort: Effort | None,
    summaries: bool,
    failed_calls: Collection[str] = (),
    openrouter: bool = False,
) -> dict[str, Any]:
    """The Messages API request saying what the Responses API body `body` says: its instructions
    as the system prompt, its input as alternating turns (developer notes as the user's, each
    turn's tool results first), its tools, its JSON format and effort, with the prompt cached."""
    turns = _turns(cast(list[JsonObject], body["input"]), failed_calls)
    if openrouter and turns:
        _mark_last_block_ephemeral(turns)
    request: dict[str, Any] = {
        "model": body["model"],
        "max_tokens": body["max_output_tokens"],
        "system": [
            {"type": "text", "text": body["instructions"], "cache_control": {"type": "ephemeral"}}
        ],
        "messages": turns,
        "cache_control": {"type": "ephemeral"},
    }
    output_config: dict[str, Any] = {}
    if effort is not None and effort != "none":
        output_config["effort"] = _EFFORTS[effort]
    tools = body.get("tools")
    if isinstance(tools, list) and tools:
        request["tools"] = [
            {
                "name": tool["name"],
                "description": tool.get("description") or "",
                "input_schema": tool["parameters"],
            }
            for tool in cast(list[JsonObject], tools)
        ]
        if body.get("tool_choice") == "none":
            request["tool_choice"] = {"type": "none"}
    match body.get("text"):
        case {"format": {"schema": schema}}:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        case _:
            pass
    if output_config:
        request["output_config"] = output_config
    if effort is not None and effort != "none":
        request["thinking"] = (
            {"type": "adaptive", "display": "summarized"} if summaries else {"type": "adaptive"}
        )
    if isinstance(user := body.get("user"), str):
        request["metadata"] = {"user_id": user}
    if openrouter:
        request["provider"] = dict(OPENROUTER_NO_TRAINING_PROVIDER)
    return request


def _failed_calls(request: ModelRequest) -> frozenset[str]:
    return frozenset(
        message.tool_call_id
        for message in request.history
        if message.role == "tool" and message.tool_call_id and message.display_metadata.ok is False
    )


def _turns(items: list[JsonObject], failed_calls: Collection[str] = ()) -> list[JsonObject]:
    blocks = [block for item in items for block in _blocks(item, failed_calls)]
    turns: list[JsonObject] = []
    for role, block in blocks:
        if turns and turns[-1]["role"] == role:
            cast(list[JsonObject], turns[-1]["content"]).append(block)
        else:
            turns.append({"role": role, "content": [block]})
    for turn in turns:
        if turn["role"] == "user":
            content = cast(list[JsonObject], turn["content"])
            turn["content"] = sorted(content, key=lambda block: block["type"] != "tool_result")
    if turns and turns[0]["role"] != "user":
        turns.insert(0, {"role": "user", "content": [{"type": "text", "text": "(continued)"}]})
    return turns


def _mark_last_block_ephemeral(turns: list[JsonObject]) -> None:
    content = turns[-1].get("content")
    if isinstance(content, list) and content and isinstance(content[-1], dict):
        content[-1] = {**content[-1], "cache_control": {"type": "ephemeral"}}


def _blocks(item: JsonObject, failed_calls: Collection[str] = ()) -> list[tuple[str, JsonObject]]:
    match item:
        case {"type": "message", "role": "assistant", "content": str() as text} if text:
            return [("assistant", {"type": "text", "text": text})]
        case {"type": "message", "role": "developer", "content": str() as text} if text:
            return [("user", {"type": "text", "text": f"[Atlas] {text}"})]
        case {"type": "message", "role": "user", "content": str() as text} if text:
            return [("user", {"type": "text", "text": text})]
        case {"type": "message", "role": "user", "content": list()}:
            given = cast(list[object], item["content"])
            return [("user", block) for part in given if (block := _part(part)) is not None]
        case {"type": "function_call", "call_id": str() as call_id, "name": str() as name}:
            return [("assistant", _tool_use(call_id, name, str(item.get("arguments") or "")))]
        case {"type": "function_call_output", "call_id": str() as call_id}:
            result: JsonObject = {
                "type": "tool_result",
                "tool_use_id": call_id,
                "content": item["output"],
            }
            if call_id in failed_calls:
                result["is_error"] = True
            return [("user", result)]
        # The Messages API wants a tool turn's thinking blocks back unchanged, to the same model.
        case {"type": str() as kind} if kind in _THINKING:
            return [("assistant", item)]
        case _:
            return []


def _part(part: object) -> JsonObject | None:
    match part:
        case {"type": "input_text", "text": str() as text} if text:
            return {"type": "text", "text": text}
        case {"type": "input_image", "image_url": str() as url} if url.startswith("data:"):
            media, _, data = url.removeprefix("data:").partition(";base64,")
            return {
                "type": "image",
                "source": {"type": "base64", "media_type": media, "data": data},
            }
        case _:
            return None


def _tool_use(call_id: str, name: str, arguments: str) -> JsonObject:
    try:
        given: object = json.loads(arguments) if arguments else {}
    except json.JSONDecodeError:
        given = {}
    return {
        "type": "tool_use",
        "id": call_id,
        "name": name,
        "input": cast(JsonObject, given) if isinstance(given, dict) else {},
    }


@dataclass(frozen=True)
class MessagesRelay:
    """Where a coding job's call through the model relay's Messages API door goes: the user's own
    Anthropic or OpenRouter key's client and model, at their calls' price (nothing to Esoteria)."""

    client: anthropic.AsyncAnthropic
    model: str
    price: Price


class MessagesTransport:
    """Calls one model through the Messages API with the user's key, sending the whole history
    each time, as the Responses API's transport does."""

    reports_events = True

    def __init__(
        self,
        client: anthropic.AsyncAnthropic,
        *,
        shape: Any,
        model: str,
        price: Price,
        budget: int,
        database: sqlite3.Connection | None,
        name: str,
        clock: Callable[[], datetime],
        openrouter: bool = False,
    ) -> None:
        """`shape` is a Responses API transport of the same model, which writes the body this
        one says again; `name` is the provider as the logs name it; `clock` stamps what a call
        costs."""
        self.model = model
        self._client = client
        self._shape = shape
        self._price = price
        self._budget = budget
        self._database = database
        self._name = name
        self._clock = clock
        self._openrouter = openrouter
        self._effort_mode: EffortMode = "full"
        self._eager_send = not openrouter

    def usable_tokens(self, answer_tokens: int, reasoning_tokens: int) -> int:
        return self._budget - answer_tokens - reasoning_tokens

    def compaction_cap(self) -> int | None:
        """Upper bound on compaction threshold when backed by a local model server; else None."""
        cap = getattr(self._shape, "compaction_cap", None)
        return cast(int | None, cap()) if callable(cap) else None

    def relayed(self) -> "MessagesRelay":
        """Where a coding job's calls through the model relay's Messages API door go."""
        return MessagesRelay(self._client, self.model, self._price)

    def estimated_cost(self, request: ModelRequest, tokens: int | None = None) -> float:
        return self._shape.estimated_cost(request, tokens)

    async def reply(self, request: ModelRequest) -> ModelReply:
        reply: ModelReply | None = None
        async for part in self.stream(request):
            if isinstance(part, ModelReply):
                reply = part
        assert reply is not None, "the transport ends every stream with its reply"
        return reply

    async def stream(
        self, request: ModelRequest, *, heard: Heard = None
    ) -> AsyncGenerator[StreamPart]:
        """As `OpenAITransport.stream`: text deltas, reasoning and function calls in order, then one
        ModelReply. Raises ModelError; ModelNotSetUp when the provider refuses the key or the
        account has no credit; ContextOverflow before any delta for a request too large."""
        while True:
            try:
                async for part in self._stream(request, heard):
                    yield part
                return
            except EffortRefused as refused:
                fallback = next_effort_mode(self._effort_mode, request.effort)
                if fallback is None:
                    raise
                logger.warning(
                    "%s refused effort for %s; falling back to %s: %s",
                    self._name,
                    self.model,
                    fallback,
                    refused,
                )
                self._effort_mode = fallback
            except _EagerRefused:
                logger.warning("%s refused %s for %s", self._name, _EAGER, self.model)
                self._eager_send = False

    def _sent(self, request: ModelRequest, effort: Effort | None, *, eager: bool) -> dict[str, Any]:
        """The request as Anthropic reads it; `eager` asks for a SendToUser's words as the model
        writes them."""
        sent = messages_request(
            self._shape.responses_body(request),
            effort=effort,
            summaries=request.reasoning_summary != "none",
            failed_calls=_failed_calls(request),
        )
        if self._openrouter and sent["messages"]:
            _mark_last_block_ephemeral(cast(list[JsonObject], sent["messages"]))
        tools = cast(list[JsonObject], sent.get("tools", []))
        for tool in tools if eager else []:
            if tool["name"] == SEND_TO_USER:
                tool[_EAGER] = True
        return sent

    async def _stream(self, request: ModelRequest, heard: Heard) -> AsyncGenerator[StreamPart]:
        chosen_effort = effective_effort(request.effort, self._effort_mode)
        eager = self._eager_send
        sent = self._sent(request, chosen_effort, eager=eager)
        policy = config.execution_policy()
        limits = Limits.of(policy, quiet_thinking=True)
        tokens = input_tokens(request)
        headroom = reasoning_headroom(chosen_effort or "none", REASONING_HEADROOM_TOKENS)
        if tokens > self.usable_tokens(request.answer_tokens, headroom):
            raise InputTooLarge(_TOO_LONG_FOR_USER)
        reservation = allowances.reserve(
            0.0, profile=allowances.of_profile(self._database, self._clock)
        )
        traced = traces.begin(
            self._database,
            sent,
            model=self.model,
            now=time.time(),  # noqa: TID251 - a Trace's times are the real clock's, as the Responses transport's
            runs_own=request.runs_own,
        )
        accumulated = _ReplyAccumulator(self.model)
        usage = Usage()
        failure: tuple[int | None, str | None, str] | None = None
        first_token: float | None = None
        ending: traces.CallStatus = "cut"
        try:
            if traced is not None:
                yield CallTraced(traced.id)
            open_calls: dict[int, _OpenCall] = {}
            extra_body = (
                {"provider": dict(OPENROUTER_NO_TRAINING_PROVIDER)} if self._openrouter else None
            )
            stream_kwargs: dict[str, Any] = (
                {**sent, "extra_body": extra_body} if extra_body is not None else sent
            )
            async with self._client.messages.stream(**stream_kwargs) as events:
                async for event in _watched(events, limits, heard):
                    if first_token is None:
                        first_token = time.time()  # noqa: TID251 - measures how long a real call took
                    for part in _parts(event, open_calls, eager=eager):
                        accumulated.add(part)
                        yield part
                try:
                    final = await events.get_final_message()
                except RuntimeError as error:
                    failure = (None, "incomplete", f"{self._name} ended before answering")
                    raise ModelError(plainly(None), retryable=True) from error
            # An eager call can end unfinished; it may run only once the model stopped to call it.
            stopped_to_call = final.stop_reason == "tool_use" and not open_calls
            unmade = eager and not stopped_to_call and (open_calls or accumulated.tool_calls)
            if (ended := _ended_early(final.stop_reason, unmade=bool(unmade))) is not None:
                code, how, error = ended
                failure = (None, code, f"{self._name} {how}")
                raise error
            usage = self._usage(final.usage)
            reply, ending = (
                accumulated.reply(usage=usage, call_id=traced.id if traced else None),
                "answered",
            )
            allowances.settle(reservation, usage.cost_usd)
            yield reply
        except TimeoutError as error:
            failure = (None, "stalled", f"{self._name} sent nothing for {limits.longest:g} s")
            raise ModelTooSlow() from error
        except anthropic.APIStatusError as error:
            status = _status(error)
            failure = (status, None, f"{self._name} error {status}")
            if status == 400 and eager and _EAGER in str(error.message):
                raise _EagerRefused(plainly(status), status=status) from error
            if status == 400 and chosen_effort is not None and refuses_effort(str(error.message)):
                raise EffortRefused(plainly(status), status=status) from error
            raise _model_error(error, self._name) from error
        except anthropic.APIConnectionError as error:
            failure = (None, "unreached", f"{self._name} couldn't be reached")
            raise ModelError(plainly(None), retryable=True) from error
        except ValueError as error:
            # The SDK reads a call's input as it arrives, and gives up on one that can't be JSON.
            failure = (None, "unreadable", f"{self._name} sent a call that isn't JSON")
            logger.warning("%s's stream couldn't be read: %s", self._name, type(error).__name__)
            raise ModelError(plainly(None), retryable=True) from error
        finally:
            if ending != "answered":
                allowances.settle(reservation, 0.0)
            traces.ended(
                traced,
                status="failed" if failure else ending,
                output=traces.Output(
                    accumulated.text,
                    [(call.call_id, call.name, call.arguments) for call in accumulated.tool_calls],
                    len(accumulated.reasoning_items),
                    accumulated.thoughts,
                ),
                usage=usage,
                first_token_at=first_token,
                now=time.time(),  # noqa: TID251 - a Trace's times are the real clock's
                error=failure,
            )

    def _usage(self, reported: anthropic.types.Usage) -> Usage:
        return self._price.bill(
            input_tokens=reported.input_tokens,
            cached_tokens=reported.cache_read_input_tokens or 0,
            cache_write_tokens=reported.cache_creation_input_tokens or 0,
            output_tokens=reported.output_tokens,
            reasoning_tokens=0,
        )


class _ReplyAccumulator:
    """Accumulates streamed Messages API parts in O(N) time before building a `ModelReply`."""

    def __init__(self, model: str) -> None:
        self.model = model
        self._text_parts: list[str] = []
        self.thoughts: list[str] = []
        self.reasoning_items: list[JsonObject] = []
        self.tool_calls: list[ToolCall] = []

    def add(self, part: StreamPart) -> None:
        match part:
            case TextDelta(text=text):
                self._text_parts.append(text)
            case ReasoningThought(text=text):
                self.thoughts.append(text)
            case ReasoningDone(item=item):
                self.reasoning_items.append(item)
            case ToolCallDone(call=call):
                self.tool_calls.append(call)
            case _:
                pass

    @property
    def text(self) -> str:
        if len(self._text_parts) > 1:
            self._text_parts = ["".join(self._text_parts)]
        return self._text_parts[0] if self._text_parts else ""

    def reply(self, *, usage: Usage | None = None, call_id: str | None = None) -> ModelReply:
        return ModelReply(
            self.model,
            text=self.text,
            reasoning_items=list(self.reasoning_items),
            tool_calls=list(self.tool_calls),
            usage=Usage() if usage is None else usage,
            call_id=call_id,
        )


_TOO_LONG_FOR_USER = (
    "This conversation is too long for Atlas to take in at once. Start a new chat, or ask about "
    "a smaller part of it."
)


async def _watched(events: AsyncIterator[Any], limits: Limits, heard: Heard) -> AsyncIterator[Any]:
    wait = limits.first_token
    thinking = False
    while True:
        try:
            async with asyncio.timeout(wait):
                event = await anext(events)
        except StopAsyncIteration:
            return
        wait = limits.longest
        if event.type == "content_block_start":
            thinking = event.content_block.type in _THINKING
        if heard is not None:
            heard("thinking" if thinking else "idle")
        yield event


def _ended_early(stop_reason: str | None, *, unmade: bool) -> tuple[str, str, ModelError] | None:
    """Why a whole stream is no answer, as its Trace says it and as the turn hears it; `unmade`
    when it ended on a call the model never finished making."""
    if stop_reason is None:
        return "incomplete", "ended before finishing", ModelError(plainly(None), retryable=True)
    if stop_reason in _OUTPUT_LIMITS:
        return "incomplete:max_output_tokens", "stopped it", OutputLimitReached(_CUT_OFF)
    if stop_reason == "refusal":
        return "refusal", "declined", ModelError(_DECLINED, retryable=False)
    if unmade:
        return "incomplete", "ended inside a call", ModelError(plainly(None), retryable=True)
    return None


class _EagerRefused(ModelError):
    """The provider refused `eager_input_streaming`."""


@dataclass
class _OpenCall:
    id: str
    eager: bool
    # What an eager call wrote so far, which nobody checked.
    written: list[str] = field(default_factory=list[str])

    def wrote(self, piece: str) -> None:
        if self.eager:
            self.written.append(piece)

    def arguments(self, read: object) -> str:
        """The call's arguments: what the SDK `read`, or, when what was written isn't whole, what
        was written, which the tool refuses (the SDK reads a cut one as if it ended there)."""
        written = "".join(self.written)
        try:
            json.loads(written or "{}")
        except ValueError:
            return written
        return json.dumps(read, separators=(",", ":"))


def _parts(event: Any, open_calls: dict[int, _OpenCall], *, eager: bool) -> list[StreamPart]:
    match event.type:
        case "text":
            return [TextDelta(event.text)]
        case "content_block_start":
            block = event.content_block
            if block.type in _THINKING:
                return [ReasoningStarted()]
            if block.type == "tool_use":
                open_calls[event.index] = _OpenCall(block.id, eager)
                return [ToolCallStart(block.id, block.name)]
            return []
        case "content_block_delta":
            delta = event.delta
            if (
                delta.type == "input_json_delta"
                and (call := open_calls.get(event.index)) is not None
                and delta.partial_json
            ):
                call.wrote(delta.partial_json)
                return [ToolCallArgsDelta(call.id, delta.partial_json)]
            return []
        case "content_block_stop":
            call = open_calls.pop(event.index, None)
            block = event.content_block
            if block.type in _THINKING:
                stored = cast(JsonObject, block.model_dump(mode="json", exclude_none=True))
                thought = (
                    [ReasoningThought(block.thinking)] if getattr(block, "thinking", "") else []
                )
                return [*thought, ReasoningDone(stored)]
            if block.type == "tool_use" and call is not None:
                return [ToolCallDone(ToolCall(block.id, block.name, call.arguments(block.input)))]
            return []
        case _:
            return []


def _status(error: anthropic.APIStatusError) -> int:
    if error.status_code != 200:
        return error.status_code
    sent: object = error.body
    body = cast(dict[str, Any], sent) if isinstance(sent, dict) else {}
    found = body.get("error")
    kind = cast(dict[str, Any], found).get("type") if isinstance(found, dict) else None
    return _STREAM_ERRORS.get(str(kind), 500)


def _model_error(error: anthropic.APIStatusError, name: str) -> ModelError:
    status = _status(error)
    if status == 400 and _TOO_LONG in str(error.message).lower():
        return ContextOverflow(_TOO_LONG_FOR_USER, status=status)
    if status in (401, 403):
        return ModelNotSetUp(plainly(status), cause=f"{name} refused the key", status=status)
    if status == 402:
        return ModelNotSetUp(
            plainly(status), cause=f"{name}'s account is out of credit", status=status
        )
    retry_after = error.response.headers.get("retry-after")
    return ModelError(
        plainly(status),
        status=status,
        retryable=status in (408, 409, 429, 529) or status >= 500,
        retry_after=float(retry_after) if retry_after and retry_after.isdigit() else None,
    )
