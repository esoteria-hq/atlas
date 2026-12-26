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
    ResponseInputImageParam,
    ResponseInputItemParam,
    ResponseInputMessageContentListParam,
    ResponseReasoningItemParam,
    ResponseTextConfigParam,
    ResponseUsage,
)

from atlas import config
from atlas.coding_agent_kinds import NoModel
from atlas.config import Effort, ReasoningSummary
from atlas.credential_values import remember
from atlas.harness import (
    image_fallback,
    responses_errors,
    session_context,
    subscription_choice,
    subscription_waterfall,
)
from atlas.harness.compressed_http import llm_http_client
from atlas.harness.fast_side_calls import (
    own_slot,
    reasoning_headroom,
    uses_background_for_side_call,
)
from atlas.harness.function_tools import sendable
from atlas.harness.model_apis import ModelApi, api_of, api_or_default
from atlas.harness.model_call_limits import FIRST_TOKEN, Heard, Limits, Stalled, watched
from atlas.harness.model_errors import AllowanceUsedUp, YourKeyNeeded
from atlas.harness.model_errors import ContextOverflow as ContextOverflow
from atlas.harness.model_errors import InputTooLarge as InputTooLarge
from atlas.harness.model_errors import ModelError as ModelError
from atlas.harness.model_errors import ModelNotSetUp as ModelNotSetUp
from atlas.harness.model_errors import ModelTooSlow as ModelTooSlow
from atlas.harness.model_errors import OutputLimitReached as OutputLimitReached
from atlas.harness.openai_stream_events import (
    CallTraced as CallTraced,
)
from atlas.harness.openai_stream_events import (
    ModelReply as ModelReply,
)
from atlas.harness.openai_stream_events import (
    ReasoningDone as ReasoningDone,
)
from atlas.harness.openai_stream_events import (
    ReasoningStarted as ReasoningStarted,
)
from atlas.harness.openai_stream_events import (
    ReasoningThought as ReasoningThought,
)
from atlas.harness.openai_stream_events import (
    StreamAccumulator,
)
from atlas.harness.openai_stream_events import (
    StreamPart as StreamPart,
)
from atlas.harness.openai_stream_events import (
    TextDelta as TextDelta,
)
from atlas.harness.openai_stream_events import (
    ToolCallArgsDelta as ToolCallArgsDelta,
)
from atlas.harness.openai_stream_events import (
    ToolCallDone as ToolCallDone,
)
from atlas.harness.openai_stream_events import (
    ToolCallStart as ToolCallStart,
)
from atlas.harness.own_model import CANT_SEE, NOTHING, SETTINGS, CantSee, OwnKeyRoute, OwnModel
from atlas.harness.past_sdk_check import past_sdk_check
from atlas.harness.pricing import Price, price_of, price_or
from atlas.harness.relay_model import NO_MESSAGES_KEY, RelayModel
from atlas.harness.request_size import input_tokens, override_budget, usable_tokens
from atlas.harness.responses_errors import missing_key as missing_key
from atlas.harness.summary_wire import compaction_cap_for, summary_message_items
from atlas.harness.summary_wire import placeholder_thought as placeholder_thought
from atlas.harness.wall_clock import utc_now
from atlas.model_providers import ModelWire
from atlas.pictures import Picture
from atlas.source_evidence import ContextNote, tool_result
from atlas.store import allowances, emergency_stop, model_keys, traces
from atlas.store.sessions import JsonObject, Message, StoredNote
from atlas.store.usage import Usage
from atlas.text_security import redact
from atlas.tool_names import current_call
from atlas.tools.registry import from_others

if TYPE_CHECKING:
    from atlas.harness.messages_transport import MessagesRelay
    from atlas.harness.side_workers import SideCallPool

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
    window_question: bool = field(default=False, kw_only=True)
    # An API with no way to forbid calls (Kimi's) gets a wrap-up call without its tools.
    calls_allowed: bool = field(default=True, kw_only=True)
    recorded_tool_outputs: Mapping[str, str] = field(default_factory=dict[str, str], kw_only=True)
    # Never stored (docs/adr/2026-10-22-the-conversation-is-written-once.md).
    note: str | ContextNote = field(default="", kw_only=True)
    reasoning_summary: ReasoningSummary = field(default="none", kw_only=True)


