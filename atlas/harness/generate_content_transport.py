"""Gemini's generateContent API's transport, for a user's own Gemini key
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md)."""

import asyncio
import json
import logging
import sqlite3
import time
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, cast
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx2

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
    UsedUpUntil,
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
    ToolCallDone,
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
from atlas.model_providers import BusyTries
from atlas.store import allowances, traces
from atlas.store.sessions import JsonObject, ToolCall
from atlas.store.usage import Usage

logger = logging.getLogger(__name__)

# Every Gemini model offered takes low, medium and high; none turns thinking off on Gemini 3 or 4.
_LEVELS: dict[Effort, str] = {
    "none": "low",
    "minimal": "low",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "xhigh": "high",
    "max": "high",
    "ultra": "high",
}
# Gemini signs a reply's first function call (else its words) and needs that signature back.
SIGNATURE = "thought_signature"
# What Google takes in place of a signature on a call it didn't make.
_UNSIGNED = "skip_thought_signature_validator"
_WITHHELD = frozenset(
    {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "LANGUAGE", "OTHER"}
)
_TOO_LONG = "exceeds the maximum number of tokens"
_TOO_LONG_FOR_USER = (
    "This conversation is too long for Atlas to take in at once. Start a new chat, or ask about "
    "a smaller part of it."
)
_CUT_OFF = "Atlas's reply was cut off before it finished."
_DECLINED = "The model declined to answer this. Try asking another way."
# A free tier's requests a day renew at midnight Pacific time.
_PACIFIC = ZoneInfo("America/Los_Angeles")
_RPC = "type.googleapis.com/google.rpc."


def contents_request(body: dict[str, Any], *, effort: Effort | None, summaries: bool) -> JsonObject:
    """The generateContent request saying what the Responses API body `body` says: its
    instructions as the system instruction, its input as alternating turns (developer notes as
    the user's, each turn's function results first), its tools, its JSON format and effort."""
    generation: JsonObject = {
        "maxOutputTokens": body["max_output_tokens"],
    }
    if effort is not None:
        thinking: JsonObject = {"thinkingLevel": _LEVELS[effort]}
        if summaries:
            thinking["includeThoughts"] = True
        generation["thinkingConfig"] = thinking
    match body.get("text"):
        case {"format": {"schema": schema}}:
            generation["responseMimeType"] = "application/json"
            generation["responseJsonSchema"] = schema
        case _:
            pass
    request: JsonObject = {
        "systemInstruction": {"parts": [{"text": body["instructions"]}]},
        "contents": _contents(cast(list[JsonObject], body["input"])),
        "generationConfig": generation,
    }
    tools = body.get("tools")
    if isinstance(tools, list) and tools:
        request["tools"] = [
            {
                "functionDeclarations": [
                    {
                        "name": tool["name"],
                        "description": tool.get("description") or "",
                        "parametersJsonSchema": tool["parameters"],
                    }
                    for tool in cast(list[JsonObject], tools)
                ]
            }
        ]
        if body.get("tool_choice") == "none":
            request["toolConfig"] = {"functionCallingConfig": {"mode": "NONE"}}
    return request


def _contents(items: list[JsonObject]) -> list[JsonObject]:
    signed: dict[str, str] = {}
    names: dict[str, str] = {}
    contents: list[JsonObject] = []
    for item in items:
        if item.get("type") == SIGNATURE:
            signed[str(item["call_id"])] = str(item["signature"])
            continue
        if item.get("type") == "function_call":
            names[str(item["call_id"])] = str(item["name"])
        for role, part in _parts_of(item, signed, names):
            if contents and contents[-1]["role"] == role:
                cast(list[JsonObject], contents[-1]["parts"]).append(part)
            else:
                contents.append({"role": role, "parts": [part]})
    for content in contents:
        parts = cast(list[JsonObject], content["parts"])
        if content["role"] == "user":
            content["parts"] = sorted(parts, key=lambda part: "functionResponse" not in part)
            continue
        calls = [part for part in parts if "functionCall" in part]
        if calls and not any("thoughtSignature" in call for call in calls):
            calls[0]["thoughtSignature"] = _UNSIGNED
    if contents and contents[0]["role"] != "user":
        contents.insert(0, {"role": "user", "parts": [{"text": "(continued)"}]})
    return contents


