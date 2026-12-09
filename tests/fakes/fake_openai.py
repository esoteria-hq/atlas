"""Scripted fake of OpenAI's Responses API, served to the real openai SDK in-process.

The fake is an httpx2 transport, so there is no network and no port: `fake.client()` returns an
`AsyncOpenAI` wired to it. Each request takes the next scripted answer, streamed or not as the
request asks, and `fake.requests` records every request body in order.

    fake.reply("Hel", "lo")                                # one message, two text deltas
    fake.reply(Reasoning("enc-1"), ToolCall("UpdateMemory", {"action": "write"}))
    fake.reply(ToolCall("PublishResultCard", lambda body: {...}))  # args from the request answered
    fake.reply("Done.", usage=Usage(input_tokens=250_000, cached_tokens=1_024))
    fake.reply('{"title": "Acme"}', when=lambda body: body["reasoning"]["effort"] == "none")
    fake.fail(400, "context_length_exceeded")              # or fake.fail(500)
    fake.fail(429, headers={"retry-after": "30"})          # a busy API saying how long to wait
    fake.reply("Acme renews in", incomplete="max_output_tokens")  # stopped at its output limit
    fake.reply("Acme renews in", cut=True)                 # the stream ends with no last event
    hold = Hold()
    fake.reply("Hel", hold, "lo")                          # the stream stops at the hold until
    hold.wait_reached(); ...; hold.release()               # the test releases it
    fake.reply(Reasoning("enc-1", hold=hold))              # stops while the item is unfinished
    fake.reply("Done.", closing=hold)                      # closing the finished reply waits
    fake.reply("Acme", Quiet(2), " renews.")               # two seconds with nothing sent
    fake.reply(Quiet(2, keep_alive=0.1), "Acme.")          # sending only `: keep-alive` lines
    fake.reply(Reasoning("enc-1", hold=Quiet(2)), "Acme.") # thinking two seconds without a word
    fake.reply({"kind": "personal"})                       # structured output: the JSON as text
    fake.late(11, when=lambda body: ...)                   # that request arrives 11 s late
    fake.play(lambda body: ("Done.",) if ... else None)    # a player answers what it has parts for

A reply's parts stream in order. Consecutive strings (and JSON objects, sent as their JSON) are
deltas of one assistant message; a Reasoning or ToolCall ends that message and adds its own
output item. A request asking for strict structured output (`text.format` of type `json_schema`)
is answered only by a scripted text that fits its schema, as OpenAI's strict mode guarantees;
one that doesn't gets a 400 with code `scripted_reply_off_schema` saying why, unless it is
scripted `off_schema=True`: a provider that doesn't keep to strict mode (DeepSeek) sends it.

A Subagent's answer waits on a hold the test releases once Atlas's turn has ended, or a test
waiting for its report turn fails (`tests/fakes/report_turns.py`).

A player (`fake.play`) is given every request and answers each it returns parts for, ahead of the
script: a fixture's model that reads the conversation and acts on what it finds there, as a model
does, where a queue of replies would have to guess the order runs call in.

A reply routed with `when` answers the first request it matches, ahead of unrouted replies, which
answer the rest first in, first out. A request nothing was scripted for gets a 400 with code
`unscripted_request`. Scripting an unrouted reply or failure first calls `fake.settle` when it is
set (the `fake_openai` fixture sets it to `tests/fakes/runs_due.py`'s), which waits for the runs
already due to call the model, so a run woken late never takes a reply meant for the next request.
A routed one goes only to the request it matches, so it waits for nothing.

Side calls are the requests the engine makes beside a run, such as titles; `FakeOpenAI(side_calls=
matcher)` says which they are. A side call takes only replies routed to it, never an unrouted one
meant for a run, and is recorded in `fake.side_requests` instead of `fake.requests`, so a test about
runs never sees it.

A run's call starts with its session context, a developer message before the history, and ends
with the Task note, a developer message after it: `conversation(body)` is the input without
either, `task_note(body)` the note's text.
"""

