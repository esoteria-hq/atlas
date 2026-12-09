"""The one model transport: Responses API calls from stored history, streamed back, usage priced."""

import asyncio
import hashlib
import logging
import sqlite3
import time
from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, assert_never, cast

import openai
from openai import AsyncOpenAI, Omit, omit
from openai.types.responses import (
    FunctionToolParam,
    ResponseCompletedEvent,
    ResponseFunctionCallArgumentsDeltaEvent,
    ResponseFunctionToolCall,
    ResponseIncompleteEvent,
    ResponseInputImageParam,
    ResponseInputItemParam,
    ResponseInputMessageContentListParam,
    ResponseOutputItemAddedEvent,
    ResponseOutputItemDoneEvent,
    ResponseOutputMessage,
    ResponseReasoningItem,
    ResponseReasoningItemParam,
    ResponseReasoningSummaryPartDoneEvent,
    ResponseReasoningTextDoneEvent,
    ResponseTextConfigParam,
    ResponseTextDeltaEvent,
    ResponseUsage,
)

from atlas import config
from atlas.coding_agent_kinds import NoModel
from atlas.config import Effort, ReasoningSummary
from atlas.credential_values import remember
from atlas.harness import (
    claude_subscription,
    codex_subscription,
    session_context,
    subscription_choice,
)
from atlas.harness.function_tools import sendable
from atlas.harness.model_apis import ModelApi, api_of
from atlas.harness.model_call_limits import FIRST_TOKEN, Heard, Limits, Stalled, watched
from atlas.harness.model_errors import AllowanceUsedUp, YourKeyNeeded
from atlas.harness.model_errors import ContextOverflow as ContextOverflow
from atlas.harness.model_errors import InputTooLarge as InputTooLarge
from atlas.harness.model_errors import ModelError as ModelError
from atlas.harness.model_errors import ModelNotSetUp as ModelNotSetUp
from atlas.harness.model_errors import ModelTooSlow as ModelTooSlow
from atlas.harness.model_errors import OutputLimitReached as OutputLimitReached
from atlas.harness.model_markup import json_cleaned, text_without_dsml
from atlas.harness.own_model import CANT_SEE, SETTINGS, CantSee, OwnKeyRoute, OwnModel
from atlas.harness.pricing import Price, price_of
from atlas.harness.relay_model import NO_MESSAGES_KEY, RelayModel
from atlas.harness.request_size import input_tokens, usable_tokens
from atlas.harness.responses_errors import (
    SummariesRefused,
    cut_off,
    model_error,
    no_key,
    not_set_up,
    readable,
)
from atlas.harness.responses_errors import missing_key as missing_key
from atlas.harness.wall_clock import utc_now
from atlas.model_providers import ModelWire
from atlas.pictures import Picture
from atlas.source_evidence import ContextNote, summary_evidence, tool_result
from atlas.store import allowances, model_keys, traces
from atlas.store.sessions import JsonObject, Message, StoredNote, ToolCall
from atlas.store.usage import Usage
from atlas.text_security import redact
from atlas.tool_names import current_call
from atlas.tools.registry import from_others

if TYPE_CHECKING:
    from atlas.harness.messages_transport import MessagesRelay

logger = logging.getLogger(__name__)

# Reasoning counts against max_output_tokens, so each call gets this room beyond its answer.
REASONING_HEADROOM_TOKENS = 16_000


@dataclass(frozen=True)
class OutputSchema:
    """The JSON the reply must be: OpenAI's strict structured output, so every property is
    required (nullable ones typed `["string", "null"]`) and no object allows others."""

    name: str
    schema: JsonObject


@dataclass(frozen=True)
class ModelRequest:
    """One call: the history as stored, the function tools the model may call (none: no
    `tools` is sent), the JSON its text must be (none: free text), and whether it is a call of the
    run's own (`runs_own`) or a side call."""

    instructions: str
    history: Sequence[Message]
    effort: Effort
    answer_tokens: int
    tools: Sequence[JsonObject] = ()
    output: OutputSchema | None = None

    picture: Picture | None = None
    cache_scope: str = field(kw_only=True)
    runs_own: bool = field(kw_only=True)
    # An API with no way to forbid calls (Kimi's) gets a wrap-up call without its tools.
    calls_allowed: bool = field(default=True, kw_only=True)
    recorded_tool_outputs: Mapping[str, str] = field(default_factory=dict[str, str], kw_only=True)
    # Never stored (docs/adr/2026-10-22-the-conversation-is-written-once.md).
    note: str | ContextNote = field(default="", kw_only=True)
    reasoning_summary: ReasoningSummary = field(default="none", kw_only=True)


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolCallStart:
    """A function call the model has begun writing."""

    call_id: str
    name: str


