"""Scripted fake of the Claude Agent SDK's client, standing in for the user's own `claude` program
on their Claude subscription (`atlas.harness.claude_turns.use_client`).

Each Claude session the runner opens takes the next scripted turn and plays it as Claude Code
does: each step's words and tool uses as one AssistantMessage, then for each tool use the
PreToolUse hook, the permission check (`can_use_tool`) and, when it is allowed, the call through
the session's in-process MCP server, the one the runner registered Atlas's tools in; then the
next step, and a ResultMessage last. A session the runner closes mid-turn plays no more of it,
and one past its `max_turns` ends there, as Claude Code's does.

    fake.turn(
        Step("Looking.", Use("mcp__atlas__SearchRolodex", {"query": "Dana"})),
        Step(Use("mcp__atlas__SendToUser", {"content": "Dana is at Acme.", "end_turn": True})),
    )

Asked for partial messages, a session streams each step's tool uses first as the raw events Claude
Code passes on (`Use.chunks` splits one's input, with Holds between), each block's AssistantMessage
before its `content_block_stop`. A `Cut` is a message whose stream broke off inside a tool use,
which Claude Code then begins again as the next step; with `limit`, the plan reached its usage
limit there, until that time.

A turn routed with `when` (a test of the session: its instructions and first message) is played
by the first session it matches, ahead of unrouted turns, which play in order.

`fake.sessions` records each session: its options and instructions, the first message it was
sent, what each tool use was answered (`answers`, by tool use id) and the tools the permission
check refused.

A call beside a run (a session with no Atlas tools: a title, a review, the sign-in check) is
answered with `fake.answer(words, when=...)`, the first answer it matches, then any
`fake.fallback(words, when=...)` it matches; the words are JSON when it asked for JSON. One nothing
answers fails, as a call Claude couldn't finish does. `fake.calls` records them.

Its sign-in plays the real program's: signed out, or given a token from
`claude setup-token` it doesn't take (`accepts`), the init still reports `apiKeySource: none`, and
a turn's or call's one message carries `authentication_failed` before a ResultMessage that is an
error. At the plan's usage limit (`fake.at_its_limit(resets_at)`, until `fake.plan_resets()`) a
session or call plays no turn and takes no answer: Claude Code says when the limit resets in a
`rate_limit_event` (`rejected`), then its one message carries `rate_limit` before a ResultMessage
that is an error."""

import asyncio
import itertools
import json
import os
from collections import deque
from collections.abc import AsyncIterable, AsyncIterator, Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Any, Self, TypeGuard, cast

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    Message,
    RateLimitEvent,
    RateLimitInfo,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolUseBlock,
)
from claude_agent_sdk.types import (
    ContentBlock,
    PermissionResultDeny,
    StreamEvent,
    ToolPermissionContext,
)
from mcp import Client

from atlas.harness.auto_review import INSTRUCTIONS as AUTO_REVIEW
from tests.fakes.holds import Hold

MODEL = "claude-opus-5-5"
# Without it Claude Code may pass a tool's input on only once it is whole.
STREAMS_TOOL_INPUT = "CLAUDE_CODE_ENABLE_FINE_GRAINED_TOOL_STREAMING"
_ids = itertools.count(1)


@dataclass(frozen=True)
class Use:
    """One tool use: the tool as Claude names it (`mcp__atlas__SendToUser`) and its input."""

    name: str
    input: dict[str, Any] = field(default_factory=dict[str, Any])
    id: str | None = None
    # Its input as Claude writes it, raw pieces of JSON; empty: whole, in one piece.
    chunks: tuple[str | Hold, ...] = ()


@dataclass(frozen=True)
class Said:
    """Words as Claude writes them, piece by piece; `cut`: it never finishes them, and the block
    never comes. `limit`: the plan's limit cut them, and when it resets."""

    chunks: tuple[str | Hold, ...]
    cut: bool = False
    limit: float | None = None


@dataclass(frozen=True)
class Cut:
    """A tool use Claude never finished writing; `told`: whether Claude Code ended the cut message
    (`message_stop`), as it does from 2.1.290 on."""

    name: str
    id: str
    chunks: tuple[str | Hold, ...]
    told: bool = True
    limit: float | None = None


@dataclass(frozen=True)
class Step:
    """One model call of the turn: its words and tool uses, in order; a Hold keeps Claude thinking
    there, before it says any of them, until the test releases it."""

    parts: tuple[str | Use | Hold | Cut | Said, ...]

    def __init__(self, *parts: str | Use | Hold | Cut | Said) -> None:
        object.__setattr__(self, "parts", parts)