import asyncio
import itertools
import json
import re
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from time import monotonic
from typing import Any, cast

import httpx2
from openai import AsyncOpenAI

from atlas.harness.session_context import OPEN as SESSION_CONTEXT
from tests.fakes import report_turns
from tests.fakes.holds import Hold, Quiet
from tests.fakes.schema_fit import misfit
from tests.fakes.side_calls import is_side_call, matches_ambient_decision

type Json = dict[str, Any]


@dataclass(frozen=True)
class Reasoning:
    """A reasoning item; its encrypted content is returned only when the request includes it.

    With a `hold`, the stream waits there after the item starts and before it is done, as while
    the model is still reasoning.
    """

    encrypted_content: str
    hold: "Hold | Quiet | None" = None
    # The summary parts it streams, as OpenAI words them ("**Heading**\n\nWhat it weighs"), only
    # when the request asks for summaries.
    summary: tuple[str, ...] = ()
    # Kimi's: the summary is the reasoning itself, streamed whether asked for or not, and nothing
    # comes encrypted.
    plain: bool = False
    # DeepSeek's: the summary's texts stream as the reasoning's own text (reasoning_text content
    # parts), whether asked for or not, with no summary and nothing encrypted.
    as_text: bool = False


@dataclass(frozen=True)
class ToolCall:
    """A function call. A `str` arguments is sent verbatim, so a test can send malformed JSON; a
    callable is given the request it answers, so the call can name an id an earlier tool returned
    (`tests/api/open_item_cards.py`). `chunks` streams raw argument deltas (with optional Holds)
    instead of one delta event."""

    name: str
    arguments: Json | str | Callable[[Json], Json] = field(default_factory=dict[str, Any])
    call_id: str | None = None
    chunks: tuple[str | Hold, ...] = ()


type Part = str | Json | Reasoning | ToolCall | Hold | Quiet


@dataclass(frozen=True)
class Usage:
    """Token counts reported for one reply, mapped one-to-one onto the API's usage object."""

    input_tokens: int = 100
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 20
    reasoning_tokens: int = 0

    def to_json(self) -> Json:
        return {
            "input_tokens": self.input_tokens,
            "input_tokens_details": {
                "cached_tokens": self.cached_tokens,
                "cache_write_tokens": self.cache_write_tokens,
            },
            "output_tokens": self.output_tokens,
            "output_tokens_details": {"reasoning_tokens": self.reasoning_tokens},
            "total_tokens": self.input_tokens + self.output_tokens,
        }


@dataclass(frozen=True)
class _Reply:
    parts: tuple[Part, ...]
    usage: Usage
    # Closing the response waits here, after its last event: a connection slow to close.
    closing: Hold | None = None
    # Why OpenAI stopped the reply before finishing it (`max_output_tokens`): it ends with
    # response.incomplete, not response.completed.
    incomplete: str | None = None
    # The stream ends after its parts with neither: a connection dropped mid-reply.
    cut: bool = False
    # Sent as scripted though it breaks the request's strict schema, as a provider that doesn't
    # keep to strict mode can.
    off_schema: bool = False
    scripted_at: float = field(default_factory=time.monotonic)

    def holds(self) -> list[Hold]:
        """Every hold the reply's stream waits at."""
        holds = [part for part in self.parts if isinstance(part, Hold)]
        holds += [
            part.hold
            for part in self.parts
            if isinstance(part, Reasoning) and isinstance(part.hold, Hold)
        ]
        holds += [
            chunk
            for part in self.parts
            if isinstance(part, ToolCall)
            for chunk in part.chunks
            if isinstance(chunk, Hold)
        ]
        return holds + ([self.closing] if self.closing else [])


