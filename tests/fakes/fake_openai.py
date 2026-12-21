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
import gzip
import itertools
import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from time import monotonic
from typing import Any, cast

import httpx2
import zstandard
from openai import AsyncOpenAI

from atlas.harness.session_context import OPEN as SESSION_CONTEXT
from atlas.harness.tool_disclosure import DISCLOSURE_OPEN
from tests.fakes import report_turns
from tests.fakes.fake_openai_stream import (
    Json as Json,
)
from tests.fakes.fake_openai_stream import (
    Part as Part,
)
from tests.fakes.fake_openai_stream import (
    Reasoning as Reasoning,
)
from tests.fakes.fake_openai_stream import (
    Reply,
    ResponseStream,
    SseStream,
    final_response,
    off_schema,
)
from tests.fakes.fake_openai_stream import (
    ToolCall as ToolCall,
)
from tests.fakes.fake_openai_stream import (
    Usage as Usage,
)
from tests.fakes.holds import Hold as Hold
from tests.fakes.holds import Quiet as Quiet
from tests.fakes.side_calls import is_side_call, matches_ambient_decision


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
                    if fields["atlas_source"].get("format") == "wrapped"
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
            and not str(sent[i].get("content")).startswith((SESSION_CONTEXT, DISCLOSURE_OPEN))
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
        self._script: list[tuple[Matcher | None, Reply | _Failure, bool]] = []
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._fallbacks: list[tuple[Matcher, Reply]] = []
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
            Reply(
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
        self._fallbacks.append((when, Reply(parts, Usage())))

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
        body: Json = json.loads(_decoded_body(request, await request.aread()))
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
            self._subagents.served(reply if isinstance(reply, Reply) else None, arrived)
        if reply is None:
            kind = "side call" if side_call else "request"
            message = f"Fake OpenAI has no scripted reply for {kind} {len(recorded)}."
            return _Failure(400, "unscripted_request", message).response()
        if isinstance(reply, _Failure):
            return reply.response()
        problem = off_schema(body, reply)
        if problem is not None:
            return _Failure(400, "scripted_reply_off_schema", problem).response()
        # A run's request names its session at a hold; a side call's holds no run of its own.
        holder = None if side_call or isolated else _session(body)
        events = ResponseStream(body, reply, self._ids, holder, now=lambda: time.time()).events()
        if not body.get("stream"):
            return httpx2.Response(200, json=await final_response(events))
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=SseStream(events, reply.closing, holder),
        )

    def _lateness(self, body: Json) -> float:
        with self._lock:
            at = next((i for i, (when, _) in enumerate(self._late) if when(body)), None)
            return 0 if at is None else self._late.pop(at)[1]

    def _push(
        self, when: Matcher | None, answer: Reply | _Failure, *, isolated: bool = False
    ) -> None:
        with self._lock:
            self._script.append((when, answer, isolated))

    def _take(self, body: Json, *, side_call: bool) -> Reply | _Failure | None:
        played = self._player(body) if self._player is not None else None
        if played is not None:
            is_off_schema = self._player_off_schema is not None and self._player_off_schema(body)
            return Reply(tuple(played), Usage(), off_schema=is_off_schema)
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


def _decoded_body(request: httpx2.Request, raw: bytes) -> bytes:
    encoding = request.headers.get("content-encoding", "").strip().lower()
    if encoding == "zstd":
        with zstandard.ZstdDecompressor().stream_reader(raw) as reader:
            return reader.read()
    if encoding == "gzip":
        return gzip.decompress(raw)
    return raw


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