@dataclass(frozen=True)
class ToolCallArgsDelta:
    """The next piece of raw JSON arguments for an open function call."""

    call_id: str
    delta: str


@dataclass(frozen=True)
class ToolCallDone:
    """A function call the model has finished writing; the reply may still go on after it."""

    call: ToolCall


@dataclass(frozen=True)
class ReasoningStarted:
    """The model began a reasoning item; it is complete only once its ReasoningDone arrives."""


@dataclass(frozen=True)
class ReasoningDone:
    """A reasoning item the model has finished, as it is stored and resent."""

    item: JsonObject


@dataclass(frozen=True)
class ReasoningThought:
    """One finished part of a reasoning summary, as OpenAI words it: "**Heading**\n\nDetail", or
    of reasoning an API returns as plain text."""

    text: str


@dataclass(frozen=True)
class CallTraced:
    """The call is traced as `call_id` (`store.traces`), which a correction that cuts it short
    names."""

    call_id: str


type StreamPart = (
    CallTraced
    | TextDelta
    | ReasoningStarted
    | ReasoningThought
    | ReasoningDone
    | ToolCallStart
    | ToolCallArgsDelta
    | ToolCallDone
    | ModelReply
)


@dataclass(frozen=True)
class ModelReply:
    """The finished reply of `model`: its text, the encrypted reasoning items to store with it,
    the function calls it made, in order, its usage, and the traced call that made it (`call_id`,
    which recording its usage names; None when nothing traced it)."""

    model: str
    text: str
    reasoning_items: list[JsonObject] = field(default_factory=list[JsonObject])
    tool_calls: list[ToolCall] = field(default_factory=list[ToolCall])
    usage: Usage = Usage()
    call_id: str | None = None

    def message(self) -> Message:
        """The reply as the assistant message stored and sent back with the history."""
        return Message(
            "assistant",
            self.text,
            reasoning_items=self.reasoning_items,
            tool_calls=self.tool_calls,
            reasoning_model=self.model,
        )


def client_from_config(model: str | None = None) -> AsyncOpenAI | None:
    """The production client for `model`'s API (the configured model's by default), keyed from the
    key file; None when its key is not set."""
    api = api_of(model or config.language_model().model)
    key = config.secret(api.key_name)
    if not key:
        return None
    policy = config.execution_policy()
    timeout = openai.Timeout(policy.model_idle_seconds, connect=policy.model_connect_seconds)
    return AsyncOpenAI(api_key=key, base_url=api.base_url, max_retries=0, timeout=timeout)


