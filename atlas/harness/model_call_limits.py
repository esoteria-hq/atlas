"""A model call's time limits, the same on every model API: how long its connection may stay
silent (before the model begins answering, after, and while it thinks without a word), and the
wait a refusing API asked for."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Literal, cast

import httpx2
import openai
from openai.types.responses import (
    ResponseOutputItemAddedEvent,
    ResponseOutputItemDoneEvent,
    ResponseReasoningItem,
    ResponseStreamEvent,
    ResponseTextDeltaEvent,
)

from atlas.config import ExecutionPolicy

# The events that mean the model has begun answering: its first token, reasoning or words.
FIRST_TOKEN = (ResponseTextDeltaEvent, ResponseOutputItemAddedEvent)

# Which silence ran out: waiting for the model to begin, between events after, or while it
# thought without streaming its thoughts.
type Silence = Literal["first-token", "idle", "thinking"]

# Told of each event a model call's stream sends, with the silence the call is in after it; None
# when nobody listens.
type Heard = Callable[[Silence], None] | None


@dataclass(frozen=True)
class Limits:
    """The seconds a call's connection may stay silent, by what the model is doing. Silent means
    nothing heard on it: no event and no keep-alive line (DeepSeek sends `: keep-alive` while a
    request waits for the model, api-docs.deepseek.com/quick_start/rate_limit)."""

    first_token: float
    idle: float
    # While a reasoning item is open on an API that keeps its thinking to itself (OpenAI: its
    # summaries come now and then, or never once refused); None for an API that streams its
    # thinking as it goes (DeepSeek's reasoning text, Kimi's summary), where silence is a stall.
    thinking: float | None

    @classmethod
    def of(
        cls, policy: ExecutionPolicy, *, quiet_thinking: bool, own_server: bool = False
    ) -> "Limits":
        """The policy's limits; a model that keeps its thinking to itself gets the thinking limit
        while it reasons, and one on the user's own server the server's longer waits."""
        first, idle = policy.model_first_token_seconds, policy.model_idle_seconds
        if own_server:
            first, idle = policy.model_server_first_token_seconds, policy.model_server_idle_seconds
        return cls(first, idle, policy.model_thinking_seconds if quiet_thinking else None)

    def of_silence(self, silence: Silence) -> float:
        match silence:
            case "first-token":
                return self.first_token
            case "idle":
                return self.idle
            case "thinking":
                return self.idle if self.thinking is None else self.thinking

    @property
    def longest(self) -> float:
        return max(self.first_token, self.idle, self.thinking or 0)

    def begin_by(self) -> float:
        """The loop time a call sent now must have its model begin answering by: one deadline
        from sending, the wait for the response included (`_Watch`)."""
        # real clock: a model call's time limit
        return asyncio.get_running_loop().time() + self.first_token


class Stalled(TimeoutError):
    """The API's connection stayed silent past its limit (`which`)."""

    def __init__(self, which: Silence) -> None:
        super().__init__(which)
        self.which: Silence = which


class _Watch:
    """The silence the call is in and the timer on it. Until the model begins answering, the
    timer is a deadline from sending that nothing heard moves: DeepSeek keeps a request queued
    for the model alive with keep-alive lines for up to 10 minutes, and a chat sat on one for 5
    (live 2026-11-07), so only the model beginning ends that wait. After, anything
    heard puts the timer back."""

    def __init__(self, limits: Limits, begin_by: float | None) -> None:
        self.limits = limits
        self.silence: Silence = "first-token"
        self.timer: asyncio.Timeout | None = None
        self._clock = asyncio.get_running_loop()
        self._begin_by = limits.begin_by() if begin_by is None else begin_by

    @property
    def allowed(self) -> float:
        return self.limits.of_silence(self.silence)

    @property
    def deadline(self) -> float:
        """The loop time the wait for the next event runs out."""
        if self.silence == "first-token":
            return self._begin_by
        return self._clock.time() + self.allowed  # real clock: a model call's time limit

    def heard(self) -> None:
        if self.silence == "first-token":
            return
        if self.timer is not None and not self.timer.expired():
            # real clock: a model call's time limit
            self.timer.reschedule(self._clock.time() + self.allowed)

    def after(self, event: ResponseStreamEvent) -> None:
        match event:
            case ResponseOutputItemAddedEvent(item=ResponseReasoningItem()) if (
                self.limits.thinking is not None
            ):
                self.silence = "thinking"
            case ResponseOutputItemDoneEvent(item=ResponseReasoningItem()):
                self.silence = "idle"
            case _ if self.silence == "first-token" and isinstance(event, FIRST_TOKEN):
                self.silence = "idle"
            case _:
                pass