def _parts_of(
    item: JsonObject, signed: dict[str, str], names: dict[str, str]
) -> list[tuple[str, JsonObject]]:
    match item:
        case {"type": "message", "role": "assistant", "content": str() as text} if text:
            return [("model", _signed({"text": text}, signed.pop("", None)))]
        case {"type": "message", "role": "developer", "content": str() as text} if text:
            return [("user", {"text": f"[Atlas] {text}"})]
        case {"type": "message", "role": "user", "content": str() as text} if text:
            return [("user", {"text": text})]
        case {"type": "message", "role": "user", "content": list()}:
            given = cast(list[object], item["content"])
            return [("user", part) for each in given if (part := _user_part(each)) is not None]
        case {"type": "function_call", "call_id": str() as call_id, "name": str() as name}:
            call = {"id": call_id, "name": name, "args": _arguments(item.get("arguments"))}
            return [("model", _signed({"functionCall": call}, signed.pop(call_id, None)))]
        case {"type": "function_call_output", "call_id": str() as call_id}:
            said = {
                "id": call_id,
                "name": names.get(call_id, ""),
                "response": {"output": item["output"]},
            }
            return [("user", {"functionResponse": said})]
        case _:
            return []


def _signed(part: JsonObject, signature: str | None) -> JsonObject:
    return part if signature is None else {**part, "thoughtSignature": signature}


def _user_part(part: object) -> JsonObject | None:
    match part:
        case {"type": "input_text", "text": str() as text} if text:
            return {"text": text}
        case {"type": "input_image", "image_url": str() as url} if url.startswith("data:"):
            media, _, data = url.removeprefix("data:").partition(";base64,")
            return {"inlineData": {"mimeType": media, "data": data}}
        case _:
            return None


def _arguments(arguments: object) -> JsonObject:
    try:
        given: object = json.loads(str(arguments)) if arguments else {}
    except json.JSONDecodeError:
        given = {}
    return cast(JsonObject, given) if isinstance(given, dict) else {}