class OpenAITransport:
    """Calls one model's Responses API with `store: false`, sending the whole history each time.
    Atlas owns the history (docs/adr/2026-10-09-atlas-owns-chat-history.md)."""

    reports_events = True

    def __init__(
        self,
        client: AsyncOpenAI | None,
        *,
        model: str,
        profile: str,
        database: sqlite3.Connection | None = None,
        own: OwnKeyRoute | None = None,
        clock: Callable[[], datetime] = utc_now,
        background: bool = False,
    ) -> None:
        """Without a client (no key on the server) every call fails with a ModelError saying so.
        Raises ValueError for a model with no list price in `pricing.PRICES` or no API in
        models.yaml."""
        if client is not None:
            remember(client.api_key)
        self.model = model
        self._api: ModelApi = own.api if own else api_of(model)
        self._database = database
        self._clock = clock
        self._client = client
        self._price: Price = own.price if own else price_of(model)
        self._budget = own.budget if own else None
        self._server = own.server if own else None
        self._background = background
        self._own = (
            None
            if own or database is None
            else OwnModel(database, profile, clock, atlas_key=self.atlas_key, background=background)
        )
        self._profile = profile
        self._summaries_refused = False

    def uses_background_model(self) -> bool:
        """Whether this transport routes calls to a dedicated working background model."""
        return (
            self._background
            and self._database is not None
            and model_keys.has_working_background(self._database)
        )

    @property
    def atlas_key(self) -> bool:
        """Whether the key file holds Atlas's key for this model (`model_keys.atlas_stands_in`)."""
        return self._client is not None

    def unseen(self) -> str | None:
        """Why a call showing a picture has nowhere to go (`subscription_choice.unseen`)."""
        return subscription_choice.unseen(self._database, self._own, atlas_key=self.atlas_key)

    def relayed(self) -> RelayModel | str:
        """The model a coding job's calls through the model relay go to: the user's own key while a
        run's call would go out on it and its provider speaks the Responses API, else Atlas's key
        from the key file when Atlas's key may stand in."""
        from atlas.model_providers import provider
        from atlas.store import model_keys

        try:
            own = self._own.transport() if self._own is not None else None
        except YourKeyNeeded as needed:
            return str(needed)
        if isinstance(own, OpenAITransport) and own._client is not None:
            return RelayModel(own._client, own.model, own._api, own._price, atlas_key=False)
        if own is not None:
            plan = model_keys.plan(self._database) if self._database is not None else None
            if not model_keys.atlas_stands_in(plan, atlas_key=self.atlas_key):
                saved = model_keys.saved(self._database) if self._database is not None else None
                chosen = provider(saved.provider) if saved is not None else None
                named = chosen.shown if chosen is not None else "saved"
                return (
                    f"Your {named} key doesn't run coding jobs on this API yet. Save an OpenAI,"
                    f" Anthropic, OpenRouter, DeepSeek or Kimi key, or your own model server, in"
                    f" {SETTINGS}."
                )
        if self._client is None:
            database = self._database
            return subscription_choice.coding_needs_a_key(database) or not_set_up(database)
        return RelayModel(self._client, self.model, self._api, self._price, atlas_key=True)

    def relayed_messages(self) -> "MessagesRelay | str":
        """The user's own key a coding job's calls through the model relay's Messages API door go
        out on: while a run's call would go out on it and its provider speaks that API (Anthropic,
        OpenRouter)."""
        from atlas.harness.messages_transport import MessagesTransport

        try:
            own = self._own.transport() if self._own is not None else None
        except YourKeyNeeded as needed:
            return str(needed)
        return own.relayed() if isinstance(own, MessagesTransport) else NO_MESSAGES_KEY

    def coding_wire(self, *, messages: bool) -> ModelWire | NoModel:
        """The API a new coding job's calls through the model relay go through: the Messages API
        while the user's own Anthropic or OpenRouter key is the one their runs take and the job's
        coding agent speaks it too (`messages`: on the Mac), else the Responses API; or why no
        model can serve them (`relayed`)."""
        if messages and not isinstance(self.relayed_messages(), str):
            return "messages"
        relayed = self.relayed()
        return NoModel(relayed) if isinstance(relayed, str) else "responses"

    async def stream(
        self, request: ModelRequest, *, heard: Heard = None
    ) -> AsyncGenerator[StreamPart]:
        """Stream one model call: its text deltas, each reasoning item as it starts and is finished,
        and each function call as it is finished, in order, then exactly one ModelReply; `heard` is
        told of each event the API sends (`model_call_limits.watched`). Raises ModelError when the
        call fails, which can happen after some deltas were yielded: retryable when nothing was
        heard from the API (no event, no keep-alive line) past its `model_call_limits.Limits`
        (before the model began answering, after, or while it thought quietly), or the stream ended
        before the reply did; OutputLimitReached when the reply hit its output limit;
        ContextOverflow, before any delta, when the request is too large for the model."""
        if not self.uses_background_model():
            if claude_subscription.serves(request, self._database):
                body = self.responses_body(request)
                yield await claude_subscription.once(request, body, self._database)
                return
            if codex_subscription.serves(request, self._database):
                yield await codex_subscription.once(
                    request, self.responses_body(request), self._database
                )
                return
        if self._own is not None and (own := self._own.transport()) is not None:
            async for part in self._own.stream(own, request, heard):
                yield part
            return
        if request.picture is not None and not self._sees:
            raise CantSee()
        if config.model_allowance_used_up():
            raise AllowanceUsedUp()
        try:
            async for part in self._stream(request, heard):
                yield part
        except SummariesRefused as refused:
            logger.warning("reasoning summaries refused; asking for none from now on: %s", refused)
            self._summaries_refused = True
            async for part in self._stream(request, heard):
                yield part

    async def _stream(self, request: ModelRequest, heard: Heard) -> AsyncGenerator[StreamPart]:
        if self._client is None:
            api = self._api
            logger.error("no model key on the server: %s is missing for %s", api.key_name, api.name)
            raise no_key(self._database, api)
        tokens = self._fitting(request)
        body = self.responses_body(request)
        policy = config.execution_policy()
        limits = self._limits(policy)
        read = openai.Timeout(
            limits.longest + policy.model_connect_seconds, connect=policy.model_connect_seconds
        )
        reservation = self._reserve(self.estimated_cost(request, tokens))
        actual, sent, traced = None, False, None
        reply = ModelReply(self.model, text="")
        first_token: float | None = None
        streamed, thoughts = "", list[str]()
        ending: traces.CallStatus = "cut"
        failure: tuple[int | None, str | None, str] | None = None
        try:
            traced = self._begun(body, request)
            sent = True
            if traced is not None:
                yield CallTraced(traced.id)
            async with asyncio.timeout_at(begin_by := limits.begin_by()):
                events = await self._client.responses.create(**body, stream=True, timeout=read)
            watch = watched(events, limits, begin_by=begin_by, on_event=heard)
            open_calls: dict[str, str] = {}
            async with events, aclosing(watch):
                async for event in watch:
                    if first_token is None and isinstance(event, FIRST_TOKEN):
                        first_token = time.time()  # noqa: TID251 - measures how long a real call took
                    match event:
                        case ResponseTextDeltaEvent(delta=delta):
                            streamed += delta
                            yield TextDelta(delta)
                        case ResponseOutputItemAddedEvent(item=ResponseReasoningItem()):
                            yield ReasoningStarted()
                        case ResponseOutputItemAddedEvent(item=ResponseFunctionToolCall() as item):
                            if item.id:
                                open_calls[item.id] = item.call_id
                            yield ToolCallStart(item.call_id, item.name)
                        case ResponseFunctionCallArgumentsDeltaEvent(item_id=item_id, delta=delta):
                            if (call_id := open_calls.get(item_id)) is not None and delta:
                                yield ToolCallArgsDelta(call_id, delta)
                        case ResponseReasoningSummaryPartDoneEvent(part=part):
                            thoughts.append(part.text)
                            yield ReasoningThought(part.text)
                        case ResponseReasoningTextDoneEvent(text=text):
                            thoughts.append(text)
                            yield ReasoningThought(text)
                        case ResponseOutputItemDoneEvent(item=ResponseReasoningItem() as item):
                            # Stored from the done item: only it carries the encrypted content.
                            stored: JsonObject = item.model_dump(mode="json", exclude_none=True)
                            if item.encrypted_content:
                                stored["summary"] = []
                            reasoning = [*reply.reasoning_items, stored]
                            reply = replace(reply, reasoning_items=reasoning)
                            yield ReasoningDone(stored)
                        case ResponseOutputItemDoneEvent(item=ResponseFunctionToolCall() as item):
                            call = ToolCall(item.call_id, item.name, json_cleaned(item.arguments))
                            reply = replace(reply, tool_calls=[*reply.tool_calls, call])
                            yield ToolCallDone(call)
                        case ResponseOutputItemDoneEvent(item=item):
                            reply = _with_item(reply, item)
                        case ResponseIncompleteEvent(response=response):
                            details = response.incomplete_details
                            why = details.reason if details and details.reason else "unknown"
                            stopped = f"{self._api.name} stopped it: {why}"
                            failure = (None, f"incomplete:{why}", stopped)
                        case ResponseCompletedEvent(response=response):
                            usage = self._usage(response.usage, _taken(response.created_at))
                            actual = usage.cost_usd if response.usage is not None else None
                            allowances.settle(reservation, actual)
                            reply, ending = replace(reply, usage=usage), "answered"
                            yield replace(reply, call_id=traced.id if traced else None)
                            return
                        case _:
                            pass
            if failure is None:
                failure = (None, "ended-early", f"{self._api.name} ended the stream unfinished")
        except TimeoutError as error:
            which = error.which if isinstance(error, Stalled) else "first-token"
            waited = limits.of_silence(which)
            failure = (None, f"stalled:{which}", f"{self._api.name} sent nothing for {waited:g} s")
            raise ModelTooSlow() from error
        except openai.APIError as error:
            if isinstance(error, openai.APIStatusError) and 400 <= error.status_code < 500:
                actual = 0.0
                allowances.settle(reservation, actual)
            status = error.status_code if isinstance(error, openai.APIStatusError) else None
            failure = (status, error.code, readable(error, self._api))
            raise model_error(error, status, body, self._api) from error
        finally:
            if actual is None:
                allowances.settle(reservation, None if sent else 0.0)
            traces.ended(
                traced,
                status="failed" if failure else ending,
                output=_traced(reply, streamed, thoughts, unavailable=self._unavailable(request)),
                usage=reply.usage,
                first_token_at=first_token,
                now=time.time(),  # noqa: TID251 - a Trace's times are the real clock's
                error=failure,
            )
        raise cut_off(failure)

    def _begun(self, body: dict[str, Any], request: ModelRequest) -> traces.Begun | None:
        return traces.begin(
            self._database,
            _sent(body),
            model=self.model,
            now=time.time(),  # noqa: TID251 - a Trace's times are the real clock's
            runs_own=request.runs_own,
        )

    def _reserve(self, cost: float) -> tuple[allowances.ExecutionAllowance, str] | None:
        """Hold `cost` against the run's allowance, else the profile's, stamped by this transport's
        clock; a ModelError when the allowance can't take it."""
        try:
            return allowances.reserve(
                cost, profile=allowances.of_profile(self._database, self._clock)
            )
        except allowances.AllowanceExceeded as error:
            raise ModelError(str(error)) from error

    def _fitting(self, request: ModelRequest) -> int:
        """The input tokens `request` sends; InputTooLarge past what a call may carry."""
        tokens = input_tokens(request)
        if tokens > self.usable_tokens(request.answer_tokens, REASONING_HEADROOM_TOKENS):
            raise InputTooLarge(
                "This input is too large for Atlas's model request budget. "
                "Provide a smaller instruction or move source material into readable parts."
            )
        return tokens

    def _limits(self, policy: config.ExecutionPolicy) -> Limits:
        return Limits.of(
            policy,
            quiet_thinking=self._api.encrypted_reasoning,
            own_server=self._server is not None,
        )

    def usable_tokens(self, answer_tokens: int, reasoning_tokens: int) -> int:
        """The input a call answering in `answer_tokens` may carry on the model calls go out on
        now: the user's own model's while the profile runs on it."""
        if self._own is not None and (own := self._own.transport()) is not None:
            return own.usable_tokens(answer_tokens, reasoning_tokens)
        return usable_tokens(self.model, answer_tokens, reasoning_tokens, budget=self._budget)

    def _unavailable(self, request: ModelRequest) -> bool:
        return request.reasoning_summary != "none" and self._summaries_refused

    def estimated_cost(self, request: ModelRequest, tokens: int | None = None) -> float:
        """The cost reserved before dispatch: the request's estimated input tokens (`tokens`, or
        `request_size.input_tokens`), all uncached, and its whole answer and reasoning headroom."""
        tokens = input_tokens(request) if tokens is None else tokens
        return _reserved(self._price, tokens, request.answer_tokens)

    def responses_body(self, request: ModelRequest) -> dict[str, Any]:
        """The Responses API call's keyword arguments for `request`, but `stream`: what is sent and
        what its Trace records."""
        instructions, context = session_context.split(request.instructions)
        body: dict[str, Any] = {
            "model": self.model,
            "instructions": redact(instructions),
            "input": [
                *_note(context),
                *_with_picture(
                    [
                        item
                        for message in request.history
                        for item in [
                            *_input_items(message, self.model, self._api, sees=self._sees),
                            *_written(message.notes),
                        ]
                    ],
                    request.picture,
                ),
                *_note(request.note),
            ],
            "tools": [cast(FunctionToolParam, sendable(tool)) for tool in self._tools(request)]
            or omit,
            "tool_choice": "none" if self._tools(request) and not request.calls_allowed else omit,
            "text": _text_format(request.output),
            "reasoning": self._reasoning(request),
            "include": ["reasoning.encrypted_content"] if self._api.encrypted_reasoning else omit,
            "store": False,
            "max_output_tokens": request.answer_tokens + REASONING_HEADROOM_TOKENS,
            "prompt_cache_key": f"{self._profile}:{request.cache_scope}",
            "user": anonymous_id(self._profile) if self._api.user_ids else omit,
        }

        for item in body["input"]:
            if item.get("type") == "function_call_output":
                recorded = request.recorded_tool_outputs.get(item["call_id"])
                if recorded is not None:
                    item["output"] = recorded
        return body

    def _tools(self, request: ModelRequest) -> Sequence[JsonObject]:
        if self._server is not None and not self._server.acts:
            return ()
        return request.tools if request.calls_allowed or self._api.no_calls_choice else ()

    @property
    def _sees(self) -> bool:
        return self._server is None or self._server.sees

    def _reasoning(self, request: ModelRequest) -> dict[str, str]:
        effort = self._api.effort(request.effort)
        summarized = self._api.encrypted_reasoning and not self._summaries_refused
        if request.reasoning_summary == "none" or not summarized:
            return {"effort": effort}
        return {"effort": effort, "summary": request.reasoning_summary}

    async def reply(self, request: ModelRequest) -> ModelReply:
        """One call's finished reply, for a side call nobody watches stream. Raises ModelError when
        the call fails."""
        reply: ModelReply | None = None
        async for part in self.stream(request):
            if isinstance(part, ModelReply):
                reply = part
        assert reply is not None, "the transport ends every stream with its reply"
        return reply

    def _usage(self, reported: ResponseUsage | None, taken: datetime | None) -> Usage:
        # OpenAI counts cached and cache-write tokens inside input_tokens: split out here, once.
        if reported is None:
            # The SDK types it optional, but a completed response always reports its usage.
            logger.warning(
                "%s reported no usage for a completed %s response", self._api.name, self.model
            )
            return Usage()
        # The SDK doesn't validate another API's answer, which may leave the details out.
        details = getattr(reported, "input_tokens_details", None)
        cached = getattr(details, "cached_tokens", None) or 0
        # DeepSeek reports no cache writes, charging nothing extra for them.
        written = getattr(details, "cache_write_tokens", None) or 0
        output_details = getattr(reported, "output_tokens_details", None)
        return self._price.bill(
            input_tokens=reported.input_tokens - cached - written,
            cached_tokens=cached,
            cache_write_tokens=written,
            output_tokens=reported.output_tokens,
            reasoning_tokens=getattr(output_details, "reasoning_tokens", None) or 0,
            at=taken,
        )


