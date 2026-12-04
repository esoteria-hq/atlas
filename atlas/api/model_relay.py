"""The model relay: the OpenAI-compatible Responses endpoint Atlas's coding agent calls from the
cloud computer, reaching it through the gateway (`atlas.model_relay_route`), so the cloud computer
never holds a model key.

A call carries its coding job's token (`store.coding_job_tokens`); a wrong, revoked or lapsed one
gets nothing. It may offer the model plain function tools only, which the coding agent runs on its
own side; the API's own tools (searching the web, running code, reaching an MCP server or a
computer) would act on Atlas's key, so a call naming one is refused with nothing sent. It goes to
the model and key a run's call would take (`OpenAITransport.relayed`): the user's own key from
Settings › Model while it works, else models.yaml's `model` (as the engine started with it:
changing the default moves coding jobs with it) on the key file's key; on a subscription with no
key it is refused, saying a coding job still needs one. It goes at a run's reasoning effort,
nothing stored at the API, with each API's own needs (DeepSeek's thought leading each assistant
turn, its anonymous user id). The call is reserved against the job's task before it goes, so a
stopped task, a spending cap or, on Atlas's key, a used-up Model allowance refuses it, and is
traced, naming its coding job, and its usage recorded (`coding_job`) as a run's calls are; the
engine copies a coding
job's calls to Langfuse as one trace (`proactive.trace_copy`). Only streamed calls are relayed;
the stream goes back as the API sent it.

A job on the user's own Anthropic or OpenRouter key, whose coding agent speaks that provider's
Messages API (on the Mac), calls the Messages door instead (`/v1/messages`): each call is passed
through on that key and its model (`OpenAITransport.relayed_messages`), with only plain tools,
reserved, traced and recorded the same way, at no cost to Esoteria.
"""

import json
import logging
import sqlite3
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any, cast

import anthropic
import openai
from anthropic.types import (
    RawContentBlockDeltaEvent,
    RawMessageDeltaEvent,
    RawMessageStartEvent,
    RawMessageStreamEvent,
    TextDelta,
)
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from openai.types.responses import (
    ResponseCompletedEvent,
    ResponseIncompleteEvent,
    ResponseStreamEvent,
    ResponseTextDeltaEvent,
    ResponseUsage,
)

from atlas import config
from atlas.bearer import presented_token
from atlas.config import Effort
from atlas.harness.messages_transport import MessagesRelay
from atlas.harness.model_call_limits import close_stream
from atlas.harness.model_errors import ALLOWANCE_USED_UP
from atlas.harness.openai_transport import (
    REASONING_HEADROOM_TOKENS,
    OpenAITransport,
    anonymous_id,
    placeholder_thought,
)
from atlas.harness.relay_model import RelayModel
from atlas.model_relay_route import MESSAGES_SUFFIX, PREFIX, SUFFIX
from atlas.store import allowances, coding_job_tokens, traced_call, traces
from atlas.store.coding_job_tokens import Holder
from atlas.store.usage import Usage, record_usage

logger = logging.getLogger(__name__)

# What of the coding agent's request goes on to the model; the rest (its model's name, `store`,
# its own reasoning and cache settings) is Atlas's to set.
_PASSED = (
    "input",
    "instructions",
    "tools",
    "tool_choice",
    "parallel_tool_calls",
    "max_output_tokens",
    "text",
    "temperature",
    "top_p",
)
# The answer reserved for a call that names none: OpenCode's own default.
_DEFAULT_ANSWER = 32_000
# What a plain function tool may say: the Responses API's function tool, nothing that reaches
# past the coding agent.
_FUNCTION_TOOL = frozenset({"type", "name", "description", "parameters", "strict"})
# The tool choices that name no tool.
_CHOICES = frozenset({"auto", "none", "required"})
# What of a Messages API request goes on to the provider; its model is the user's.
_MESSAGES_PASSED = (
    "messages",
    "system",
    "tools",
    "tool_choice",
    "max_tokens",
    "temperature",
    "top_p",
    "top_k",
    "stop_sequences",
    "thinking",
)
# What a plain tool may say on the Messages API: the coding agent's own, nothing the provider runs
# (its web search, code execution or MCP servers).
_PLAIN_TOOL = frozenset({"type", "name", "description", "input_schema", "cache_control"})