class GenerateContentTransport:
    """Calls one Gemini model through generateContent with the user's key, in its
    `x-goog-api-key` header, sending the whole history each time."""

    reports_events = True

    def __init__(
        self,
        http: httpx2.AsyncClient,
        *,
        key: str,
        base_url: str,
        shape: Any,
        model: str,
        price: Price,
        budget: int,
        database: sqlite3.Connection | None,
        name: str,
        clock: Callable[[], datetime],
        busy_tries: BusyTries | None = None,
    ) -> None:
        """`shape` is a Responses API transport of the same model, which writes the body this
        one says again; `name` is the provider as the user knows it; `clock` dates a day's
        quota; `busy_tries` goes on the error of a model too busy to answer."""
        self.model = model
        self._http = http
        self._key = key
        self._address = f"{base_url}/models/{model}:streamGenerateContent?alt=sse"
        self._shape = shape
        self._price = price
        self._budget = budget
        self._database = database
        self._name = name
        self._clock = clock
        self._busy_tries = busy_tries
        self._effort_mode: EffortMode = "full"

    def usable_tokens(self, answer_tokens: int, reasoning_tokens: int) -> int:
        return self._budget - answer_tokens - reasoning_tokens

    def compaction_cap(self) -> int | None:
        """Upper bound on compaction threshold when backed by a local model server; else None."""
        cap = getattr(self._shape, "compaction_cap", None)
        return cast(int | None, cap()) if callable(cap) else None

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
        ModelReply. Raises ModelError; ModelNotSetUp when Google refuses the key; ContextOverflow
        for a request longer than the model's window."""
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
                    "%s refused thinking level for %s; falling back to %s: %s",
                    self._name,
                    self.model,
                    fallback,
                    refused,
                )
                self._effort_mode = fallback

    async def _stream(self, request: ModelRequest, heard: Heard) -> AsyncGenerator[StreamPart]:
        summaries = request.reasoning_summary != "none"
        chosen_effort = effective_effort(request.effort, self._effort_mode)
        sent = contents_request(
            self._shape.responses_body(request), effort=chosen_effort, summaries=summaries
        )
        headroom = reasoning_headroom(chosen_effort or "none", REASONING_HEADROOM_TOKENS)
        if input_tokens(request) > self.usable_tokens(request.answer_tokens, headroom):
            raise InputTooLarge(_TOO_LONG_FOR_USER)
        limits = Limits.of(config.execution_policy(), quiet_thinking=True)
        reservation = allowances.reserve(
            0.0, profile=allowances.of_profile(self._database, self._clock)
        )
        started = time.time()  # noqa: TID251 - a Trace's times are the real clock's
        traced = traces.begin(
            self._database,
            {"model": self.model, **sent},
            model=self.model,
            now=started,
            runs_own=request.runs_own,
        )
        reading = _Reading()
        failure: tuple[int | None, str | None, str] | None = None
        first_token: float | None = None
        ending: traces.CallStatus = "cut"
        try:
            if traced is not None:
                yield CallTraced(traced.id)
            async with self._http.stream(
                "POST", self._address, headers={"x-goog-api-key": self._key}, json=sent
            ) as answer:
                if answer.status_code >= 400:
                    said = _said(await answer.aread())
                    failure = (answer.status_code, _code(said), self._logged(said))
                    if (
                        answer.status_code == 400
                        and chosen_effort is not None
                        and refuses_effort(str(said.get("message") or ""))
                    ):
                        raise EffortRefused(plainly(400), status=400)
                    raise self._refused(answer.status_code, said)
                first = limits.first_token if summaries else limits.longest
                async for chunk in _watched(answer.aiter_lines(), first, limits.longest, heard):
                    if first_token is None:
                        first_token = time.time()  # noqa: TID251 - measures how long a real call took
                    if isinstance(error := chunk.get("error"), dict):
                        said = cast(JsonObject, error)
                        status = int(cast(Any, said.get("code") or 500))
                        failure = (status, _code(said), self._logged(said))
                        raise self._refused(status, said)
                    for part in reading.read(chunk):
                        yield part
            for part in reading.thought_ended():
                yield part
            if (problem := self._finish_problem(reading)) is not None:
                failure, error = problem
                raise error
            reply = replace(
                reading.reply(self.model),
                usage=self._usage(reading.used),
                call_id=traced.id if traced else None,
            )
            ending = "answered"
            allowances.settle(reservation, 0.0)
            yield reply
        except TimeoutError as error:
            failure = (None, "stalled", f"{self._name} sent nothing for {limits.longest:g} s")
            raise ModelTooSlow() from error
        except httpx2.HTTPError as error:
            failure = (None, "unreached", f"{self._name} couldn't be reached")
            raise ModelError(plainly(None), retryable=True) from error
        finally:
            if ending != "answered":
                allowances.settle(reservation, 0.0)
            traces.ended(
                traced,
                status="failed" if failure else ending,
                output=traces.Output(
                    reading.text,
                    [(call.call_id, call.name, call.arguments) for call in reading.calls],
                    len(reading.signatures),
                    reading.thoughts,
                ),
                usage=self._usage(reading.used),
                first_token_at=first_token,
                now=time.time(),  # noqa: TID251 - a Trace's times are the real clock's
                error=failure,
            )

    def _finish_problem(
        self, reading: "_Reading"
    ) -> tuple[tuple[int | None, str | None, str], ModelError] | None:
        match reading.finish:
            case None if reading.blocked:
                return (
                    (None, "refusal", f"{self._name} withheld it"),
                    ModelError(_DECLINED, retryable=False),
                )
            case None:
                return (
                    (None, "incomplete", f"{self._name} ended before finishing"),
                    ModelError(plainly(None), retryable=True),
                )
            case "MAX_TOKENS":
                return (
                    (None, "incomplete:max_output_tokens", f"{self._name} stopped it"),
                    OutputLimitReached(_CUT_OFF),
                )
            case str() as why if why in _WITHHELD or reading.blocked:
                return (
                    (None, "refusal", f"{self._name} withheld it: {why}"),
                    ModelError(_DECLINED, retryable=False),
                )
            case "MALFORMED_FUNCTION_CALL" | "UNEXPECTED_TOOL_CALL" as why:
                return (
                    (None, why.lower(), f"{self._name} wrote a call it couldn't finish"),
                    ModelError(plainly(500), retryable=True),
                )
            case _:
                return None

    def _usage(self, reported: JsonObject) -> Usage:
        cached = int(reported.get("cachedContentTokenCount", 0))
        thoughts = int(reported.get("thoughtsTokenCount", 0))
        return self._price.bill(
            input_tokens=int(reported.get("promptTokenCount", 0)) - cached,
            cached_tokens=cached,
            cache_write_tokens=0,
            output_tokens=int(reported.get("candidatesTokenCount", 0)) + thoughts,
            reasoning_tokens=thoughts,
        )

    def _logged(self, said: JsonObject) -> str:
        return f"{self._name} error: {str(said.get('message') or '')[:2000]}"

    def _refused(self, status: int, said: JsonObject) -> ModelError:
        if _refuses_key(status, said) or status in (401, 403):
            return ModelNotSetUp(plainly(401), cause=f"{self._name} refused the key", status=401)
        if status == 429:
            return self._limited(said)
        if status == 400 and _TOO_LONG in str(said.get("message") or ""):
            return ContextOverflow(_TOO_LONG_FOR_USER, status=status)
        if status == 503:
            return ModelError(
                f"{self._name}'s {self.model} is too busy to answer right now. Try again in a"
                f" moment, or choose another {self._name} model in Settings › Language.",
                status=status,
                busy_tries=self._busy_tries,
            )
        return ModelError(plainly(status), status=status)

    def _limited(self, said: JsonObject) -> ModelError:
        details = _details(said)
        violations = _violations(said)
        if _no_allowance(violations):
            return ModelNotSetUp(
                f"{self._name}'s free tier doesn't include {self.model}. Choose another"
                f" {self._name} model in Settings › Language, or turn on billing for your key in"
                " Google AI Studio.",
                cause=f"{self._name}'s free tier has no allowance for {self.model}",
                status=429,
            )
        quotas = [str(violation.get("quotaId") or "") for violation in violations]
        if any("PerDay" in quota for quota in quotas):
            now = self._clock()
            renews = _next_pacific_midnight(now)
            wait = (renews - now).total_seconds()
            hours = max(1, round(wait / 3600))
            return UsedUpUntil(
                f"Your free {self._name} allowance for {self.model} is used up for today. It"
                f" renews at midnight Pacific time, in about {hours} hour{'s' * (hours != 1)}."
                f" Until then, choose another {self._name} model in Settings › Language.",
                resets_at=renews.timestamp(),
                now=now.timestamp(),
            )
        delays = [
            str(detail.get("retryDelay") or "")
            for detail in details
            if detail.get("@type") == f"{_RPC}RetryInfo"
        ]
        return ModelError(
            f"{self._name}'s free tier takes only so many calls a minute, and Atlas reached it."
            " Try again in a minute.",
            status=429,
            retryable=True,
            retry_after=next((_seconds(delay) for delay in delays if _seconds(delay)), None),
        )


