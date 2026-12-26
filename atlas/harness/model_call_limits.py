"""A model call's time limits, the same on every model API: how long its connection may stay
silent (before the model begins answering, after, and while it thinks without a word), and the
wait a refusing API asked for."""

import asyncio
import logging
from collections import Counter
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Literal, cast

import httpx2
import openai
from openai.types.responses import (
    ResponseCompletedEvent,
    ResponseOutputItemAddedEvent,
    ResponseOutputItemDoneEvent,
    ResponseReasoningItem,
    ResponseStreamEvent,
    ResponseTextDeltaEvent,
)

from atlas.config import ExecutionPolicy

logger = logging.getLogger(__name__)

# How long a finished answer waits for the end of its body, which comes with the answer or just
# after it. A server that keeps it back this many times in a row isn't waited for again.
READ_OUT_SECONDS = 0.1
READ_OUT_TRIES = 5
_kept_back: Counter[str] = Counter()

FIRST_TOKEN = (ResponseTextDeltaEvent, ResponseOutputItemAddedEvent)

type Silence = Literal["first-token", "idle", "thinking"]

type Heard = Callable[[Silence], None] | None


@dataclass(frozen=True)
class Limits:
    """The seconds a call's connection may stay silent, by what the model is doing. Silent means
    nothing heard on it: no event and no keep-alive line (DeepSeek sends `: keep-alive` while a
    request waits for the model, api-docs.deepseek.com/quick_start/rate_limit)."""

    first_token: float
    idle: float
    # Set while a reasoning item is open on an API that keeps its thinking to itself (OpenAI); None
    # for one that streams it (DeepSeek, Kimi), where silence is a stall.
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
    """The silence the call is in and the timer on it. DeepSeek keeps a queued request alive with
    keep-alive lines for up to 10 minutes."""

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
        self._chunks = aiter(stream)
        self._heard = heard

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._chunks:
            self._heard()
            yield chunk

    async def read_out(self, server: str) -> None:
        """Read what follows a finished answer, unparsed: a connection closed before the end of
        its response can't take the next call. Nothing here can change or fail the answer."""
        if _kept_back[server] >= READ_OUT_TRIES:
            return
        try:
            async with asyncio.timeout(READ_OUT_SECONDS):
                async for _ in self._chunks:
                    pass
        except TimeoutError:
            _kept_back[server] += 1
        except Exception as error:  # noqa: BLE001 - the answer is already given
            logger.debug("a finished answer's connection broke before its end: %s", error)
        else:
            del _kept_back[server]

    async def aclose(self) -> None:
        await self._stream.aclose()


async def watched(
    events: openai.AsyncStream[ResponseStreamEvent],
    limits: Limits,
    *,
    begin_by: float | None = None,
    on_event: Heard = None,
) -> AsyncGenerator[ResponseStreamEvent]:
    """`events` as they come, raising Stalled when the model hasn't begun answering (`FIRST_TOKEN`)
    by `begin_by` (loop time; by default `limits.first_token` from now), or when the connection
    stays silent past `limits` after, or while it thinks quietly. Call it before reading
    `events`."""
    watch = _Watch(limits, begin_by)
    response, body, event = events.response, None, None
    if isinstance(response.stream, httpx2.AsyncByteStream):
        response.stream = body = _Heard(response.stream, watch.heard)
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
        try:
            if body is not None and isinstance(event, ResponseCompletedEvent):
                await body.read_out(response.url.netloc.decode())
        finally:
            await close_stream(events)


async def close_stream(events: openai.AsyncStream[ResponseStreamEvent]) -> None:
    """Close the generator openai reads `events` through, here, on the loop that runs it. The SDK's
    stream stops at `[DONE]` without closing the readers below it, leaving them to the garbage
    collector."""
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