_EARLIER_STEPS = "These steps were taken earlier in the conversation, before I took it over."


def _input_items(
    message: Message, model: str, api: ModelApi, *, sees: bool = True
) -> list[ResponseInputItemParam]:
    sent = redact(message.content if message.api_content is None else message.api_content)
    if message.summary:
        sent = summary_evidence(sent, message.source_refs)
    match message.role:
        case "user":
            if message.pictures and not sees:
                unseen = (
                    f"{sent}\n\n[{len(message.pictures)} picture(s) came with this. {CANT_SEE}]"
                )
                return [{"type": "message", "role": "user", "content": unseen}]
            if not message.pictures:
                return [{"type": "message", "role": "user", "content": sent}]
            pictures = [_input_image(picture) for picture in message.pictures]
            return [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": sent}, *pictures],
                }
            ]
        case "assistant":
            # Reasoning goes back only to the model that made it: another refuses it.
            ours = message.reasoning_model == model
            reasoning = [
                cast(ResponseReasoningItemParam, item) for item in message.reasoning_items if ours
            ]
            if api.reasoning_with_calls and message.tool_calls and not reasoning:
                reasoning = [placeholder_thought(message.tool_calls[0].call_id)]
            said: list[ResponseInputItemParam] = (
                [{"type": "message", "role": "assistant", "content": sent}] if sent else []
            )
            calls: list[ResponseInputItemParam] = [
                {
                    "type": "function_call",
                    "call_id": call.call_id,
                    "name": name,
                    "arguments": redact(arguments),
                }
                for call in message.tool_calls
                for name, arguments in [current_call(call.name, call.arguments)]
            ]
            return [*reasoning, *said, *calls]
        case "tool":
            return [
                {
                    "type": "function_call_output",
                    "call_id": message.tool_call_id or "",
                    "output": tool_result(
                        sent,
                        tool=message.tool_name,
                        from_others=from_others(message.tool_name),
                        call_id=message.tool_call_id,
                        references=message.source_refs,
                        news=tuple(note.news for note in message.notes if note.news),
                    ),
                }
            ]
        case _:
            assert_never(message.role)