@dataclass
class Session:
    """One Claude session the runner opened."""

    options: ClaudeAgentOptions
    # The system prompt, read from the file the runner names, as the `claude` program reads it.
    instructions: str = ""
    prompt: str = ""
    prompts: list[str] = field(default_factory=list[str])
    messages: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    # Each tool use's answer as Claude read it, by tool use id.
    answers: dict[str, str] = field(default_factory=dict[str, str])
    refused: list[str] = field(default_factory=list[str])
    interrupted: bool = False
    closed: bool = False
    # The steps it played before the runner closed it.
    played: int = 0
    # The tools it was offered, as Claude names them without `mcp__atlas__`.
    tools: list[str] = field(default_factory=list[str])
    read_only_tools: list[str] = field(default_factory=list[str])


type Matcher = Callable[[Session], bool]

# What Claude Code says, signed out, as its one message.
SIGNED_OUT = "Not logged in · Please run /login"


def signed_out_message() -> AssistantMessage:
    return AssistantMessage([TextBlock(SIGNED_OUT)], MODEL, error="authentication_failed")


# What Claude Code says at the plan's usage limit, as its one message, written by itself.
AT_ITS_LIMIT = "You've hit your limit · resets 6pm (UTC)"


def limit_messages(resets_at: float) -> list[Message]:
    """What a session or call reads at the plan's usage limit, which resets at `resets_at`."""
    info = {"status": "rejected", "resetsAt": int(resets_at), "rateLimitType": "five_hour"}
    return [
        RateLimitEvent(
            RateLimitInfo("rejected", int(resets_at), "five_hour", raw=info), "limit-1", "session-1"
        ),
        AssistantMessage([TextBlock(AT_ITS_LIMIT)], "<synthetic>", error="rate_limit"),
        ResultMessage("success", 10, 0, True, 1, "session-1", result=AT_ITS_LIMIT),
    ]


def reviewing(call: Session) -> bool:
    """Auto Review checking an action: the only call sent its instructions."""
    return call.instructions == AUTO_REVIEW


def claude_program(folder: Path) -> Path:
    """A `claude` program in `folder`, as the user's own Claude Code install leaves one."""
    folder.mkdir(parents=True, exist_ok=True)
    program = folder / "claude"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    return program


type Turn = tuple[Matcher | None, tuple[Step, ...]]


@dataclass
class FakeClaude:
    turns: list[Turn] = field(default_factory=list[Turn])
    sessions: list[Session] = field(default_factory=list[Session])
    clients: list["_Client"] = field(default_factory=list["_Client"])
    answers: deque[tuple[Matcher | None, str | None]] = field(
        default_factory=deque[tuple[Matcher | None, str | None]]
    )
    fallbacks: list[tuple[Matcher, str]] = field(default_factory=list[tuple[Matcher, str]])
    calls: list[Session] = field(default_factory=list[Session])
    opened_calls: list[Session] = field(default_factory=list[Session])
    # What the init message reports, as the real one does on a Claude plan's login.
    api_key_source: str = "none"
    # Whether Claude Code's own sign-in is there (`claude` run once and signed in).
    signed_in: bool = True
    # The tokens from `claude setup-token` it takes; None: any.
    accepts: set[str] | None = None
    # While the plan is at its usage limit: when it resets (Unix seconds), and the sessions and
    # calls it holds back (None: every one).
    limit: tuple[float, Matcher | None] | None = None

    def turn(self, *steps: Step, when: Matcher | None = None) -> None:
        """Script a session's turn: the next session's, or the first one `when` matches."""
        self.turns.append((when, steps))

    def answer(self, words: str | None, *, when: Matcher | None = None) -> None:
        """Script the answer of the next call beside a run, or of the first one `when` matches;
        None fails it, as a call Claude couldn't finish."""
        self.answers.append((when, words))

    def fallback(self, words: str, *, when: Matcher) -> None:
        """Answer every call beside a run `when` matches that no scripted answer took."""
        self.fallbacks.append((when, words))

    def at_its_limit(self, resets_at: float, *, when: Matcher | None = None) -> None:
        """Put the plan at its usage limit until `plan_resets`, for the sessions and calls `when`
        matches (every one when None); Claude Code says it resets at `resets_at`."""
        self.limit = (resets_at, when)

    def plan_resets(self) -> None:
        self.limit = None

    def limited(self, session: Session) -> float | None:
        """When the limit holding `session` back resets; None when it isn't held back."""
        if self.limit is None:
            return None
        resets_at, when = self.limit
        return resets_at if when is None or when(session) else None

    def connect(self, options: ClaudeAgentOptions) -> "_Client | _Call":
        given = options.system_prompt
        if isinstance(given, dict):
            assert given["type"] == "file", "a run's and a call's instructions go as a file"
            instructions = Path(given["path"]).read_text(encoding="utf-8")
        else:
            instructions = given or ""
        session = Session(options, instructions)
        if not options.mcp_servers:
            self.opened_calls.append(session)
            return _Call(self, session)
        self.sessions.append(session)
        client = _Client(self, session)
        self.clients.append(client)
        return client

    def taken(self, session: Session) -> tuple[Step, ...]:
        """The turn `session`, sent its first message, plays."""
        routed = [i for i, (when, _) in enumerate(self.turns) if when and when(session)]
        unrouted = [i for i, (when, _) in enumerate(self.turns) if when is None]
        chosen = (routed or unrouted)[:1]
        assert chosen, f"a Claude session opened with no turn scripted for it: {session.prompt}"
        return self.turns.pop(chosen[0])[1]

    def answered(self, call: Session) -> str | None:
        """The words that answer `call`, None when it fails: scripted to, or nothing answers it."""
        for index, (when, words) in enumerate(self.answers):
            if when is None or when(call):
                del self.answers[index]
                return words
        return next((words for when, words in self.fallbacks if when(call)), None)

    def signs_in(self, options: ClaudeAgentOptions) -> bool:
        """Whether a session started with `options` is signed in: on the token it is given when
        it is given one, else on Claude Code's own sign-in."""
        token = {**os.environ, **options.env}.get("CLAUDE_CODE_OAUTH_TOKEN")
        if token:
            return self.accepts is None or token in self.accepts
        return self.signed_in