def add_model_relay_routes(
    app: FastAPI,
    database: sqlite3.Connection,
    transport: OpenAITransport,
    effort: Effort,
    profile: str,
    clock: Callable[[], datetime],
) -> None:
    """Serve `POST /model-relay/<profile>/v1/responses` and `/v1/messages` on `app`;
    `RequireProfileToken` lets them through without the profile's token, and they check the job's
    own. Each call goes where `transport`, the profile's, sends a coding job's (`relayed`,
    `relayed_messages`), a Responses call at `effort`. Its calls are timed by `clock`, the
    engine's."""
    relay = _Relay(database, transport, effort, profile, clock)

    @app.post(PREFIX + "{named}" + SUFFIX)
    async def responses(named: str, request: Request) -> Response:
        return await relay.answer(named, request)

    @app.post(PREFIX + "{named}" + MESSAGES_SUFFIX)
    async def messages(named: str, request: Request) -> Response:
        return await relay.messages(named, request)


class _Relay:
    def __init__(
        self,
        database: sqlite3.Connection,
        transport: OpenAITransport,
        effort: Effort,
        profile: str,
        clock: Callable[[], datetime],
    ) -> None:
        self._database = database
        self._clock = clock
        self._transport = transport
        self._effort: Effort = effort
        self._profile = profile

    async def _asked(
        self, named: str, request: Request, needs: str
    ) -> tuple[Holder, dict[str, Any]] | Response:
        """The job's token holder and its streamed JSON request holding `needs`; else the
        refusal."""
        if named != self._profile:
            return _refused(404, "There is no model relay here.")
        token = presented_token(request.scope)
        held = coding_job_tokens.holder(self._database, token, now=self.now()) if token else None
        if held is None:
            return _refused(401, "This coding job's token isn't valid.")
        try:
            asked: object = json.loads(await request.body())
        except ValueError:
            return _refused(400, "The request isn't JSON.")
        if not isinstance(asked, dict) or needs not in asked:
            return _refused(400, f"The request needs its {needs}.")
        fields = cast(dict[str, Any], asked)
        if fields.get("stream") is not True:
            return _refused(400, "Only streamed calls are relayed.")
        return held, fields

    async def answer(self, named: str, request: Request) -> Response:
        taken = await self._asked(named, request, "input")
        if isinstance(taken, Response):
            return taken
        held, asked = taken
        if not _plain_functions(cast(dict[str, object], asked)):
            return _refused(400, "Only plain function tools are relayed.")
        route = self._transport.relayed()
        if isinstance(route, str):
            return _refused(503, route)
        if route.atlas_key and config.model_allowance_used_up():
            return _refused(402, ALLOWANCE_USED_UP)
        return await self._relayed(route, self._body(route, asked, held), held)

    async def messages(self, named: str, request: Request) -> Response:
        taken = await self._asked(named, request, "messages")
        if isinstance(taken, Response):
            return taken
        held, asked = taken
        if not _plain_tools(cast(dict[str, object], asked)):
            return _refused(400, "Only plain tools are relayed.")
        route = self._transport.relayed_messages()
        if isinstance(route, str):
            return _refused(503, route)
        body: dict[str, Any] = {key: asked[key] for key in _MESSAGES_PASSED if key in asked}
        body["model"] = route.model
        reservation = self._reserved(held, 0.0)
        if isinstance(reservation, Response):
            return reservation
        traced = self._begun(body, route.model, held)
        betas = request.headers.get("anthropic-beta")
        try:
            events = await route.client.messages.create(
                **body, stream=True, extra_headers={"anthropic-beta": betas} if betas else None
            )
        except anthropic.APIError as error:
            status = error.status_code if isinstance(error, anthropic.APIStatusError) else None
            return self._failed(reservation, traced, status, None, str(error))
        call = _MessagesCall(self, route, reservation, traced)
        return StreamingResponse(call.streamed(events), media_type="text/event-stream")

    def _reserved(
        self, held: Holder, estimate: float
    ) -> tuple[allowances.ExecutionAllowance, str] | None | Response:
        """The call's hold on the job's task's allowance; the refusal when it takes no more."""
        scope = allowances.execution_allowance.set(
            allowances.ExecutionAllowance(self._database, held.task_id)
        )
        try:
            return allowances.reserve(estimate)
        except allowances.AllowanceExceeded as refused:
            return _refused(403, str(refused))
        finally:
            allowances.execution_allowance.reset(scope)

    def _begun(self, body: dict[str, Any], model: str, held: Holder) -> traces.Begun | None:
        return traces.begin(
            self._database,
            body | {"stream": True},
            model=model,
            now=self.now(),
            coding_job_id=held.job_id,
        )

    def _failed(
        self,
        reservation: tuple[allowances.ExecutionAllowance, str] | None,
        traced: traces.Begun | None,
        status: int | None,
        code: str | None,
        said: str,
    ) -> Response:
        """A call the API refused before it streamed: its hold let go, its Trace failed."""
        allowances.settle(reservation, 0.0 if status is not None and status < 500 else None)
        traces.ended(
            traced,
            status="failed",
            output=traces.Output(),
            usage=Usage(),
            first_token_at=None,
            now=self.now(),
            error=(status, code, said),
        )
        return _refused(*_passed_on(status))

    def _body(self, route: RelayModel, asked: dict[str, Any], held: Holder) -> dict[str, Any]:
        api = route.api
        body: dict[str, Any] = {key: asked[key] for key in _PASSED if key in asked}
        body |= {
            "model": route.model,
            "store": False,
            "reasoning": {"effort": api.effort(self._effort)},
            "prompt_cache_key": f"{self._profile}:coding-job:{held.job_id}",
        }
        if api.encrypted_reasoning:
            body["include"] = ["reasoning.encrypted_content"]
        if api.user_ids:
            body["user"] = anonymous_id(self._profile)
        if api.reasoning_with_calls and isinstance(body["input"], list):
            body["input"] = _thought_leading_each_turn(body["input"])  # pyright: ignore[reportUnknownArgumentType] - its input is the coding agent's JSON
        return body

    async def _relayed(self, route: RelayModel, body: dict[str, Any], held: Holder) -> Response:
        reservation = self._reserved(held, _estimate(route, body))
        if isinstance(reservation, Response):
            return reservation
        traced = self._begun(body, route.model, held)
        try:
            events = await route.client.responses.create(**body, stream=True)
        except openai.APIError as error:
            status = error.status_code if isinstance(error, openai.APIStatusError) else None
            return self._failed(reservation, traced, status, error.code, str(error))
        call = _Call(self, route, reservation, traced)
        return StreamingResponse(call.streamed(events), media_type="text/event-stream")

    def now(self) -> float:
        return self._clock().timestamp()

    def recorded(self, model: str, usage: Usage, traced: traces.Begun | None) -> None:
        traced_call.last.set(traced.id if traced else None)
        record_usage(
            self._database, None, task="coding_job", model=model, usage=usage, now=self.now()
        )