def _violations(said: JsonObject) -> list[JsonObject]:
    return [
        violation
        for detail in _details(said)
        if detail.get("@type") == f"{_RPC}QuotaFailure"
        for violation in cast(list[JsonObject], detail.get("violations") or [])
    ]


def _no_allowance(violations: list[JsonObject]) -> bool:
    # Google answers a model its free tier doesn't include with every quota at once, none with a
    # value ("limit: 0"): no wait renews it, so the user must choose.
    return bool(violations) and all(str(v.get("quotaValue") or "0") == "0" for v in violations)


def free_tier_excludes(status: int, content: bytes) -> bool:
    """Whether Google's answer, `content` with `status`, says the key's free tier doesn't
    include the model at all, rather than that its allowance for now is used up."""
    return status == 429 and _no_allowance(_violations(_said(content)))


def refuses_key(status: int, content: bytes) -> bool:
    """Whether Google's answer, `content` with `status`, refuses the key itself: a 400 whose
    ErrorInfo says `API_KEY_INVALID` (a key never made, deleted or mistyped), as Google answers
    one rather than with a 401."""
    return _refuses_key(status, _said(content))


def _refuses_key(status: int, said: JsonObject) -> bool:
    return status == 400 and any(
        detail.get("reason") == "API_KEY_INVALID"
        for detail in _details(said)
        if detail.get("@type") == f"{_RPC}ErrorInfo"
    )


