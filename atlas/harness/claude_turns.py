"""A run's turn on the user's own Claude subscription, whatever its kind: a chat, a Wake-up, a
routine's run, the Coordinator, a Subagent
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md). The
Claude Agent SDK starts the user's own `claude` program on their own login, offered the run's own
Atlas tools alone, and Claude runs the turn while Atlas decides every call it makes, each through
the one tool path (`tool_step.run_tool`) as on a key. Each Claude session is fresh and is told the
conversation so far from Atlas's record (`claude_history`), which stays the only history,
compressed before a session as before a call: each step Claude takes is saved as an assistant
message with its call before the call runs, then the call's result, and a call that ends or holds
the turn (a question, a card, a park) ends Claude's session there.

A message the user sends while Claude works is taken in once the step going finishes, and a fresh
session carries on from it; a Stop ends the session at once. Once the quantum's steps are spent,
Claude's session ends and the run makes the loop's closing call (`loop.wrap_up`): a checkpoint,
a Check-in, or a Subagent's report at its limit."""

import asyncio
import json
import logging
import tempfile
import uuid
from collections import defaultdict, deque
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import aclosing, suppress
from dataclasses import dataclass, replace
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Protocol, Self, cast

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    CLINotFoundError,
    HookMatcher,
    Message,
    RateLimitEvent,
    ResultMessage,
    SdkMcpTool,
    SystemMessage,
    TextBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
)
from claude_agent_sdk.types import (
    HookContext,
    HookInput,
    HookJSONOutput,
    PermissionResult,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

from atlas import paths
from atlas.config import execution_policy
from atlas.harness import (
    claude_subscription,
    conversation_notes,
    early_wake,
    plan_limit,
    stopped_calls,
    task_endings,
)
from atlas.harness.after_step import hands_over
from atlas.harness.call_so_far import SoFar, safe_call
from atlas.harness.claude_history import ATLAS_TOOLS, first_message
from atlas.harness.claude_subscription import NOT_INSTALLED
from atlas.harness.compose_instructions import declared_kind
from atlas.harness.control import CallCancelled
from atlas.harness.corrections import take_corrections
from atlas.harness.events import MessageComplete, RunEvent, RunFailure, ToolComplete
from atlas.harness.loop import compress_due, wrap_up
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool
from atlas.source_evidence import tool_result
from atlas.store import runs, task_progress, tasks, waits
from atlas.store import sessions as stored
from atlas.store.db import transaction
from atlas.store.sessions import JsonObject, ToolCall, active_history, add_message
from atlas.store.usage import Usage, record_usage
from atlas.text_security import redact
from atlas.tools.registry import from_others, skill_context_prompt

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

# What Claude reads when it asks for a tool that isn't Atlas's: the user's own Claude Code tools,
# connectors and settings are never offered, so this is a guard, not a path.
NOT_ATLAS = "Only Atlas's tools work here: use the mcp__atlas__ tools you were given."
# Claude's own words for an Atlas tool the turn ended before it answered.
_NOT_ANSWERED = "Not run: the turn ended."

NOT_SIGNED_IN = (
    "Atlas can't use your Claude subscription: Claude Code isn't signed in. Run `claude` once to"
    " sign in, or choose another in Settings › Model."
)
AT_ITS_LIMIT = (
    "Your Claude plan has reached its usage limit for now. Send this again once it resets."
)
NOT_FINISHED = "Claude stopped before it finished this turn. Send it again."
# Claude's errors, as the user reads them and as the run's failure counts them.
_FAILURES: dict[str, tuple[str, RunFailure]] = {
    "authentication_failed": (NOT_SIGNED_IN, "your_key"),
    "billing_error": (AT_ITS_LIMIT, "model_busy"),
    "rate_limit": (AT_ITS_LIMIT, "model_busy"),
}


class ClaudeClient(Protocol):
    """What the runner needs of the SDK's `ClaudeSDKClient`: a session it opens and closes, the
    first message sent, and the messages of the turn that answers it."""

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool | None: ...

    async def query(self, prompt: str) -> None: ...

    def receive_response(self) -> AsyncIterator[Message]: ...


type Connect = Callable[[ClaudeAgentOptions], ClaudeClient]


def _sdk_client(options: ClaudeAgentOptions) -> ClaudeClient:
    return ClaudeSDKClient(options)


# The client each turn opens; only tests set another (`use_client`).
_connect: list[Connect] = [_sdk_client]


def use_client(connect: Connect | None) -> None:
    """Open every later Claude session with `connect`; None: the SDK's own client."""
    _connect[0] = connect or _sdk_client


def open_session(options: ClaudeAgentOptions) -> ClaudeClient:
    """A Claude session of the user's own Claude Code with `options`, not yet opened: a run's
    turn, a call beside it, or the sign-in check."""
    return _connect[0](options)


async def claude_turns(
    run: "RunContext", offered: frozenset[str], request: Callable[[], ModelRequest], claude: Path
) -> AsyncGenerator[RunEvent]:
    """The chat run's turn on Claude, the user's own `claude` program, ending with one
    MessageComplete: its answer, a call that ended or held the turn, a Stop, or what kept Claude
    from finishing. Before each session the run takes in the user's messages waiting and writes
    its Task note, as before a model call; `request` is the call the run would make next, whose
    history Claude is told."""
    early_wake.begin(run.connection, run.tool_context, offered)
    total = Usage()
    while True:
        async for compacted in compress_due(run):
            yield compacted
        run.skill_note = await skill_context_prompt(replace(run.tool_context, offered=offered))
        for taken in await take_corrections(run):
            yield taken
        conversation_notes.write(run, False)
        spent = (left := _steps_left(run)) <= 0
        if not spent:
            turn = _Turn(run, offered, total, claude, left)
            async with aclosing(turn.events(request())) as events:
                async for event in events:
                    yield event
                    if isinstance(event, MessageComplete):
                        return
            total, spent = turn.total, turn.spent
        if spent:
            async with aclosing(wrap_up(run, total)) as closing:
                async for event in closing:
                    yield event
            return


def _steps_left(run: "RunContext") -> int:
    """The steps the run's quantum has left, as the loop's budget counts its calls."""
    task = run.tool_context.task
    spent = tasks.find(run.connection, task.id) if task else None
    return execution_policy().iterations - (spent.iterations if spent else 0)


@dataclass(frozen=True)
class _Asked:
    """Claude asked to run one of Atlas's tools: the call, and where its result goes back."""

    call: ToolCall
    answer: asyncio.Future[str]
    # The call's id came from the PreToolUse hook, so its step's message names it.
    hooked: bool


@dataclass(frozen=True)
class _Over:
    """The session's messages ended: with the turn's end, or with what broke it."""

    error: ClaudeSDKError | None = None


class _Turn:
    """One Claude session of a chat run, from its first message to its end."""

    def __init__(
        self, run: "RunContext", offered: frozenset[str], total: Usage, claude: Path, steps: int
    ) -> None:
        self._run = run
        self._claude = claude
        self._offered = offered
        self._step_cap = steps
        self.total = total
        # Claude used every step the quantum had left: the run makes its closing call.
        self.spent = False
        self._names = {str(tool["name"]) for tool in _function_tools(run.tools)}
        self._queue: asyncio.Queue[Message | _Asked | _Over] = asyncio.Queue()
        # Call ids the PreToolUse hook gave, by tool and arguments, oldest first.
        self._ids: defaultdict[tuple[str, str], deque[str]] = defaultdict(deque)
        self._seen: set[str] = set()
        self._early: dict[str, _Asked] = {}
        self._asked: list[_Asked] = []
        self._words = ""
        self._model = "claude"
        self._usage: dict[str, Usage] = {}
        self._recorded: set[str] = set()
        self._error: str | None = None
        # When the plan's usage limit Claude Code said it met resets (Unix seconds).
        self._resets_at: float | None = None
        self._ended = False

    async def events(self, request: ModelRequest) -> AsyncGenerator[RunEvent]:
        """The session's events, ending with the run's MessageComplete, or with none when the run
        goes on in a fresh session (the user sent a message while Claude worked)."""
        body = self._run.transport.responses_body(request)
        # Yielded once the session is closed: the run's reader stops at it, and a generator
        # closed inside the SDK's client would tear its task group down from the wrong frame.
        ending: MessageComplete | None = None
        # The instructions go as a file: on the command line they pass the longest argument
        # Linux takes (128 KiB), and the `claude` program fails to start.
        folder = tempfile.TemporaryDirectory(prefix="atlas-claude-")
        instructions = Path(folder.name) / "instructions.md"
        instructions.write_text(str(body["instructions"]), encoding="utf-8")
        try:
            async with open_session(self._options(instructions)) as client:
                await client.query(first_message(cast(list[JsonObject], body["input"])))
                reader = asyncio.ensure_future(self._read(client))
                try:
                    async for event in self._steps():
                        if isinstance(event, MessageComplete):
                            ending = event
                        else:
                            yield event
                finally:
                    reader.cancel()
                    with suppress(asyncio.CancelledError):
                        await reader
                    for asked in self._asked:
                        if not asked.answer.done():
                            asked.answer.set_result(_NOT_ANSWERED)
        except CLINotFoundError:
            ending = self._failed(NOT_INSTALLED, "your_key")
        except ClaudeSDKError as error:
            logger.warning("the Claude session failed: %s", type(error).__name__)
            ending = self._failed(NOT_FINISHED, "other")
        finally:
            folder.cleanup()
        if ending is not None:
            yield ending

    async def _steps(self) -> AsyncGenerator[RunEvent]:
        control = self._run.control
        try:
            async with aclosing(control.model_call(self._items())) as items:
                async for item in items:
                    async for event in self._took(item):
                        yield event
                    if self._ended:
                        return
        except CallCancelled:
            self._ended = True
            for event in stopped_calls.stop(self._run, self._so_far(), self.total):
                yield event

    async def _items(self) -> AsyncGenerator[Message | _Asked | _Over]:
        while True:
            item = await self._queue.get()
            yield item
            if isinstance(item, _Over):
                return

    async def _read(self, client: ClaudeClient) -> None:
        try:
            async for message in client.receive_response():
                self._queue.put_nowait(message)
        except ClaudeSDKError as error:
            self._queue.put_nowait(_Over(error))
        else:
            self._queue.put_nowait(_Over())

    async def _took(self, item: Message | _Asked | _Over) -> AsyncGenerator[RunEvent]:
        match item:
            case AssistantMessage():
                self._said(item)
                for block in item.content:
                    if self._ended:
                        return
                    if isinstance(block, ToolUseBlock) and (
                        early := self._early.pop(block.id, None)
                    ):
                        async for event in self._step(early):
                            yield event
            case _Asked(call=call) if call.call_id in self._seen or not item.hooked:
                async for event in self._step(item):
                    yield event
            case _Asked(call=call):
                # Asked before its message reached the runner: its step waits for its words.
                self._early[call.call_id] = item
            case SystemMessage(subtype="init"):
                if isinstance(model := item.data.get("model"), str) and model:
                    self._model = model
                    runs.ran_on(model)
                offered = cast(list[object], item.data.get("tools") or [])
                others = [str(name) for name in offered if not str(name).startswith(ATLAS_TOOLS)]
                logger.info(
                    "Claude subscription session: apiKeySource=%s model=%s tools=%d not Atlas's=%s",
                    item.data.get("apiKeySource"),
                    item.data.get("model"),
                    len(offered),
                    others,
                )
            case RateLimitEvent(rate_limit_info=limit) if limit.status == "rejected":
                self._resets_at = limit.resets_at
            case ResultMessage():
                for event in self._finished(item):
                    yield event
            case _Over(error=error):
                if error is not None:
                    logger.warning("the Claude session broke: %s", type(error).__name__)
                    yield self._failed(NOT_FINISHED, "other")
                elif not self._ended:
                    for event in self._finished(None):
                        yield event
            case _:
                pass

    def _said(self, message: AssistantMessage) -> None:
        if message.error is not None:
            # Claude Code's own words for what went wrong, never the model's reply.
            self._error = message.error
            return
        self._model = message.model or self._model
        if message.message_id and message.usage:
            self._usage[message.message_id] = usage_of(message.usage)
        for block in message.content:
            if isinstance(block, TextBlock):
                self._words += block.text
            elif isinstance(block, ToolUseBlock):
                self._seen.add(block.id)

    async def _step(self, asked: _Asked) -> AsyncGenerator[RunEvent]:
        """Save Claude's step with its call, then run the call as the loop does and answer Claude
        with its result, unless the call ended the turn or something stopped it first."""
        run, call = self._run, asked.call
        task = run.tool_context.task
        if not self._save(stored.Message("assistant", self._words, tool_calls=[call])):
            yield self._end(MessageComplete("interrupted", "", usage=self.total))
            return
        before, self._words = self._words, ""
        lost = task is not None and task_endings.lost(
            run.connection, task, run.control, now=run.now()
        )
        if lost or run.control.stop_requested:
            self._ended = True
            for event in stopped_calls.not_run(run, [call], stopped_calls.CANCELLED):
                yield event
            for event in stopped_calls.stop(run, self._so_far(), self.total):
                yield event
            return
        if run.control.restart_requested:
            for event in stopped_calls.not_run(
                run, [call], stopped_calls.RESTARTED, summary=stopped_calls.NOT_RUN_RESTARTED
            ):
                yield event
            yield self._end(MessageComplete("yielded", "", usage=self.total, restarting=True))
            return
        current = tasks.find(run.connection, task.id) if task else None
        if current and current.wait_reason in waits.STOPS_A_RUNS_CALLS:
            for event in stopped_calls.not_run(
                run, [call], "Paused to reconcile an unknown outcome."
            ):
                yield event
            yield self._end(MessageComplete("interrupted", "", usage=self.total))
            return
        done: ToolComplete | None = None
        yield tool_start(call, at=run.now())
        async for event in run_tool(run, call, self._offered):
            yield event
            if isinstance(event, ToolComplete):
                done = event
        for event in self._after(asked, done, before):
            yield event

    def _after(self, asked: _Asked, done: ToolComplete | None, before: str) -> list[RunEvent]:
        """What follows a call that ran: the turn's end when the run was stopped, its task stalled
        or the call parked; a fresh session when the user's message waits; the turn's end when
        the call ended or held it; otherwise its result goes back to Claude."""
        run, task = self._run, self._run.tool_context.task
        current = tasks.find(run.connection, task.id) if task else None
        if run.control.stop_requested:
            self._ended = True
            return stopped_calls.stop(run, self._so_far(), self.total)
        if current and current.wait_reason == "stalled":
            stalled = MessageComplete("complete", current.result, usage=self.total, stalled=True)
            return [self._end(stalled)]
        if done is not None and done.parks:
            return [self._end(MessageComplete("yielded", "", usage=self.total, parked=True))]
        if run.control.restart_requested:
            return [self._end(MessageComplete("yielded", "", usage=self.total, restarting=True))]
        if run.control.has_corrections:
            # Ended here without an ending: the run carries on in a fresh session that reads the
            # user's message, even after a call that would end the turn, as the loop goes on.
            self._ended = True
            return []
        if done is not None and done.ends_run:
            if done.ok and hands_over(run, asked.call):
                run.control.hand_over()
            ended = MessageComplete(
                "complete", before, usage=self.total, before_steps=bool(before.strip())
            )
            return [self._end(ended)]
        asked.answer.set_result(self._result(asked.call))
        return []

    def _finished(self, result: ResultMessage | None) -> list[RunEvent]:
        """Claude ended its turn: its last words saved as its answer; a fresh session instead when
        the user's message waits; what went wrong when Claude's turn failed."""
        words, to_type = self._delivered(self._words)
        self._words = ""
        if words.strip() and not self._save(stored.Message("assistant", words)):
            return [self._end(MessageComplete("interrupted", "", usage=self.total))]
        self._record_left()
        if result is not None and result.subtype == "error_max_turns":
            self.spent = self._ended = True
            return []
        failed = result is not None and result.is_error
        if self._error == "rate_limit" and (
            waiting := plan_limit.waits(self._run, self.total, self._resets_at)
        ):
            logger.info("Claude's plan is at its usage limit until %s", self._resets_at)
            return [self._end(waiting)]
        if failed or self._error is not None:
            said, why = _FAILURES.get(self._error or "", (NOT_FINISHED, "other"))
            logger.warning(
                "Claude's turn failed: %s %s", result.subtype if result else "", self._error
            )
            return [self._failed(said, why)]
        if self._run.control.has_corrections and not self._run.control.stop_requested:
            self._ended = True
            return []
        answered = MessageComplete("complete", words, usage=self.total, to_type=to_type)
        return [self._end(answered)]

    def _delivered(self, words: str) -> tuple[str, bool | None]:
        """Claude's last words as the user is shown them, as the loop delivers a reply: a Compose
        press's without its opening line saying what kind of answer it is (whether they are
        text to type), then through the surface's filter."""
        to_type = None
        if self._run.tool_context.run.in_compose:
            kind, words = declared_kind(words)
            to_type = kind if words.strip() else None
        filtered = self._run.answer_filter
        return (filtered(words) if filtered else words), to_type

    def _save(self, message: stored.Message) -> bool:
        """Save Claude's step as the run's reply, with the usage of the calls that wrote it;
        False, saving nothing, once the run no longer owns its task."""
        run, task = self._run, self._run.tool_context.task
        message = replace(
            stopped_calls.kept(run, message),
            tool_calls=[safe_call(call) for call in message.tool_calls],
            reasoning_model=self._model,
        )
        now = run.now()
        with transaction(run.connection):
            if task and not tasks.same_execution(run.connection, task):
                return False
            message_id = add_message(
                run.connection, run.session_id, message, now=now, task_id=task.id if task else None
            )
            run.last_reply_id = message_id
            for key in [key for key in self._usage if key not in self._recorded]:
                self._record(self._usage[key], message_id)
                self._recorded.add(key)
        if task:
            task_progress.reset_retry(run.connection, task.id)
            tasks.advance_iteration(run.connection, task)
        return True

    def _record_left(self) -> None:
        """Record the usage of Claude's calls no saved step took (a refused tool's)."""
        for key in [key for key in self._usage if key not in self._recorded]:
            self._record(self._usage[key], None)
            self._recorded.add(key)

    def _record(self, usage: Usage, message_id: int | None) -> None:
        # The user's own plan pays for it: kept at no cost to Esoteria.
        record_usage(
            self._run.connection,
            self._run.session_id,
            task="run",
            model=self._model,
            usage=usage,
            now=self._run.now(),
            message_id=message_id,
        )
        self.total += usage

    def _result(self, call: ToolCall) -> str:
        """The call's result as the run saved it, wrapped as the model reads every result."""
        for kept in reversed(active_history(self._run.connection, self._run.session_id)):
            message = kept.message
            if message.role == "tool" and message.tool_call_id == call.call_id:
                sent = message.content if message.api_content is None else message.api_content
                return tool_result(
                    redact(sent),
                    tool=message.tool_name,
                    from_others=from_others(message.tool_name),
                    call_id=message.tool_call_id,
                    references=message.source_refs,
                )
        return _NOT_ANSWERED

    def _end(self, ending: MessageComplete) -> MessageComplete:
        self._ended = True
        return ending

    def _failed(self, said: str, why: RunFailure) -> MessageComplete:
        return self._end(MessageComplete("error", "", said, usage=self.total, reason=why))

    def _so_far(self) -> SoFar:
        return SoFar(self._model, text=self._words)

    def _options(self, instructions: Path) -> ClaudeAgentOptions:
        """The user's own Claude Code with Atlas's tools alone: none of its own, none of the
        user's settings, connectors or MCP servers, any other tool refused, nothing kept of the
        session, and none of the engine's keys in its environment, an Anthropic key included
        that would bill the call to an account instead of the plan."""
        tools = [
            SdkMcpTool(
                name=str(tool["name"]),
                description=str(tool.get("description") or ""),
                input_schema=_schema(tool.get("parameters")),
                handler=self._handler(str(tool["name"])),
            )
            for tool in _function_tools(self._run.tools)
        ]
        return ClaudeAgentOptions(
            system_prompt={"type": "file", "path": str(instructions)},
            mcp_servers={"atlas": create_sdk_mcp_server("atlas", tools=tools)},
            tools=[],
            strict_mcp_config=True,
            setting_sources=[],
            can_use_tool=self._may_use,
            hooks={"PreToolUse": [HookMatcher(hooks=[self._pre_tool_use])]},
            max_turns=self._step_cap,
            env=claude_subscription.environment(
                claude_subscription.sign_in_token(self._run.connection)
            ),
            extra_args={"no-session-persistence": None},
            cwd=paths.atlas_home(),
            cli_path=self._claude,
        )

    def _handler(self, name: str) -> Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]:
        async def handle(arguments: dict[str, Any]) -> dict[str, Any]:
            ids = self._ids.get((ATLAS_TOOLS + name, _key(arguments)))
            hooked = bool(ids)
            call_id = ids.popleft() if ids else f"claude_{uuid.uuid4().hex}"
            text = json.dumps(arguments, ensure_ascii=False)
            asked = _Asked(
                ToolCall(call_id, name, text), asyncio.get_running_loop().create_future(), hooked
            )
            self._asked.append(asked)
            self._queue.put_nowait(asked)
            return {"content": [{"type": "text", "text": await asked.answer}]}

        return handle

    async def _pre_tool_use(
        self, data: HookInput, tool_use_id: str | None, _context: HookContext
    ) -> HookJSONOutput:
        if tool_use_id and data["hook_event_name"] == "PreToolUse":
            self._ids[(data["tool_name"], _key(data["tool_input"]))].append(tool_use_id)
        return {}

    async def _may_use(
        self, name: str, _arguments: dict[str, Any], _context: ToolPermissionContext
    ) -> PermissionResult:
        if name.startswith(ATLAS_TOOLS) and name.removeprefix(ATLAS_TOOLS) in self._names:
            return PermissionResultAllow()
        logger.warning("refused Claude a tool that isn't Atlas's: %s", name)
        return PermissionResultDeny(message=NOT_ATLAS)


def _function_tools(tools: object) -> list[JsonObject]:
    return [
        tool
        for tool in cast(list[JsonObject], tools)
        if tool.get("type") == "function" and isinstance(tool.get("name"), str)
    ]


def _schema(parameters: object) -> dict[str, Any]:
    """A tool's parameters as a JSON Schema object the SDK passes on whole: one with no
    `properties` would be read as a map of parameter names to types."""
    schema = cast(dict[str, Any], parameters) if isinstance(parameters, dict) else {}
    return {"type": "object", **schema, "properties": schema.get("properties", {})}


def _key(arguments: object) -> str:
    return json.dumps(arguments, sort_keys=True, ensure_ascii=False)


def usage_of(reported: dict[str, Any]) -> Usage:
    """Claude's usage report as Atlas counts it, at no cost: the user's plan pays for it."""

    def tokens(name: str) -> int:
        value = reported.get(name)
        return value if isinstance(value, int) else 0

    return Usage(
        input_tokens=tokens("input_tokens"),
        cached_tokens=tokens("cache_read_input_tokens"),
        cache_write_tokens=tokens("cache_creation_input_tokens"),
        output_tokens=tokens("output_tokens"),
    )