def _estimate(route: RelayModel, body: dict[str, Any]) -> float:
    """The most the call may cost: its input at about three characters a token, uncached, and
    its whole answer and reasoning room."""
    answer = body.get("max_output_tokens") or _DEFAULT_ANSWER
    return route.price.bill(
        input_tokens=len(json.dumps(body.get("input"))) // 3,
        cached_tokens=0,
        cache_write_tokens=0,
        output_tokens=int(answer) + REASONING_HEADROOM_TOKENS,
        reasoning_tokens=0,
    ).cost_usd


def _usage(route: RelayModel, reported: ResponseUsage | None, created_at: float | None) -> Usage:
    """The call's usage, priced as the transport prices a run's (`OpenAITransport._usage`)."""
    if reported is None:
        return Usage()
    details = getattr(reported, "input_tokens_details", None)
    cached = getattr(details, "cached_tokens", None) or 0
    written = getattr(details, "cache_write_tokens", None) or 0
    output_details = getattr(reported, "output_tokens_details", None)
    return route.price.bill(
        input_tokens=reported.input_tokens - cached - written,
        cached_tokens=cached,
        cache_write_tokens=written,
        output_tokens=reported.output_tokens,
        reasoning_tokens=getattr(output_details, "reasoning_tokens", None) or 0,
        at=None if created_at is None else datetime.fromtimestamp(created_at, UTC),
    )