class _Heard(httpx2.AsyncByteStream):
    """A response's bytes as they come, each telling the watch the connection isn't silent."""

    def __init__(self, stream: httpx2.AsyncByteStream, heard: Callable[[], None]) -> None:
        self._stream = stream
        self._heard = heard

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._stream:
            self._heard()
            yield chunk

    async def aclose(self) -> None:
        await self._stream.aclose()


async def watched(
    events: openai.AsyncStream[ResponseStreamEvent],
    limits: Limits,
    *,
    begin_by: float | None = None,
    on_event: Heard = None,
) -> AsyncGenerator[ResponseStreamEvent]:
    """`events` as they come, raising Stalled when the model hasn't begun answering
    (`FIRST_TOKEN`) by `begin_by` (loop time; by default `limits.first_token` from now), or when
    the connection stays silent past `limits` after, or while it thinks quietly. After it begins,
    anything heard counts, an event or a keep-alive line. Only the wait is timed, never what the
    caller does with an event. `on_event` is told the silence the call is in after each event
    (never a keep-alive line, which is a model still waiting to begin). Call it before reading
    `events`."""
    watch = _Watch(limits, begin_by)
    response = events.response
    if isinstance(response.stream, httpx2.AsyncByteStream):
        response.stream = _Heard(response.stream, watch.heard)
    try:
        while True:
            try:
                async with asyncio.timeout_at(watch.deadline) as watch.timer:
                    event = await anext(events)
            except StopAsyncIteration:
                return
            except TimeoutError as error:
                raise Stalled(watch.silence) from error
            finally:
                watch.timer = None
            watch.after(event)
            if on_event is not None:
                on_event(watch.silence)
            yield event
    finally:
        await close_stream(events)


async def close_stream(events: openai.AsyncStream[ResponseStreamEvent]) -> None:
    """Close the generator openai reads `events` through, here, on the loop that runs it. It
    holds its stream in a cycle with itself and stops at `[DONE]` without closing the readers
    below it (httpx's response bytes among them), so a call that ends, breaks or is cancelled
    left them all for the garbage collector, which finalized them from whatever thread it ran on
    and once crashed a test process (ESO-324). Closed, its readers are freed and closed here too."""
    reader = events._iterator  # pyright: ignore[reportPrivateUsage] - openai offers no public close for its reader, only for the response
    # Typed as an iterator, made by an async generator function (its `__stream__`).
    await cast(AsyncGenerator[ResponseStreamEvent], reader).aclose()


def asked_wait(error: openai.APIError) -> float | None:
    """The seconds a refusing API asked Atlas to wait (`retry-after-ms`, or `retry-after` in
    seconds or as a date); None when it didn't say."""
    if not isinstance(error, openai.APIStatusError):
        return None
    headers = error.response.headers
    try:
        if (milliseconds := headers.get("retry-after-ms")) is not None:
            return max(float(milliseconds) / 1000, 0.0)
        if (seconds := headers.get("retry-after")) is None:
            return None
        if seconds.strip().replace(".", "", 1).isdigit():
            return float(seconds)
        return max((parsedate_to_datetime(seconds) - datetime.now(UTC)).total_seconds(), 0.0)  # noqa: TID251 - an outside server's time, read against real time
    except (TypeError, ValueError):
        return None