@dataclass(frozen=True)
class _Failure:
    status: int
    code: str | None
    message: str
    headers: dict[str, str] = field(default_factory=dict[str, str])

    def response(self) -> httpx2.Response:
        kind = "server_error" if self.status >= 500 else "invalid_request_error"
        error = {"message": self.message, "type": kind, "param": None, "code": self.code}
        return httpx2.Response(self.status, json={"error": error}, headers=self.headers)


# OpenAI's own wording, so an engine that shows the error to the user is tested with the real text.
_ERROR_MESSAGES = {
    "context_length_exceeded": (
        "Your input exceeds the context window of this model. "
        "Please adjust your input and try again."
    ),
}
_SERVER_ERROR_MESSAGE = "The server had an error while processing your request. Sorry about that!"


type Matcher = Callable[[Json], bool]
# What `play` is given: the parts answering a request, or None to leave it to the script.
type Player = Callable[[Json], "tuple[Part, ...] | None"]


# The address a chat's run puts first on each of the user's messages (`store.reactions`).
_ADDRESS = re.compile(r"^\[t\d+u\] ")


def unaddressed(content: object) -> str:
    """A user message's words as written, without the address a chat's run puts first."""
    return _ADDRESS.sub("", str(content), count=1)


def conversation(body: Json) -> list[Json]:
    """History without Task notes, with tool payloads decoded and each user message's words without
    the address a chat's run puts first (`unaddressed`), for behavior assertions.

    Boundary tests inspect body['input'] directly for engine-owned evidence envelopes and addresses.
    """
    sent: list[Json] | str = body["input"]
    if isinstance(sent, str):
        return [{"type": "message", "role": "user", "content": sent}]
    history = [
        item for item in sent if item.get("role") != "developer" and _context_evidence(item) is None
    ]
    decoded: list[Json] = []
    for item in history:
        if item.get("type") == "function_call_output":
            try:
                envelope = json.loads(item["output"])
            except (ValueError, TypeError):
                envelope = None
            if isinstance(envelope, dict) and "atlas_source" in envelope:
                fields = cast(Json, envelope)
                result: Any = (
                    fields["result"]
                    if fields["atlas_source"]["format"] == "wrapped"
                    else {key: value for key, value in fields.items() if key != "atlas_source"}
                )
                output = (
                    result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
                )
                item = {**item, "output": output}
        if item.get("role") == "user" and isinstance(item.get("content"), str):
            item = {**item, "content": unaddressed(item["content"])}
        decoded.append(item)
    return decoded


def prompt_sent(body: Json) -> str:
    """Everything the run was told before its conversation: the instructions and the session
    context the transport sends as the first message (`atlas.harness.session_context`), joined
    back into the session's frozen prompt as it is stored."""
    instructions = str(body.get("instructions") or "")
    sent: list[Json] | str = body.get("input") or []
    first: Json = sent[0] if isinstance(sent, list) and sent else {}
    context = str(first.get("content")) if first.get("role") == "developer" else ""
    if not context.startswith(SESSION_CONTEXT):
        return instructions
    return f"{instructions}\n\n{context}" if instructions else context


def task_note(body: Json) -> str:
    """The newest Task note the request carries (a note written into the conversation, or a
    request Atlas makes after it), task state plus reference context, for behavior assertions;
    inspect raw input for roles."""
    sent: list[Json] | str = body["input"]
    if isinstance(sent, str):
        return ""
    at = next(
        (
            i
            for i in reversed(range(len(sent)))
            if sent[i].get("role") == "developer"
            and not str(sent[i].get("content")).startswith(SESSION_CONTEXT)
        ),
        None,
    )
    if at is None:
        return ""
    note = str(sent[at]["content"])
    evidence = _context_evidence(sent[at - 1]) if at > 0 else None
    if evidence is None:
        return note
    marker = "[CURRENT TASK]\n"
    if marker in note:
        head, _, remainder = note.partition(marker)
        start = remainder.index("{")
        state, end = json.JSONDecoder().raw_decode(remainder[start:])
        merged = {**evidence["task_state"], **state}
        reference = str(evidence["context"])
        return (
            head
            + marker
            + remainder[:start]
            + json.dumps(merged, ensure_ascii=False)
            + ("\n\n" + reference if reference else "")
            + remainder[start + end :]
        )
    return note + "\n\n" + str(evidence["context"])