class _Reading:
    """One reply as its chunks come: its words, thoughts, calls and signatures."""

    def __init__(self) -> None:
        self._text_parts: list[str] = []
        self.thoughts: list[str] = []
        self.calls: list[ToolCall] = []
        self.signatures: list[JsonObject] = []
        self.used: JsonObject = {}
        self.finish: str | None = None
        self.blocked = False
        self._thought: list[str] | None = None

    @property
    def text(self) -> str:
        if len(self._text_parts) > 1:
            self._text_parts = ["".join(self._text_parts)]
        return self._text_parts[0] if self._text_parts else ""

    def read(self, chunk: JsonObject) -> list[StreamPart]:
        if isinstance(used := chunk.get("usageMetadata"), dict):
            self.used = cast(JsonObject, used)
        feedback = chunk.get("promptFeedback")
        if isinstance(feedback, dict) and cast(JsonObject, feedback).get("blockReason"):
            self.blocked, self.finish = True, str(cast(JsonObject, feedback)["blockReason"])
        found: list[StreamPart] = []
        for candidate in cast(list[JsonObject], chunk.get("candidates") or [])[:1]:
            content = cast(JsonObject, candidate.get("content") or {})
            for part in cast(list[JsonObject], content.get("parts") or []):
                found += self._part(part)
            if candidate.get("finishReason"):
                self.finish = str(candidate["finishReason"])
        return found

    def thought_ended(self) -> list[StreamPart]:
        if self._thought is None:
            return []
        thought, self._thought = "".join(self._thought), None
        self.thoughts.append(thought)
        return [ReasoningThought(thought)] if thought else []

    def reply(self, model: str) -> ModelReply:
        return ModelReply(
            model,
            self.text,
            reasoning_items=list(self.signatures),
            tool_calls=list(self.calls),
            truncated=self.finish == "MAX_TOKENS",
        )

    def _part(self, part: JsonObject) -> list[StreamPart]:
        if part.get("thought"):
            chunk_text = str(part.get("text") or "")
            if self._thought is None:
                self._thought = [chunk_text]
                return [ReasoningStarted()]
            self._thought.append(chunk_text)
            return []
        found = self.thought_ended()
        call = part.get("functionCall")
        if isinstance(call, dict):
            given = cast(JsonObject, call)
            call_id = str(given.get("id") or f"call_{uuid4().hex}")
            arguments = json.dumps(given.get("args") or {}, separators=(",", ":"))
            done = ToolCall(call_id, str(given.get("name") or ""), arguments)
            self.calls.append(done)
            found += self._signature(part, call_id)
            return [*found, ToolCallDone(done)]
        if text := str(part.get("text") or ""):
            self._text_parts.append(text)
            found.append(TextDelta(text))
        return [*found, *self._signature(part, "")]

    def _signature(self, part: JsonObject, call_id: str) -> list[StreamPart]:
        signature = part.get("thoughtSignature")
        if not isinstance(signature, str) or not signature:
            return []
        item: JsonObject = {"type": SIGNATURE, "call_id": call_id, "signature": signature}
        self.signatures.append(item)
        return [ReasoningDone(item)]


async def _watched(
    lines: AsyncIterator[str], first: float, longest: float, heard: Heard
) -> AsyncIterator[JsonObject]:
    wait = first
    while True:
        try:
            async with asyncio.timeout(wait):
                line = await anext(lines)
        except StopAsyncIteration:
            return
        if not line.startswith("data:"):
            continue
        payload = line.removeprefix("data:").strip()
        if not payload or payload == "[DONE]":
            continue
        wait = longest
        try:
            parsed: object = json.loads(payload)
        except ValueError as error:
            raise ModelError(plainly(500), retryable=True) from error
        if not isinstance(parsed, dict):
            raise ModelError(plainly(500), retryable=True)
        chunk = cast(JsonObject, parsed)
        if heard is not None:
            heard("thinking" if _thinking(chunk) else "idle")
        yield chunk


def _thinking(chunk: JsonObject) -> bool:
    candidates = cast(list[JsonObject], chunk.get("candidates") or [])
    content = cast(JsonObject, candidates[0].get("content") or {}) if candidates else {}
    return any(part.get("thought") for part in cast(list[JsonObject], content.get("parts") or []))


def _code(said: JsonObject) -> str | None:
    code = said.get("status")
    return str(code) if code else None


def _said(content: bytes) -> JsonObject:
    try:
        answered: object = json.loads(content)
    except ValueError:
        return {"message": content[:2000].decode(errors="replace")}
    if isinstance(answered, list) and answered:
        answered = cast(list[object], answered)[0]
    error = cast(JsonObject, answered).get("error") if isinstance(answered, dict) else None
    return cast(JsonObject, error) if isinstance(error, dict) else {}


def _details(said: JsonObject) -> list[JsonObject]:
    details = said.get("details")
    return [
        cast(JsonObject, each)
        for each in cast(list[object], details if isinstance(details, list) else [])
        if isinstance(each, dict)
    ]


def _seconds(delay: str) -> float | None:
    try:
        return float(delay.removesuffix("s")) if delay.endswith("s") else None
    except ValueError:
        return None


def _next_pacific_midnight(now: datetime) -> datetime:
    local = now.astimezone(_PACIFIC)
    return datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), _PACIFIC)
