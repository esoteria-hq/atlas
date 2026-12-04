"""The one model transport: Responses API calls from stored history, streamed back, usage priced.

The API is the model's (`model_apis`): OpenAI's, or another that speaks the Responses API."""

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
from atlas.harness.own_model import CANT_SEE, CantSee, OwnKeyRoute, OwnModel
from atlas.harness.pricing import Price, price_of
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
from atlas.store import allowances, traces
from atlas.store.sessions import JsonObject, Message, StoredNote, ToolCall
from atlas.store.usage import Usage
from atlas.text_security import redact
from atlas.tool_names import current_call

if TYPE_CHECKING:
    from atlas.harness.messages_transport import MessagesRelay

logger = logging.getLogger(__name__)

# The model reasons on every call but titles, and reasoning counts against max_output_tokens:
# every call gets this much room on top of the caller's answer budget, so callers size for the
# answer only. DeepSeek's heaviest call in the 2026-10-24 side-by-side reasoned for 5.4K tokens.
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
    `tools` is sent), and the JSON its text must be (none: free text)."""

    instructions: str
    history: Sequence[Message]
    effort: Effort
    answer_tokens: int
    tools: Sequence[JsonObject] = ()
    output: OutputSchema | None = None

    # A picture shown with the last message (a user message), as the model takes it: only a
    # look's side call (`vision.py`) sends one, and it is never stored.
    picture: Picture | None = None
    # Whose prompt cache the call shares: a run's session id, else the side call's kind; sent as
    # `<profile>:<cache_scope>`.
    cache_scope: str = field(kw_only=True)
    # A wrap-up call keeps the run's tools, so its prefix matches the calls before it, and is told
    # not to call any; to an API with no such choice (Kimi's) it goes without them.
    calls_allowed: bool = field(default=True, kw_only=True)
    recorded_tool_outputs: Mapping[str, str] = field(default_factory=dict[str, str], kw_only=True)
    # A note sent after the history and never stored: a private call's request (a checkpoint).
    # A run's Task notes are written into the conversation (`sessions.StoredNote`,
    # docs/adr/2026-10-22-the-conversation-is-written-once.md).
    note: str | ContextNote = field(default="", kw_only=True)
    # The summaries of its reasoning the call streams (`ReasoningThought`); a run's calls only.
    reasoning_summary: ReasoningSummary = field(default="none", kw_only=True)


@dataclass(frozen=True)
class TextDelta:
    text: str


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


type StreamPart = (
    TextDelta | ReasoningStarted | ReasoningThought | ReasoningDone | ToolCallDone | ModelReply
)


@dataclass(frozen=True)
class ModelReply:
    """The finished reply of `model`: its text, the encrypted reasoning items to store with it,
    the function calls it made, in order, and its usage."""

    model: str
    text: str
    reasoning_items: list[JsonObject] = field(default_factory=list[JsonObject])
    tool_calls: list[ToolCall] = field(default_factory=list[ToolCall])
    usage: Usage = Usage()

    def message(self) -> Message:
        """The reply as the assistant message stored and sent back with the history."""
        return Message(
            "assistant",
            self.text,
            reasoning_items=self.reasoning_items,
            tool_calls=self.tool_calls,
            reasoning_model=self.model,
        )


# What a coding job on the Messages API is told when the user's Anthropic or OpenRouter key it
# started on is no longer the one their runs take.
_NO_MESSAGES_KEY = (
    "This coding job started on your own Anthropic or OpenRouter key, which Atlas no longer uses."
    " Start the job again to work with the AI chosen in Settings › Model now."
)


@dataclass(frozen=True)
class RelayModel:
    """Where a coding job's call through the model relay goes, as a run's call would: the client
    and model, the API's needs, the price, and whether it goes out on Atlas's key, which a used-up
    Model allowance holds."""

    client: AsyncOpenAI
    model: str
    api: ModelApi
    price: Price
    atlas_key: bool


def client_from_config(model: str | None = None) -> AsyncOpenAI | None:
    """The production client for `model`'s API (the configured model's by default), keyed from
    the key file; None when its key is not set.

    The task and auxiliary callers own bounded retry eligibility; the SDK never retries behind
    their durable attempt accounting. It connects within `model_connect_seconds` and waits at
    most `model_idle_seconds` for any read; a model call sets its own read wait, the backstop to
    the transport's watch on the call's silence.
    """
    api = api_of(model or config.language_model().model)
    key = config.secret(api.key_name)
    if not key:
        return None
    policy = config.execution_policy()
    timeout = openai.Timeout(policy.model_idle_seconds, connect=policy.model_connect_seconds)
    return AsyncOpenAI(api_key=key, base_url=api.base_url, max_retries=0, timeout=timeout)


class OpenAITransport:
    """Calls one model's Responses API with `store: false`, sending the whole history each time.

    Atlas owns the history (docs/adr/2026-10-09-atlas-owns-chat-history.md): reasoning comes back
    with every reply, encrypted from OpenAI and as text from Kimi, and is resent with the history
    on later calls.
    """

    # `stream` tells `heard` of each model event: a run can tell a stuck call from a working one.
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
    ) -> None:
        """Without a client (no key on the server) every call fails with a ModelError saying so.
        Each call's prompt cache key is `<profile>:<the request's cache_scope>`. With `database`,
        a call goes out on the user's own model key while the profile's runs on one
        (`own_model`, which dates a refusal of the key by `clock`); `own` is that route itself,
        for the user's own OpenAI model.

        Raises ValueError for a model with no list price in `pricing.PRICES` or no API in
        models.yaml.
        """
        if client is not None:
            remember(client.api_key)
        self.model = model
        self._api: ModelApi = own.api if own else api_of(model)
        self._database = database
        self._client = client
        self._price: Price = own.price if own else price_of(model)
        self._budget = own.budget if own else None
        # The user's own model server, as its check found it: what the model can do.
        self._server = own.server if own else None
        self._own = (
            None
            if own or database is None
            else OwnModel(database, profile, clock, atlas_key=self.atlas_key)
        )
        self._profile = profile
        # OpenAI refused reasoning summaries once: no call of this process asks for them again.
        self._summaries_refused = False

    @property
    def atlas_key(self) -> bool:
        """Whether the key file holds Atlas's key for this model (`model_keys.atlas_stands_in`)."""
        return self._client is not None

    def relayed(self) -> RelayModel | str:
        """The model a coding job's calls through the model relay go to: the user's own key while
        a run's call would go out on it and its provider speaks the Responses API, else Atlas's
        key from the key file. Else why none can, in the user's words: on a subscription, that
        a coding job still needs a key."""
        try:
            own = self._own.transport() if self._own is not None else None
        except YourKeyNeeded as needed:
            return str(needed)
        if isinstance(own, OpenAITransport) and own._client is not None:
            return RelayModel(own._client, own.model, own._api, own._price, atlas_key=False)
        if self._client is None:
            database = self._database
            return subscription_choice.coding_needs_a_key(database) or not_set_up(database)
        return RelayModel(self._client, self.model, self._api, self._price, atlas_key=True)

    def relayed_messages(self) -> "MessagesRelay | str":
        """The user's own key a coding job's calls through the model relay's Messages API door go
        out on: while a run's call would go out on it and its provider speaks that API (Anthropic,
        OpenRouter). Else why not, in the user's words."""
        from atlas.harness.messages_transport import MessagesTransport

        try:
            own = self._own.transport() if self._own is not None else None
        except YourKeyNeeded as needed:
            return str(needed)
        return own.relayed() if isinstance(own, MessagesTransport) else _NO_MESSAGES_KEY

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
        """Stream one model call: its text deltas, each reasoning item as it starts and is
        finished, and each function call as it is finished, in order, then exactly one ModelReply;
        `heard` is told of each event the API sends (`model_call_limits.watched`).

        Raises ModelError when the call fails, which can happen after some deltas were yielded:
        retryable when nothing was heard from the API (no event, no keep-alive line) past its
        `model_call_limits.Limits` (before the model began answering, after, or while it thought
        quietly), or the stream ended before the reply did;
        OutputLimitReached when the reply hit its output limit; ContextOverflow, before any
        delta, when the request is too large for the model. A call OpenAI
        refuses reasoning summaries for goes again without them, and so does every later one.
        AllowanceUsedUp, with nothing sent, while the builder says the Model allowance is used up
        and the call would go on Atlas's key: a call on the user's own key costs Esoteria nothing.
        On the user's Claude or ChatGPT subscription a call the plan can make goes to Claude or
        Codex instead (`claude_subscription.serves`, `codex_subscription.serves`), and only its
        reply is yielded.
        """
        if claude_subscription.serves(request, self._database):
            # On the user's own plan: no Model allowance, no key, no Trace of Atlas's.
            body = self.responses_body(request)
            yield await claude_subscription.once(request, body, self._database)
            return
        if codex_subscription.serves(request, self._database):
            yield await codex_subscription.once(request, self.responses_body(request))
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
        tokens = input_tokens(request)
        if tokens > self.usable_tokens(request.answer_tokens, REASONING_HEADROOM_TOKENS):
            raise InputTooLarge(
                "This input is too large for Atlas's model request budget. "
                "Provide a smaller instruction or move source material into readable parts."
            )
        body = self.responses_body(request)
        policy = config.execution_policy()
        limits = self._limits(policy)
        # Each read may wait out the longest silence the watch allows, which ends the call first.
        read = openai.Timeout(
            limits.longest + policy.model_connect_seconds, connect=policy.model_connect_seconds
        )
        try:
            reservation = allowances.reserve(
                self.estimated_cost(request, tokens), profile=self._database
            )
        except allowances.AllowanceExceeded as error:
            raise ModelError(str(error)) from error
        # Nothing is charged until the call is sent: a break before it lets go of the hold.
        actual, sent, traced = None, False, None
        reply = ModelReply(self.model, text="")
        first_token: float | None = None
        # The text as it streamed, which a call cut short has though its reply was never finished.
        streamed, thoughts = "", list[str]()
        ending: traces.CallStatus = "cut"
        failure: tuple[int | None, str | None, str] | None = None
        try:
            traced = traces.begin(self._database, _sent(body), model=self.model, now=time.time())  # noqa: TID251 - written before the clock rule
            sent = True
            async with asyncio.timeout_at(begin_by := limits.begin_by()):
                events = await self._client.responses.create(**body, stream=True, timeout=read)
            watch = watched(events, limits, begin_by=begin_by, on_event=heard)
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
                        case ResponseReasoningSummaryPartDoneEvent(part=part):
                            thoughts.append(part.text)
                            yield ReasoningThought(part.text)
                        case ResponseReasoningTextDoneEvent(text=text):
                            # DeepSeek's reasoning, streamed as text rather than summaries.
                            thoughts.append(text)
                            yield ReasoningThought(text)
                        case ResponseOutputItemDoneEvent(item=ResponseReasoningItem() as item):
                            # Stored from the done item: only it carries the encrypted content.
                            # A summary beside it was for the step line, never resent; without
                            # it, the summary (Kimi's) or content (DeepSeek's) is the reasoning
                            # itself, resent whole.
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
                            yield reply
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
                now=time.time(),  # noqa: TID251 - written before the clock rule
                error=failure,
            )
        raise cut_off(failure)

    def _limits(self, policy: config.ExecutionPolicy) -> Limits:
        """The call's time limits: the user's own model server's longer ones on that route."""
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
        """The call asked for reasoning summaries, and OpenAI refuses them for this process."""
        return request.reasoning_summary != "none" and self._summaries_refused

    def estimated_cost(self, request: ModelRequest, tokens: int | None = None) -> float:
        """The cost reserved before dispatch: the request's estimated input tokens (`tokens`, or
        `request_size.input_tokens`), all uncached, and its whole answer and reasoning headroom.
        A spending cap counts it until the call settles, so it is no larger than that."""
        tokens = input_tokens(request) if tokens is None else tokens
        return _reserved(self._price, tokens, request.answer_tokens)

    def responses_body(self, request: ModelRequest) -> dict[str, Any]:
        """The Responses API call's keyword arguments for `request`, but `stream`: what is sent
        and what its Trace records. A frozen prompt's session context goes as the first message,
        so every session of one kind sends the same instructions (`session_context`)."""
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
        """The tools the call is sent: none when it may call none and the API can't be told so,
        or to a model on the user's own server that calls none (its server refuses them)."""
        if self._server is not None and not self._server.acts:
            return ()
        return request.tools if request.calls_allowed or self._api.no_calls_choice else ()

    @property
    def _sees(self) -> bool:
        """Whether the model takes pictures: every model but one on the user's own server that
        its check found takes none."""
        return self._server is None or self._server.sees

    def _reasoning(self, request: ModelRequest) -> dict[str, str]:
        """The call's reasoning settings: its effort as the API names it, and the summaries asked
        for, when the API writes them and hasn't refused them."""
        effort = self._api.effort(request.effort)
        summarized = self._api.encrypted_reasoning and not self._summaries_refused
        if request.reasoning_summary == "none" or not summarized:
            return {"effort": effort}
        return {"effort": effort, "summary": request.reasoning_summary}

    async def reply(self, request: ModelRequest) -> ModelReply:
        """One call's finished reply, for a side call nobody watches stream.

        Raises ModelError when the call fails.
        """
        reply: ModelReply | None = None
        async for part in self.stream(request):
            if isinstance(part, ModelReply):
                reply = part
        assert reply is not None, "the transport ends every stream with its reply"
        return reply

    def _usage(self, reported: ResponseUsage | None, taken: datetime | None) -> Usage:
        # OpenAI counts cached and cache-write tokens inside input_tokens; they are split out
        # here, once, so the three kinds of input add up and each is billed at its own rate.
        if reported is None:
            # The SDK types it optional, but a completed response always reports its usage.
            logger.warning(
                "%s reported no usage for a completed %s response", self._api.name, self.model
            )
            return Usage()
        # The SDK types the details as always there, but it doesn't validate another API's
        # answer: one that leaves them out (or a count in them) reports none of that kind.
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


# What an API that needs reasoning before every call it is sent (`reasoning_with_calls`) reads
# before calls another model made, or none did.
_EARLIER_STEPS = "These steps were taken earlier in the conversation, before I took it over."


def _input_items(
    message: Message, model: str, api: ModelApi, *, sees: bool = True
) -> list[ResponseInputItemParam]:
    """`message` as the Responses API takes it; to a model that takes no pictures (`sees`), its
    pictures go as a note saying so, which the model passes on to the user."""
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
            # Reasoning items go back exactly as the model produced them, ahead of the text and
            # the calls they came with (Hermes's order: reasoning, message, function calls), and
            # only to that model: another refuses them (Hermes's `_issuer_model` check).
            ours = message.reasoning_model == model
            reasoning = [
                cast(ResponseReasoningItemParam, item) for item in message.reasoning_items if ours
            ]
            if api.reasoning_with_calls and message.tool_calls and not reasoning:
                reasoning = [placeholder_thought(message.tool_calls[0].call_id)]
            said: list[ResponseInputItemParam] = (
                [{"type": "message", "role": "assistant", "content": sent}] if sent else []
            )
            # A call stored before its tool or an argument was renamed goes as the tool takes it
            # now, so the model doesn't copy a name it no longer has (`atlas.tool_names`).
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
    """The body as it goes over the wire: what was left out is not sent, and it streams."""
    return {key: value for key, value in body.items() if not isinstance(value, Omit)} | {
        "stream": True
    }


def _written(notes: Sequence[StoredNote]) -> list[ResponseInputItemParam]:
    """Task notes written after a message, as sent after it: labelled evidence on the user
    channel, then the trusted part as the developer (the 2026-10-17 Task-note ADR). News rides
    its tool result (`tool_result`)."""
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
    """`items` with the picture, when there is one, beside the words of the last (user) item."""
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
    """What the call answered, as its Trace keeps it: the text as it streamed when the reply was
    never finished, and what the model thought, or that its summaries were unavailable."""
    return traces.Output(
        reply.text or streamed,
        [(call.call_id, call.name, call.arguments) for call in reply.tool_calls],
        len(reply.reasoning_items),
        thoughts,
        unavailable,
    )


def _taken(created_at: float | None) -> datetime | None:
    """When the API took the call, whose rates it is billed at; None (billed at the listed, peak
    rates) when it doesn't say."""
    return datetime.fromtimestamp(created_at, UTC) if created_at else None


def least_reserved(model: str, answer_tokens: int) -> float:
    """The least a call on `model` answering in `answer_tokens` reserves against a spending cap:
    `OpenAITransport.estimated_cost` with no input. A cap left below it can pay for no call."""
    return _reserved(price_of(model), 0, answer_tokens)


def _reserved(price: Price, tokens: int, answer_tokens: int) -> float:
    """A call's reservation: `tokens` of input, all uncached, and its whole answer and reasoning
    headroom."""
    return price.bill(
        input_tokens=tokens,
        cached_tokens=0,
        cache_write_tokens=0,
        output_tokens=answer_tokens + REASONING_HEADROOM_TOKENS,
        reasoning_tokens=0,
    ).cost_usd