def client_from_config(model: str | None = None) -> AsyncOpenAI | None:
    """The production client for `model`'s API (the configured model's by default), keyed from the
    key file; None when its key is not set."""
    api = api_of(model or config.language_model().model)
    key = config.secret(api.key_name)
    if not key:
        return None
    policy = config.execution_policy()
    timeout = openai.Timeout(policy.model_idle_seconds, connect=policy.model_connect_seconds)
    http = llm_http_client(base_url=api.base_url, wire="responses", timeout=timeout)
    return AsyncOpenAI(
        api_key=key,
        base_url=api.base_url,
        max_retries=0,
        timeout=timeout,
        http_client=http,
    )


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
        subagent: bool = False,
        side_pool: "SideCallPool | None" = None,
        side_slot: bool = False,
        model_override: str | None = None,
    ) -> None:
        """Without a client (no key on the server) every call fails with a ModelError saying so.
        Raises ValueError for a model with no list price in `pricing.PRICES` or no API in
        models.yaml."""
        if client is not None:
            remember(client.api_key)
        self.model = model
        fb = model_override is not None
        self._api = own.api if own else api_or_default(model, allow_fallback=fb)
        self._price = own.price if own else price_or(model, NOTHING, allow_fallback=fb)
        self._database, self._clock, self._client = database, clock, client
        self._budget = own.budget if own else override_budget(model, allow_fallback=fb)
        self._server = own.server if own else None
        self._background = background
        self._subagent = subagent
        self._side_pool = side_pool
        self._own = (
            None
            if own or database is None
            else OwnModel(
                database,
                profile,
                clock,
                atlas_key=self.atlas_key,
                slot=own_slot(subagent=subagent, background=background, side_slot=side_slot),
            )
        )
        if self._own is not None and model_override is not None:
            self._own.model_override = model_override
        self._profile = profile
        self._summaries_refused = False
        self._effort_mode: responses_errors.EffortMode = "full"

    def uses_background_model(self) -> bool:
        """Whether this transport routes calls to a dedicated working background model."""
        return (
            self._background
            and self._database is not None
            and model_keys.has_working_background(self._database)
        )

    def uses_subagent_model(self) -> bool:
        """Whether this transport routes calls to a dedicated working subagent provider."""
        return (
            self._subagent
            and self._database is not None
            and model_keys.has_working_subagent_provider(self._database)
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
            return subscription_choice.coding_needs_a_key(database) or responses_errors.not_set_up(
                database
            )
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

    async def _stream_vision_picture(
        self, request: ModelRequest, heard: Heard
    ) -> AsyncGenerator[StreamPart]:
        helper = image_fallback.vision_transport(
            profile=self._profile, database=self._database, clock=self._clock
        )
        if helper is None:
            raise CantSee()
        async for part in image_fallback.stream_picture(helper, request, heard=heard):
            yield part

    async def _adapt_for_text_only(self, request: ModelRequest) -> ModelRequest:
        if not image_fallback.has_pictures(request):
            return request
        return await image_fallback.adapt_request(
            request,
            profile=self._profile,
            database=self._database,
            clock=self._clock,
        )

    async def _subscription_reply(self, request: ModelRequest) -> ModelReply | None:
        if (
            self.uses_background_model()
            or self.uses_subagent_model()
            or uses_background_for_side_call(request, self._database, self._side_pool)
        ):
            return None
        return await subscription_waterfall.side_reply(
            request,
            self.responses_body,
            self._database,
            now=self._clock().timestamp(),
            side_pool=self._side_pool,
        )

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
        if self._database is not None and (
            stopped := emergency_stop.refusal_message(self._database)
        ):
            raise ModelError(stopped)
        if (reply := await self._subscription_reply(request)) is not None:
            yield reply
            return
        if self._own is not None and (own := self._own.transport()) is not None:
            async for part in self._own.stream(own, request, heard):
                yield part
            return
        if not self._sees and request.picture is not None:
            async for part in self._stream_vision_picture(request, heard):
                yield part
            return
        if not self._sees:
            request = await self._adapt_for_text_only(request)
        if config.model_allowance_used_up():
            raise AllowanceUsedUp()
        async for part in self._stream_with_fallbacks(request, heard):
            yield part

    async def _stream_with_fallbacks(
        self, request: ModelRequest, heard: Heard
    ) -> AsyncGenerator[StreamPart]:
        while True:
            try:
                async for part in self._stream(request, heard):
                    yield part
                return
            except responses_errors.SummariesRefused as refused:
                logger.warning("reasoning summaries refused; asking for none: %s", refused)
                self._summaries_refused = True
            except responses_errors.EffortRefused:
                fallback = responses_errors.next_effort_mode(self._effort_mode, request.effort)
                if fallback is None:
                    raise
                logger.warning("effort refused for %s; falling back to %s", self.model, fallback)
                self._effort_mode = fallback

    async def _stream(self, request: ModelRequest, heard: Heard) -> AsyncGenerator[StreamPart]:
        if self._client is None:
            api = self._api
            logger.error("no model key on the server: %s is missing for %s", api.key_name, api.name)
            raise responses_errors.no_key(self._database, api)
        tokens = self._fitting(request)
        body = self.responses_body(request)
        policy = config.execution_policy()
        limits = self._limits(policy)
        read = openai.Timeout(
            limits.longest + policy.model_connect_seconds, connect=policy.model_connect_seconds
        )
        reservation = self._reserve(self.estimated_cost(request, tokens))
        actual, sent, traced = None, False, None
        state = StreamAccumulator(ModelReply(self.model, text=""), self._api.name)
        first_token: float | None = None
        ending: traces.CallStatus = "cut"
        try:
            traced = self._begun(body, request)
            sent = True
            if traced is not None:
                yield CallTraced(traced.id)
            async with asyncio.timeout_at(begin_by := limits.begin_by()):
                events = await self._client.responses.create(
                    **past_sdk_check(body), stream=True, timeout=read
                )
            watch = watched(events, limits, begin_by=begin_by, on_event=heard)
            async with events, aclosing(watch):
                async for event in watch:
                    if first_token is None and isinstance(event, FIRST_TOKEN):
                        first_token = time.time()  # noqa: TID251 - measures how long a real call took
                    if isinstance(event, ResponseCompletedEvent):
                        response, d = event.response, event.response.incomplete_details
                        taken = (
                            datetime.fromtimestamp(response.created_at, UTC)
                            if response.created_at
                            else None
                        )
                        usage = self._usage(response.usage, taken)
                        actual = usage.cost_usd if response.usage is not None else None
                        allowances.settle(reservation, actual)
                        cut = response.status == "incomplete"
                        cut = cut or (d is not None and d.reason == "max_output_tokens")
                        state.reply = replace(state.reply, usage=usage, truncated=cut)
                        ending = "answered"
                        yield replace(state.reply, call_id=traced.id if traced else None)
                        return
                    if (part := state.step(event)) is not None:
                        yield part
            if state.failure is None:
                state.failure = (
                    None,
                    "ended-early",
                    f"{self._api.name} ended the stream unfinished",
                )
        except TimeoutError as error:
            which = error.which if isinstance(error, Stalled) else "first-token"
            waited = limits.of_silence(which)
            state.failure = (
                None,
                f"stalled:{which}",
                f"{self._api.name} sent nothing for {waited:g} s",
            )
            raise ModelTooSlow() from error
        except openai.APIError as error:
            if isinstance(error, openai.APIStatusError) and 400 <= error.status_code < 500:
                actual = 0.0
                allowances.settle(reservation, actual)
            status = error.status_code if isinstance(error, openai.APIStatusError) else None
            state.failure = (status, error.code, responses_errors.readable(error, self._api))
            raise responses_errors.model_error(error, status, body, self._api) from error
        finally:
            if actual is None:
                allowances.settle(reservation, None if sent else 0.0)
            traces.ended(
                traced,
                status="failed" if state.failure else ending,
                output=_traced(
                    state.reply,
                    state.streamed,
                    state.thoughts,
                    unavailable=self._unavailable(request),
                ),
                usage=state.reply.usage,
                first_token_at=first_token,
                now=time.time(),  # noqa: TID251 - a Trace's times are the real clock's
                error=state.failure,
            )
        raise responses_errors.cut_off(state.failure)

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
        headroom = reasoning_headroom(request.effort, REASONING_HEADROOM_TOKENS)
        if tokens > self.usable_tokens(request.answer_tokens, headroom):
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

    def compaction_cap(self) -> int | None:
        """Upper bound on compaction threshold for local model servers; None for cloud models."""
        return compaction_cap_for(self._own, has_server=self._server is not None)

    def _unavailable(self, request: ModelRequest) -> bool:
        return request.reasoning_summary != "none" and self._summaries_refused

    def estimated_cost(self, request: ModelRequest, tokens: int | None = None) -> float:
        """The cost reserved before dispatch: the request's estimated input tokens (`tokens`, or
        `request_size.input_tokens`), all uncached, and its whole answer and reasoning headroom."""
        tokens = input_tokens(request) if tokens is None else tokens
        headroom = reasoning_headroom(request.effort, REASONING_HEADROOM_TOKENS)
        return _reserved(self._price, tokens, request.answer_tokens, headroom=headroom)

    def responses_body(
        self, request: ModelRequest, *, include_effort: bool = True
    ) -> dict[str, Any]:
        """Build the arguments shared by the Responses call and its trace."""
        instructions, context = session_context.split(request.instructions)
        reasoning = self._reasoning(request) if include_effort else omit
        encrypted = self._api.encrypted_reasoning and not isinstance(reasoning, openai.Omit)
        offered = self._tools(request)
        as_tool = bool(offered)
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
                            *_input_items(
                                message, self.model, self._api, sees=self._sees, as_tool=as_tool
                            ),
                            *_written(message.notes),
                        ]
                    ],
                    request.picture,
                ),
                *_note(request.note),
            ],
            "tools": [cast(FunctionToolParam, sendable(t)) for t in offered] or omit,
            "tool_choice": "none" if offered and not request.calls_allowed else omit,
            "parallel_tool_calls": True if offered and request.calls_allowed else omit,
            "text": _text_format(request.output),
            "reasoning": reasoning,
            "include": ["reasoning.encrypted_content"] if encrypted else omit,
            "store": False,
            "max_output_tokens": (
                request.answer_tokens
                + reasoning_headroom(request.effort, REASONING_HEADROOM_TOKENS)
            ),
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

    def _reasoning(self, request: ModelRequest) -> dict[str, str] | openai.Omit:
        chosen = responses_errors.effective_effort(request.effort, self._effort_mode)
        if chosen is None:
            return omit
        effort = self._api.effort(chosen)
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