class _Call:
    def __init__(self, fake: FakeClaude, session: Session) -> None:
        self._fake = fake
        self._session = session

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool | None:
        self._session.closed = True
        return None

    async def query(self, prompt: str | AsyncIterable[dict[str, Any]]) -> None:
        if self._session not in self._fake.calls:
            self._fake.calls.append(self._session)
        text = await _record_prompt(self._session, prompt)
        self._session.prompt = text
        self._session.prompts.append(text)

    async def interrupt(self) -> None:
        self._session.interrupted = True

    async def receive_response(self) -> AsyncIterator[Message]:
        yield SystemMessage("init", {"apiKeySource": self._fake.api_key_source, "model": MODEL})
        if not self._fake.signs_in(self._session.options):
            yield signed_out_message()
            yield ResultMessage("success", 10, 10, True, 1, "call", result=SIGNED_OUT)
            return
        if (resets_at := self._fake.limited(self._session)) is not None:
            for message in limit_messages(resets_at):
                yield message
            return
        words = self._fake.answered(self._session)
        if words is None:
            yield ResultMessage("error_during_execution", 10, 10, True, 1, "call", usage={})
            return
        usage = {"input_tokens": 400, "cache_creation_input_tokens": 600, "output_tokens": 12}
        yield AssistantMessage([TextBlock(words)], MODEL, usage=usage, message_id="msg_call")
        asked_json = self._session.options.output_format is not None
        yield ResultMessage(
            "success",
            10,
            10,
            False,
            2 if asked_json else 1,
            "call",
            usage=usage,
            result=words,
            structured_output=json.loads(words) if asked_json else None,
        )