class _Call:
    """One relayed call's stream: each event sent on as it came, and, once it ends, its
    reservation settled, its Trace finished and its usage recorded."""

    def __init__(
        self,
        relay: _Relay,
        route: RelayModel,
        reservation: tuple[allowances.ExecutionAllowance, str] | None,
        traced: traces.Begun | None,
    ) -> None:
        self._relay = relay
        self._route = route
        self._reservation = reservation
        self._traced = traced

    async def streamed(
        self, events: openai.AsyncStream[ResponseStreamEvent]
    ) -> AsyncIterator[bytes]:
        usage, actual, text = Usage(), None, ""
        status: traces.CallStatus = "cut"
        first_token: float | None = None
        failure: tuple[int | None, str | None, str] | None = None
        try:
            async with events:
                async for event in events:
                    first_token = first_token or self._relay.now()
                    match event:
                        case ResponseTextDeltaEvent(delta=delta):
                            text += delta
                        case (
                            ResponseCompletedEvent(response=response)
                            | ResponseIncompleteEvent(response=response)
                        ):
                            usage = _usage(self._route, response.usage, response.created_at)
                            actual = usage.cost_usd
                            status = "answered" if event.type == "response.completed" else "failed"
                        case _:
                            pass
                    data = event.model_dump_json(exclude_unset=True)
                    yield f"event: {event.type}\ndata: {data}\n\n".encode()
        except openai.APIError as error:
            status, failure = "failed", (None, error.code, str(error))
            logger.warning("a coding job's model call failed as it streamed: %s", error)
        finally:
            # A job that hangs up mid-answer leaves the stream here: closed on this loop.
            await close_stream(events)
            allowances.settle(self._reservation, actual)
            traces.ended(
                self._traced,
                status=status,
                output=traces.Output(text=text),
                usage=usage,
                first_token_at=first_token,
                now=self._relay.now(),
                error=failure,
            )
            if actual is not None:
                self._relay.recorded(self._route.model, usage, self._traced)


class _MessagesCall:
    """One call through the Messages door: each event sent on as the provider sent it, and, once
    it ends, its reservation settled, its Trace finished and its usage recorded."""

    def __init__(
        self,
        relay: _Relay,
        route: MessagesRelay,
        reservation: tuple[allowances.ExecutionAllowance, str] | None,
        traced: traces.Begun | None,
    ) -> None:
        self._relay = relay
        self._route = route
        self._reservation = reservation
        self._traced = traced

    async def streamed(
        self, events: anthropic.AsyncStream[RawMessageStreamEvent]
    ) -> AsyncIterator[bytes]:
        started: anthropic.types.Usage | None = None
        output, text, usage, actual = 0, "", Usage(), None
        status: traces.CallStatus = "cut"
        first_token: float | None = None
        failure: tuple[int | None, str | None, str] | None = None
        try:
            async with events:
                async for event in events:
                    first_token = first_token or self._relay.now()
                    match event:
                        case RawMessageStartEvent(message=message):
                            started = message.usage
                        case RawContentBlockDeltaEvent(delta=TextDelta(text=delta)):
                            text += delta
                        case RawMessageDeltaEvent(usage=delta_usage):
                            output = delta_usage.output_tokens
                        case _:
                            pass
                    if event.type == "message_stop" and started is not None:
                        usage = self._route.price.bill(
                            input_tokens=started.input_tokens,
                            cached_tokens=started.cache_read_input_tokens or 0,
                            cache_write_tokens=started.cache_creation_input_tokens or 0,
                            output_tokens=output,
                            reasoning_tokens=0,
                        )
                        actual, status = usage.cost_usd, "answered"
                    data = event.model_dump_json(exclude_unset=True)
                    yield f"event: {event.type}\ndata: {data}\n\n".encode()
        except anthropic.APIError as error:
            status, failure = "failed", (None, None, str(error))
            logger.warning("a coding job's model call failed as it streamed: %s", error)
        finally:
            await events.close()
            allowances.settle(self._reservation, actual)
            traces.ended(
                self._traced,
                status=status,
                output=traces.Output(text=text),
                usage=usage,
                first_token_at=first_token,
                now=self._relay.now(),
                error=failure,
            )
            if actual is not None:
                self._relay.recorded(self._route.model, usage, self._traced)