def _context_evidence(item: Json) -> Json | None:
    if item.get("role") != "user" or not isinstance(item.get("content"), str):
        return None
    try:
        data = json.loads(item["content"])
    except ValueError:
        return None
    if isinstance(data, dict) and set(cast(Json, data)) == {"atlas_context_evidence"}:
        return cast(Json, data["atlas_context_evidence"])
    return None


def task_state(body: Json) -> Json:
    """The task state the Task note carries: the JSON after its [CURRENT TASK] line."""
    framed = task_note(body).split("[CURRENT TASK]\n", 1)[1]
    state, _ = json.JSONDecoder().raw_decode(framed[framed.index("{") :])
    return cast(Json, state)


class FakeOpenAI(httpx2.AsyncBaseTransport):
    """The scripted Responses API. `requests` holds every request body, errors included, except
    ordinary side calls and isolated collaborators, recorded separately in `side_requests` and
    `isolated_requests`. Isolated collaborators consume only explicitly isolated replies, so
    broad foreground matchers cannot steal a concurrent research response. A side call `reserved`
    accepts (Auto Review's) takes only replies routed with that very matcher, or a fallback, so a
    test's broad matcher written before reviews existed never answers one."""

    def __init__(
        self,
        *,
        side_calls: Matcher | None = None,
        isolated_calls: Matcher | None = None,
        reserved: Matcher | None = None,
    ) -> None:
        self.requests: list[Json] = []
        self.side_requests: list[Json] = []
        self.isolated_requests: list[Json] = []
        # The read timeout each request was sent with (seconds between bytes), in order.
        self.read_timeouts: list[float | None] = []
        self._side_calls = side_calls
        self._isolated_calls = isolated_calls
        self._reserved = reserved
        self._script: list[tuple[Matcher | None, _Reply | _Failure, bool]] = []
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._fallbacks: list[tuple[Matcher, _Reply]] = []
        self._late: list[tuple[Matcher, float]] = []
        # Waits until no run is due to call the model, except ones the test holds; the fixture
        # sets it (`tests/fakes/runs_due.py`), and each reply scripted waits on it first.
        self.settle: Callable[[], None] | None = None
        self._subagents = report_turns.Watch()
        self._player: Player | None = None
        self._player_off_schema: Matcher | None = None

    def play(self, player: "Player", *, off_schema: Matcher | None = None) -> None:
        """Have `player` answer every request it returns parts for (as `reply` takes them), run or
        side call, ahead of anything scripted; a request it returns None for is the script's. A
        request `off_schema` accepts gets its answer even where it breaks the strict schema."""
        self._player = player
        self._player_off_schema = off_schema

    def asked_nothing_new_since(self, before: int) -> bool:
        """Whether every run request after the first `before` only carries on the conversation the
        last of them sent: a card's task resumes on its own once the card settles
        (`task_recovery`), up to half a second later, so a test that a decision needs no model call
        can't count requests; it checks none of them is a new ask."""
        sent: list[Json] = conversation(self.requests[before - 1]) if before else []
        return all(conversation(later)[: len(sent)] == sent for later in self.requests[before:])

    def reply(
        self,
        *parts: Part,
        usage: Usage | None = None,
        when: Matcher | None = None,
        closing: Hold | None = None,
        incomplete: str | None = None,
        cut: bool = False,
        isolated: bool = False,
        off_schema: bool = False,
    ) -> None:
        """Script one response. `when` routes it to the first request body it accepts. With
        `closing`, the client's close of the finished stream waits there until released. With
        `incomplete`, OpenAI stops it there for that reason (`max_output_tokens`); with `cut`, the
        stream ends there with no last event. With `off_schema`, it is sent even where it breaks the
        request's strict schema, as a provider that doesn't keep to strict mode sends it."""
        self._settled(when)
        self._push(
            when,
            _Reply(
                parts,
                usage or Usage(),
                closing,
                incomplete=incomplete,
                cut=cut,
                off_schema=off_schema,
            ),
            isolated=isolated,
        )

    def fallback_reply(self, *parts: Part, when: Matcher) -> None:
        """Repeat this collaborator response (`parts` as `reply` takes them) only when no explicit
        script matches the request; of several that match, the newest, so a test's own overrides
        its fixture's."""
        self._fallbacks.append((when, _Reply(parts, Usage())))

    def fail(
        self,
        status: int,
        code: str | None = None,
        message: str | None = None,
        when: Matcher | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Script one HTTP error shaped like OpenAI's: `{"error": {message, type, param, code}}`,
        with `headers` (a busy API's `retry-after`)."""
        default = _SERVER_ERROR_MESSAGE if status >= 500 else f"Scripted {status} error."
        said = message or _ERROR_MESSAGES.get(code or "", default)
        self._settled(when)
        self._push(when, _Failure(status, code, said, headers or {}))

    def late(self, seconds: float, when: Matcher) -> None:
        """The first request `when` accepts arrives `seconds` late, as on a machine busy with
        parallel suites: a test waiting for it shows it waits for the request, not a time."""
        with self._lock:
            self._late.append((when, seconds))

    def client(self) -> AsyncOpenAI:
        """An SDK client on this fake that never retries and validates every event strictly.

        The SDK's default client retries 408, 409, 429 and 5xx twice with backoff; a scripted
        failure then takes one scripted answer per attempt.
        """
        return AsyncOpenAI(
            api_key="sk-fake",
            http_client=httpx2.AsyncClient(transport=self),
            max_retries=0,
            _strict_response_validation=True,
        )

    def _settled(self, when: Matcher | None) -> None:
        if when is not None:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            if self.settle is not None:
                self.settle()

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        body: Json = json.loads(await request.aread())
        if lateness := self._lateness(body):
            await asyncio.sleep(lateness)
        side_call = self._side_calls is not None and self._side_calls(body)
        isolated = self._isolated_calls is not None and self._isolated_calls(body)
        recorded = (
            self.isolated_requests
            if isolated
            else self.side_requests
            if side_call
            else self.requests
        )
        recorded.append(body)
        self.read_timeouts.append(request.extensions.get("timeout", {}).get("read"))
        arrived = monotonic()
        reply = self._take(body, side_call=side_call)
        if not side_call and not isolated:
            self._subagents.served(reply if isinstance(reply, _Reply) else None, arrived)
        if reply is None:
            kind = "side call" if side_call else "request"
            message = f"Fake OpenAI has no scripted reply for {kind} {len(recorded)}."
            return _Failure(400, "unscripted_request", message).response()
        if isinstance(reply, _Failure):
            return reply.response()
        off_schema = _off_schema(body, reply)
        if off_schema is not None:
            return _Failure(400, "scripted_reply_off_schema", off_schema).response()
        # A run's request names its session at a hold; a side call's holds no run of its own.
        holder = None if side_call or isolated else _session(body)
        events = _Stream(body, reply, self._ids, holder).events()
        if not body.get("stream"):
            return httpx2.Response(200, json=await _final_response(events))
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_SseStream(events, reply.closing, holder),
        )

    def _lateness(self, body: Json) -> float:
        with self._lock:
            at = next((i for i, (when, _) in enumerate(self._late) if when(body)), None)
            return 0 if at is None else self._late.pop(at)[1]

    def _push(
        self, when: Matcher | None, answer: _Reply | _Failure, *, isolated: bool = False
    ) -> None:
        with self._lock:
            self._script.append((when, answer, isolated))

    def _take(self, body: Json, *, side_call: bool) -> _Reply | _Failure | None:
        played = self._player(body) if self._player is not None else None
        if played is not None:
            off_schema = self._player_off_schema is not None and self._player_off_schema(body)
            return _Reply(tuple(played), Usage(), off_schema=off_schema)
        with self._lock:
            isolated = bool(self._isolated_calls and self._isolated_calls(body))
            reserved = bool(self._reserved and self._reserved(body))
            routed = [
                i
                for i, (when, _, lane) in enumerate(self._script)
                if lane == isolated
                and when
                and (when is self._reserved or not reserved)
                and when(body)
                and (not side_call or matches_ambient_decision(when, body))
            ]
            unrouted = [
                i
                for i, (when, _, lane) in enumerate(self._script)
                if lane == isolated and when is None
            ]
            chosen = (routed or ([] if side_call else unrouted))[:1]
            if chosen:
                return self._script.pop(chosen[0])[1]
            return (
                None
                if isolated
                else next((reply for when, reply in reversed(self._fallbacks) if when(body)), None)
            )


def _session(body: Json) -> str:
    return str(body.get("prompt_cache_key", "")).rpartition(":")[2]


def in_session(session_id: str) -> Matcher:
    """Routes a reply to the runs of one chat: another chat's run, woken after the reply was
    scripted (a command's news, a card's carry-on), never takes it."""
    return lambda body: _session(body) == session_id


def in_task(task_id: str) -> Matcher:
    """Routes a reply to one task's run, by the Task note it carries: another run due meanwhile
    (a Wake-up a new connection starts) never takes it."""
    return lambda body: f'"task_id": "{task_id}"' in task_note(body)


def woken_by(words: str) -> Matcher:
    """Routes a reply to the run that what says `words` woke (an email, the user's Mac on line),
    by its conversation: another run due meanwhile, or a side call beside it (its title), never
    takes it, so the reply can be scripted before what wakes the run."""
    return lambda body: (
        not is_side_call(body) and words in json.dumps(body["input"], ensure_ascii=False)
    )


async def _final_response(events: AsyncIterator[Json]) -> Json:
    async for event in events:
        if event.get("type") in ("response.completed", "response.incomplete"):
            return event["response"]
    raise AssertionError("a scripted reply always ends with response.completed")


class _SseStream(httpx2.AsyncByteStream):
    def __init__(
        self, events: AsyncIterator[Json], closing: Hold | None, holder: str | None
    ) -> None:
        self._events = events
        self._closing = closing
        self._holder = holder

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for event in self._events:
            if "comment" in event:
                yield f": {event['comment']}\n\n".encode()
            else:
                yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode()

    async def aclose(self) -> None:
        if self._closing is not None:
            await self._closing.reach(session=self._holder)


@dataclass
class _OpenMessage:
    item: Json
    output_index: int
    text: str = ""

    def at(self) -> Json:
        return {"item_id": self.item["id"], "output_index": self.output_index, "content_index": 0}


class _Stream:
    def __init__(
        self, request: Json, reply: _Reply, ids: Iterator[int], holder: str | None
    ) -> None:
        self._request = request
        self._holder = holder
        self._reply = reply
        self._ids = ids
        self._id = self._new_id("resp")
        self._sequence = 0
        self._output: list[Json] = []
        self._message: _OpenMessage | None = None

    async def events(self) -> AsyncIterator[Json]:
        yield self._event("response.created", response=self._response("in_progress"))
        yield self._event("response.in_progress", response=self._response("in_progress"))
        for part in self._reply.parts:
            if isinstance(part, Hold):
                await part.reach(session=self._holder)
                continue
            if isinstance(part, Quiet):
                async for line in part.lines():
                    yield line
                continue
            if isinstance(part, Reasoning) and part.hold is not None:
                added, done = self._reasoning(part)
                for event in [*self._close_message(), added]:
                    yield event
                if isinstance(part.hold, Quiet):
                    async for line in part.hold.lines():
                        yield line
                else:
                    await part.hold.reach(session=self._holder)
                yield done
                continue
            if isinstance(part, ToolCall) and part.chunks:
                for event in self._close_message():
                    yield event
                async for event in self._stream_call(part):
                    yield event
                continue
            if isinstance(part, str | dict):
                rendered = self._text(_as_text(part))
            else:
                rendered = self._close_message()
                rendered += (
                    self._reasoning(part) if isinstance(part, Reasoning) else self._call(part)
                )
            for event in rendered:
                yield event
        for event in self._close_message():
            yield event
        if self._reply.cut:
            return
        if self._reply.incomplete is not None:
            stopped = {
                **self._response("incomplete"),
                "incomplete_details": {"reason": self._reply.incomplete},
                "usage": self._reply.usage.to_json(),
            }
            yield self._event("response.incomplete", response=stopped)
            return
        completed = {**self._response("completed"), "usage": self._reply.usage.to_json()}
        yield self._event("response.completed", response=completed)

    def _text(self, delta: str) -> list[Json]:
        events: list[Json] = []
        if self._message is None:
            item: Json = {
                "id": self._new_id("msg"),
                "type": "message",
                "role": "assistant",
                "status": "in_progress",
                "content": [],
            }
            self._message = _OpenMessage(item, self._add(item))
            events += [
                self._item_event("response.output_item.added", self._message.output_index, item),
                self._event(
                    "response.content_part.added", **self._message.at(), part=_output_text("")
                ),
            ]
        self._message.text += delta
        at = self._message.at()
        return [*events, self._event("response.output_text.delta", **at, delta=delta, logprobs=[])]

    def _close_message(self) -> list[Json]:
        message, self._message = self._message, None
        if message is None:
            return []
        at, text = message.at(), message.text
        done = {**message.item, "status": "completed", "content": [_output_text(text)]}
        return [
            self._event("response.output_text.done", **at, text=text, logprobs=[]),
            self._event("response.content_part.done", **at, part=_output_text(text)),
            self._done(message.output_index, done),
        ]

    def _reasoning(self, part: Reasoning) -> list[Json]:
        # The added event carries no encrypted content: only the done item is complete.
        item: Json = {"id": self._new_id("rs"), "type": "reasoning", "summary": []}
        index = self._add(item)
        included = "reasoning.encrypted_content" in self._request.get("include", [])
        if part.as_text:
            content = [{"type": "reasoning_text", "text": text} for text in part.summary]
            return [
                self._item_event("response.output_item.added", index, item),
                *(
                    e
                    for at, text in enumerate(part.summary)
                    for e in self._reasoning_text(index, item, at, text)
                ),
                self._done(index, {**item, "content": content, "encrypted_content": None}),
            ]
        encrypted = included and not part.plain
        asked = self._request.get("reasoning", {}).get("summary") not in (None, "none")
        texts = part.summary if asked or part.plain else ()
        done = {
            **item,
            "summary": [{"type": "summary_text", "text": text} for text in texts],
            "encrypted_content": part.encrypted_content if encrypted else None,
        }
        return [
            self._item_event("response.output_item.added", index, item),
            *(e for at, text in enumerate(texts) for e in self._summary(index, item, at, text)),
            self._done(index, done),
        ]

    def _reasoning_text(self, index: int, item: Json, at: int, text: str) -> list[Json]:
        where = {"item_id": item["id"], "output_index": index, "content_index": at}
        return [
            self._event("response.reasoning_text.delta", **where, delta=text),
            self._event("response.reasoning_text.done", **where, text=text),
        ]

    def _summary(self, index: int, item: Json, at: int, text: str) -> list[Json]:
        where = {"item_id": item["id"], "output_index": index, "summary_index": at}
        part = {"type": "summary_text", "text": text}
        return [
            self._event(
                "response.reasoning_summary_part.added", **where, part={**part, "text": ""}
            ),
            self._event("response.reasoning_summary_text.delta", **where, delta=text),
            self._event("response.reasoning_summary_text.done", **where, text=text),
            self._event("response.reasoning_summary_part.done", **where, part=part),
        ]

    async def _stream_call(self, part: ToolCall) -> AsyncIterator[Json]:
        arguments = "".join(chunk for chunk in part.chunks if isinstance(chunk, str))
        item: Json = {
            "id": self._new_id("fc"),
            "type": "function_call",
            "call_id": part.call_id or self._new_id("call"),
            "name": part.name,
            "arguments": "",
            "status": "in_progress",
        }
        index = self._add(item)
        at = {"item_id": item["id"], "output_index": index}
        yield self._item_event("response.output_item.added", index, item)
        for chunk in part.chunks:
            if isinstance(chunk, Hold):
                await chunk.reach(session=self._holder)
            else:
                yield self._event("response.function_call_arguments.delta", **at, delta=chunk)
        yield self._event("response.function_call_arguments.done", **at, arguments=arguments)
        yield self._done(index, {**item, "arguments": arguments, "status": "completed"})

    def _call(self, part: ToolCall) -> list[Json]:
        value = part.arguments(self._request) if callable(part.arguments) else part.arguments
        arguments = value if isinstance(value, str) else json.dumps(value)
        item: Json = {
            "id": self._new_id("fc"),
            "type": "function_call",
            "call_id": part.call_id or self._new_id("call"),
            "name": part.name,
            "arguments": "",
            "status": "in_progress",
        }
        index = self._add(item)
        at = {"item_id": item["id"], "output_index": index}
        return [
            self._item_event("response.output_item.added", index, item),
            self._event("response.function_call_arguments.delta", **at, delta=arguments),
            self._event("response.function_call_arguments.done", **at, arguments=arguments),
            self._done(index, {**item, "arguments": arguments, "status": "completed"}),
        ]

    def _add(self, item: Json) -> int:
        self._output.append(item)
        return len(self._output) - 1

    def _done(self, index: int, item: Json) -> Json:
        self._output[index] = item
        return self._item_event("response.output_item.done", index, item)

    def _item_event(self, type_: str, index: int, item: Json) -> Json:
        return self._event(type_, output_index=index, item=item)

    def _event(self, type_: str, **fields: Any) -> Json:
        event = {"type": type_, "sequence_number": self._sequence, **fields}
        self._sequence += 1
        return event

    def _response(self, status: str) -> Json:
        request = self._request
        return {
            "id": self._id,
            "object": "response",
            "created_at": time.time(),
            "status": status,
            "model": request.get("model"),
            "output": list(self._output) if status == "completed" else [],
            "parallel_tool_calls": request.get("parallel_tool_calls", True),
            "tool_choice": request.get("tool_choice", "auto"),
            "tools": request.get("tools", []),
            "text": request.get("text", {"format": {"type": "text"}}),
            "usage": None,
        }

    def _new_id(self, prefix: str) -> str:
        return f"{prefix}_fake_{next(self._ids)}"


def _output_text(text: str) -> Json:
    return {"type": "output_text", "text": text, "annotations": [], "logprobs": []}


def _as_text(part: str | Json) -> str:
    return part if isinstance(part, str) else json.dumps(part)


def _off_schema(request: Json, reply: _Reply) -> str | None:
    wanted: Json = request.get("text", {}).get("format", {})
    if reply.off_schema or wanted.get("type") != "json_schema" or not wanted.get("strict"):
        return None
    text = "".join(_as_text(p) for p in reply.parts if isinstance(p, str | dict))
    try:
        value: object = json.loads(text)
    except json.JSONDecodeError:
        return f"The scripted reply isn't JSON, so it doesn't fit the request's schema: {text!r}"
    why = misfit(value, wanted["schema"], "the reply")
    return None if why is None else f"The scripted reply doesn't fit the request's schema: {why}"