def _input_items(
    message: Message, model: str, api: ModelApi, *, sees: bool = True, as_tool: bool = True
) -> list[ResponseInputItemParam]:
    if message.summary:
        return summary_message_items(
            message, reasoning_with_calls=api.reasoning_with_calls, as_tool=as_tool
        )
    sent = redact(message.content if message.api_content is None else message.api_content)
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
    fmt = {"type": "json_schema", "name": output.name, "schema": output.schema, "strict": True}
    return cast(ResponseTextConfigParam, {"format": fmt})


def _with_picture(
    items: list[ResponseInputItemParam], picture: Picture | None
) -> list[ResponseInputItemParam]:
    if picture is None:
        return items
    *before, last = items
    words = last.get("content")
    if isinstance(words, list):
        content: ResponseInputMessageContentListParam = [
            *cast(ResponseInputMessageContentListParam, words),
            _input_image(picture),
        ]
    else:
        content = [{"type": "input_text", "text": cast(str, words)}, _input_image(picture)]
    return [*before, {"type": "message", "role": "user", "content": content}]


def _input_image(picture: Picture) -> ResponseInputImageParam:
    return {
        "type": "input_image",
        "image_url": f"data:{picture.media_type};base64,{picture.data}",
        "detail": "auto",
    }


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


def least_reserved(model: str, answer_tokens: int) -> float:
    """The least a call on `model` answering in `answer_tokens` reserves against a spending cap:
    `OpenAITransport.estimated_cost` with no input."""
    return _reserved(price_of(model), 0, answer_tokens)


def _reserved(
    price: Price, tokens: int, answer_tokens: int, *, headroom: int = REASONING_HEADROOM_TOKENS
) -> float:
    return price.bill(
        input_tokens=tokens,
        cached_tokens=0,
        cache_write_tokens=0,
        output_tokens=answer_tokens + headroom,
        reasoning_tokens=0,
    ).cost_usd