def _plain_tools(asked: dict[str, object]) -> bool:
    """Whether every tool a Messages call offers is the coding agent's own, and the one it may
    force names no other."""
    tools = asked.get("tools", [])
    if not isinstance(tools, list):
        return False
    for tool in cast(list[object], tools):
        fields = cast(dict[str, object], tool) if isinstance(tool, dict) else {}
        if fields.get("type", "custom") != "custom" or not fields.keys() <= _PLAIN_TOOL:
            return False
    choice = asked.get("tool_choice", {"type": "auto"})
    kind = cast(dict[str, object], choice).get("type") if isinstance(choice, dict) else None
    return kind in ("auto", "any", "none", "tool")


def _plain_functions(asked: dict[str, object]) -> bool:
    """Whether every tool the call offers, and the one it may force, is a plain function."""
    tools = asked.get("tools", [])
    if not isinstance(tools, list):
        return False
    for tool in cast(list[object], tools):
        fields = cast(dict[str, object], tool) if isinstance(tool, dict) else {}
        if fields.get("type") != "function" or not fields.keys() <= _FUNCTION_TOOL:
            return False
    choice = asked.get("tool_choice", "auto")
    if isinstance(choice, dict):
        return cast(dict[str, object], choice).get("type") == "function"
    return choice in _CHOICES


def _thought_leading_each_turn(items: list[Any]) -> list[Any]:
    """`items` with a placeholder thought leading each assistant turn that doesn't open with one,
    ahead of its words and calls, as the harness sends its own (reasoning, message, calls):
    DeepSeek's thinking mode refuses an assistant turn sent back without its reasoning, whether
    it called a tool or only said something, and OpenCode keeps none it can resend
    (`ModelApi.reasoning_with_calls`)."""
    sent: list[Any] = []
    in_turn = False
    for position, item in enumerate(items):
        fields = cast(dict[str, Any], item) if isinstance(item, dict) else {}
        kind = fields.get("type")
        said = kind in (None, "message") and fields.get("role") == "assistant"
        if kind in ("reasoning", "function_call") or said:
            if not in_turn and kind != "reasoning":
                sent.append(placeholder_thought(f"item_{position}"))
            in_turn = True
        else:
            in_turn = False
        sent.append(item)
    return sent


def _passed_on(status: int | None) -> tuple[int, str]:
    """What the coding agent is told of an API's refusal: the API's own 4xx as it was, but a key
    or account the server must fix as unavailable (never as the job's token refused), and any
    other failure as a bad gateway."""
    if status in (401, 402, 403):
        return 503, "Atlas's model can't be called right now."
    if status is not None and 400 <= status < 500:
        return status, "The model refused the call."
    return 502, "The model didn't answer."


def _refused(status: int, message: str) -> JSONResponse:
    """A refusal in OpenAI's shape, which the coding agent's SDK reads."""
    return JSONResponse(
        {"error": {"message": message, "type": "atlas_model_relay", "code": status}},
        status_code=status,
    )