def anonymous_id(profile: str) -> str:
    """The profile's id for an API that takes one: the same on every call, never its name."""
    return hashlib.sha256(f"atlas-profile:{profile}".encode()).hexdigest()[:32]


def placeholder_thought(call_id: str) -> ResponseReasoningItemParam:
    """One per message, so a history of several carries no repeated id."""
    return cast(
        ResponseReasoningItemParam,
        {
            "type": "reasoning",
            "id": f"rs_earlier_{call_id}",
            "summary": [],
            "content": [{"type": "reasoning_text", "text": _EARLIER_STEPS}],
        },
    )


def _sent(body: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in body.items() if not isinstance(value, Omit)} | {
        "stream": True
    }


def _written(notes: Sequence[StoredNote]) -> list[ResponseInputItemParam]:
    items: list[ResponseInputItemParam] = []
    for note in notes:
        if note.evidence:
            items.append({"type": "message", "role": "user", "content": redact(note.evidence)})
        if note.trusted:
            items.append({"type": "message", "role": "developer", "content": redact(note.trusted)})
    return items


def _note(note: str | ContextNote) -> list[ResponseInputItemParam]:
    if isinstance(note, ContextNote):
        evidence: list[ResponseInputItemParam] = (
            [{"type": "message", "role": "user", "content": redact(note.evidence_text())}]
            if note.task_state or note.context
            else []
        )
        return [*evidence, *_note(note.trusted)]
    return [{"type": "message", "role": "developer", "content": redact(note)}] if note else []