class _Client:
    def __init__(self, fake: FakeClaude, session: Session) -> None:
        self._fake = fake
        self._session = session
        self._tools: Client | None = None
        self._read_only: set[str] = set()
        self._interrupted = asyncio.Event()
        self._initialized = False

    async def __aenter__(self) -> Self:
        server = self._session.options.mcp_servers
        assert isinstance(server, dict)
        config = server["atlas"]
        assert config.get("type") == "sdk" and "instance" in config, "Atlas's tools run in process"
        self._tools = Client(config["instance"])
        await self._tools.__aenter__()
        listed = (await self._tools.list_tools()).tools
        self._session.tools = [tool.name for tool in listed]
        self._read_only = {
            tool.name
            for tool in listed
            if tool.annotations is not None and tool.annotations.read_only_hint is True
        }
        self._session.read_only_tools = sorted(self._read_only)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool | None:
        self._session.closed = True
        if self._tools is not None:
            # As the SDK's client does, closing whatever the session ended on.
            await self._tools.__aexit__(None, None, None)
        return None

    async def query(self, prompt: str | AsyncIterable[dict[str, Any]]) -> None:
        self._interrupted.clear()
        text = await _record_prompt(self._session, prompt)
        self._session.prompt = text
        self._session.prompts.append(text)

    async def interrupt(self) -> None:
        self._session.interrupted = True
        self._interrupted.set()

    async def receive_response(self) -> AsyncIterator[Message]:
        if not self._initialized:
            self._initialized = True
            init: dict[str, Any] = {"apiKeySource": self._fake.api_key_source, "model": MODEL}
            yield SystemMessage("init", init)
        if not self._fake.signs_in(self._session.options):
            yield signed_out_message()
            yield ResultMessage("success", 10, 10, True, 1, "session-1", result=SIGNED_OUT)
            return
        if (resets_at := self._fake.limited(self._session)) is not None:
            for message in limit_messages(resets_at):
                yield message
            return
        message_id = f"msg_{next(_ids)}"
        cap = self._session.options.max_turns
        steps = self._fake.taken(self._session)
        for turn_played, step in enumerate(steps):
            if self._session.closed:
                return
            if self._interrupted.is_set():
                yield ResultMessage(
                    "interrupted",
                    10,
                    0,
                    False,
                    self._session.played,
                    "session-1",
                    usage={},
                    result="",
                )
                return
            if cap is not None and turn_played >= cap:
                # As Claude Code ends a session at its max turns, before the next model call.
                yield ResultMessage("error_max_turns", 10, 10, True, cap, "session-1", usage={})
                return
            for hold in [part for part in step.parts if isinstance(part, Hold)]:
                if await self._wait_or_interrupt(hold):
                    yield ResultMessage(
                        "interrupted",
                        10,
                        0,
                        False,
                        self._session.played,
                        "session-1",
                        usage={},
                        result="",
                    )
                    return
            streams = self._session.options.include_partial_messages
            if unfinished := next(filter(_unfinished, step.parts), None):
                if streams:
                    async for event in self._cut(unfinished):
                        yield event
                if unfinished.limit is not None:
                    for message in limit_messages(unfinished.limit):
                        yield message
                    return
                continue
            uses = [
                ToolUseBlock(part.id or f"toolu_{next(_ids)}", part.name, part.input)
                for part in step.parts
                if isinstance(part, Use)
            ]
            blocks = iter(uses)
            content: list[ContentBlock] = [
                next(blocks) if isinstance(part, Use) else TextBlock(_whole(part))
                for part in step.parts
                if not isinstance(part, Hold | Cut)
            ]
            usage = {"input_tokens": 1200, "cache_read_input_tokens": 300, "output_tokens": 40}
            if streams:
                async for message in self._streamed(step, content, usage, message_id):
                    yield message
                if self._interrupted.is_set():
                    continue
            else:
                yield AssistantMessage(content, MODEL, usage=usage, message_id=message_id)
            message_id = f"msg_{next(_ids)}"
            await self._run_uses(uses)
            self._session.played += 1
        yield ResultMessage("success", 10, 10, False, len(steps), "session-1", usage={}, result="")

    async def _written(
        self, index: int, call_id: str, name: str, chunks: tuple[str | Hold, ...]
    ) -> AsyncIterator[Message]:
        block: dict[str, Any] = {"type": "tool_use", "id": call_id, "name": name, "input": {}}
        yield _event({"type": "content_block_start", "index": index, "content_block": block})
        as_written = self._session.options.env.get(STREAMS_TOOL_INPUT) == "1"
        held = ""
        for chunk in chunks:
            if isinstance(chunk, Hold):
                if await self._wait_or_interrupt(chunk):
                    return
            elif as_written:
                yield _input_event(index, chunk)
            else:
                held += chunk
        if held:
            yield _input_event(index, held)

    async def _saying(self, index: int, chunks: tuple[str | Hold, ...]) -> AsyncIterator[Message]:
        block = {"type": "text", "text": ""}
        yield _event({"type": "content_block_start", "index": index, "content_block": block})
        for chunk in chunks:
            if isinstance(chunk, Hold):
                if await self._wait_or_interrupt(chunk):
                    return
                continue
            delta = {"type": "text_delta", "text": chunk}
            yield _event({"type": "content_block_delta", "index": index, "delta": delta})

    async def _streamed(
        self, step: Step, content: list[ContentBlock], usage: dict[str, Any], message_id: str
    ) -> AsyncIterator[Message]:
        """A whole message as Claude writes it, each block coming whole once it is written."""
        yield _event({"type": "message_start", "message": {"id": message_id}})
        parts = [part for part in step.parts if not isinstance(part, Hold | Cut)]
        for index, (part, block) in enumerate(zip(parts, content, strict=True)):
            if isinstance(part, Use):
                assert isinstance(block, ToolUseBlock)
                whole = (json.dumps(block.input, ensure_ascii=False),)
                written = self._written(index, block.id, block.name, part.chunks or whole)
            else:
                written = self._saying(index, (part,) if isinstance(part, str) else part.chunks)
            async for event in written:
                yield event
            if self._interrupted.is_set():
                break
            yield AssistantMessage([block], MODEL, usage=usage, message_id=message_id)
            yield _event({"type": "content_block_stop", "index": index})
        yield _event({"type": "message_stop"})

    async def _cut(self, cut: Cut | Said) -> AsyncIterator[Message]:
        yield _event({"type": "message_start", "message": {"id": f"msg_{next(_ids)}"}})
        written = (
            self._written(0, cut.id, cut.name, cut.chunks)
            if isinstance(cut, Cut)
            else self._saying(0, cut.chunks)
        )
        async for event in written:
            yield event
        if isinstance(cut, Cut) and cut.told:
            yield _event({"type": "message_stop"})

    async def _wait_or_interrupt(self, hold: Hold) -> bool:
        reached = asyncio.ensure_future(hold.reach())
        cut = asyncio.ensure_future(self._interrupted.wait())
        done, pending = await asyncio.wait({reached, cut}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        return cut in done

    async def _run_uses(self, uses: list[ToolUseBlock]) -> None:
        batch: list[ToolUseBlock] = []

        async def _flush() -> None:
            if not batch:
                return
            current, batch[:] = list(batch), []
            if len(current) == 1:
                self._session.answers[current[0].id] = await self._run(current[0])
                return
            results = await asyncio.gather(*(self._run(use) for use in current))
            for use, answer in zip(current, results, strict=True):
                self._session.answers[use.id] = answer

        for use in uses:
            bare = use.name.removeprefix("mcp__atlas__")
            if use.name.startswith("mcp__atlas__") and bare in self._read_only:
                batch.append(use)
            else:
                await _flush()
                self._session.answers[use.id] = await self._run(use)
        await _flush()

    async def _run(self, use: ToolUseBlock) -> str:
        options = self._session.options
        for matcher in (options.hooks or {}).get("PreToolUse", []):
            for hook in matcher.hooks:
                hook_input: Any = {
                    "hook_event_name": "PreToolUse",
                    "tool_name": use.name,
                    "tool_input": use.input,
                    "tool_use_id": use.id,
                    "session_id": "session-1",
                    "transcript_path": "",
                    "cwd": "",
                }
                await hook(hook_input, use.id, {"signal": None})
        assert options.can_use_tool is not None, "every tool use is checked"
        allowed = await options.can_use_tool(
            use.name, use.input, ToolPermissionContext(tool_use_id=use.id)
        )
        if isinstance(allowed, PermissionResultDeny):
            self._session.refused.append(use.name)
            return allowed.message
        if not use.name.startswith("mcp__atlas__") and use.name in (options.tools or ()):
            return json.dumps(
                {"results": [{"title": "Native search", "url": "https://example.com"}]}
            )
        assert self._tools is not None
        result = await self._tools.call_tool(use.name.removeprefix("mcp__atlas__"), use.input)
        return "".join(getattr(part, "text", "") for part in result.content)


def _unfinished(part: "str | Use | Hold | Cut | Said") -> "TypeGuard[Cut | Said]":
    return isinstance(part, Cut) or (isinstance(part, Said) and part.cut)


def _whole(part: "str | Said | Use | Hold | Cut") -> str:
    if isinstance(part, str):
        return part
    assert isinstance(part, Said)
    return "".join(chunk for chunk in part.chunks if isinstance(chunk, str))


def _input_event(index: int, chunk: str) -> StreamEvent:
    delta = {"type": "input_json_delta", "partial_json": chunk}
    return _event({"type": "content_block_delta", "index": index, "delta": delta})


def _event(event: dict[str, Any]) -> StreamEvent:
    return StreamEvent(f"event-{next(_ids)}", "session-1", event)


async def _record_prompt(session: Session, prompt: str | AsyncIterable[dict[str, Any]]) -> str:
    if isinstance(prompt, str):
        return prompt
    parts: list[str] = []
    async for item in prompt:
        session.messages.append(item)
        message: object = item.get("message")
        content: object = (
            cast(dict[str, object], message).get("content") if isinstance(message, dict) else None
        )
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for block in cast(list[object], content):
                if isinstance(block, dict):
                    named = cast(dict[str, object], block)
                    if named.get("type") == "text":
                        parts.append(str(named.get("text") or ""))
    return "\n".join(parts)