def _text_format(output: OutputSchema | None) -> ResponseTextConfigParam | Omit:
    if output is None:
        return omit
    return {
        "format": {
            "type": "json_schema",
            "name": output.name,
            "schema": output.schema,
            "strict": True,
        }
    }


def _with_picture(
    items: list[ResponseInputItemParam], picture: Picture | None
) -> list[ResponseInputItemParam]:
    if picture is None:
        return items
    *before, last = items
    words = cast(str, last.get("content"))
    content: ResponseInputMessageContentListParam = [
        {"type": "input_text", "text": words},
        _input_image(picture),
    ]
    return [*before, {"type": "message", "role": "user", "content": content}]


def _input_image(picture: Picture) -> ResponseInputImageParam:
    return {
        "type": "input_image",
        "image_url": f"data:{picture.media_type};base64,{picture.data}",
        "detail": "auto",
    }


def _with_item(reply: ModelReply, item: object) -> ModelReply:
    match item:
        case ResponseOutputMessage(content=parts):
            text = "".join(part.text for part in parts if part.type == "output_text")
            return replace(reply, text=reply.text + text_without_dsml(text))
        case _:
            return reply


def _traced(
    reply: ModelReply, streamed: str, thoughts: list[str], *, unavailable: bool
) -> traces.Output:
    return traces.Output(
        reply.text or streamed,
        [(call.call_id, call.name, call.arguments) for call in reply.tool_calls],
        len(reply.reasoning_items),
        thoughts,
        unavailable,
    )


def _taken(created_at: float | None) -> datetime | None:
    return datetime.fromtimestamp(created_at, UTC) if created_at else None


def least_reserved(model: str, answer_tokens: int) -> float:
    """The least a call on `model` answering in `answer_tokens` reserves against a spending cap:
    `OpenAITransport.estimated_cost` with no input."""
    return _reserved(price_of(model), 0, answer_tokens)


def _reserved(price: Price, tokens: int, answer_tokens: int) -> float:
    return price.bill(
        input_tokens=tokens,
        cached_tokens=0,
        cache_write_tokens=0,
        output_tokens=answer_tokens + REASONING_HEADROOM_TOKENS,
        reasoning_tokens=0,
    ).cost_usd
