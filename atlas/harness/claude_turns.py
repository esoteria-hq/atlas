"""A run's turn on the user's own Claude subscription, whatever its kind: a chat, a Wake-up, a
routine's run, the Coordinator, a Subagent
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import asyncio
import json
import logging
import tempfile
import uuid
from collections import defaultdict, deque
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Sequence
from contextlib import aclosing, suppress
from dataclasses import dataclass, replace
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Literal, Protocol, Self, cast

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
from atlas.config import Effort, execution_policy
from atlas.harness import (
    after_step,
    claude_subscription,
    conversation_notes,
    early_wake,
    plan_limit,
    stopped_calls,
    subscription_choice,
    task_endings,
)
from atlas.harness.after_step import hands_over
from atlas.harness.call_so_far import SoFar, safe_call
from atlas.harness.claude_history import ATLAS_TOOLS, first_message, follow_up
from atlas.harness.compose_instructions import declared_kind
from atlas.harness.control import CallCancelled
from atlas.harness.corrections import sync_instruction_revision, take_corrections
from atlas.harness.events import MessageComplete, RunEvent, RunFailure, ToolComplete
from atlas.harness.loop import compress_due, wrap_up
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool
from atlas.source_evidence import tool_result
from atlas.store import model_holds, model_keys, runs, task_progress, tasks, waits
from atlas.store import sessions as stored
from atlas.store.db import transaction
from atlas.store.sessions import JsonObject, ToolCall, active_history, add_message
from atlas.store.usage import Usage, record_usage
from atlas.text_security import redact
from atlas.tools.registry import from_others, skill_context_prompt

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

NOT_ATLAS = "Only Atlas's tools work here: use the mcp__atlas__ tools you were given."
_NOT_ANSWERED = "Not run: the turn ended."
_DRAIN_SECONDS = 2.0

NOT_SIGNED_IN = (
    "Atlas can't use your Claude subscription: Claude Code isn't signed in. Run `claude` once to"
    " sign in, or choose another in Settings › Language."
)
AT_ITS_LIMIT = (
    "Your Claude plan has reached its usage limit for now. Send this again once it resets."
)
NOT_FINISHED = "Claude stopped before it finished this turn. Send it again."
_FAILURES: dict[str, tuple[str, RunFailure]] = {
    "authentication_failed": (NOT_SIGNED_IN, "your_key"),
    "billing_error": (AT_ITS_LIMIT, "model_busy"),
    "rate_limit": (AT_ITS_LIMIT, "model_busy"),
}


def failure(error: str | None, sign_in: claude_subscription.ClaudeSignIn) -> tuple[str, RunFailure]:
    """What the user reads when Claude's turn failed as its `error` says, signed in as `sign_in`
    says, and whose it is to fix (`subscription_choice.failure`)."""
    return subscription_choice.failure("claude", _FAILURES, error, sign_in, NOT_FINISHED)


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

    async def interrupt(self) -> None: ...

    def receive_response(self) -> AsyncIterator[Message]: ...


type Connect = Callable[[ClaudeAgentOptions], ClaudeClient]


def _sdk_client(options: ClaudeAgentOptions) -> ClaudeClient:
    return ClaudeSDKClient(options)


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
    from finishing."""
    early_wake.begin(run.connection, run.tool_context, offered)
    total = Usage()
    while True:
        async for compacted in compress_due(run):
            yield compacted
        run.skill_note = await skill_context_prompt(
            replace(run.tool_context, catalog=replace(run.tool_context.catalog, offered=offered))
        )
        for taken in await take_corrections(run, cut=None):
            yield taken
        conversation_notes.write(run, grace=False)
        sync_instruction_revision(run)
        spent = (left := _steps_left(run)) <= 0
        if not spent:
            turn = _Turn(run, offered, total, claude, left)
            async with aclosing(turn.events(request)) as events:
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
    task = run.tool_context.run_state.task
    spent = tasks.find(run.connection, task.id) if task else None
    return execution_policy().iterations - (spent.iterations if spent else 0)


@dataclass(frozen=True)
class _Asked:
    """Claude asked to run one of Atlas's tools: the call, and where its result goes back."""

    call: ToolCall
    answer: asyncio.Future[str]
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
        self.spent = False
        self._names = {str(tool["name"]) for tool in _function_tools(run.tools)}
        self._queue: asyncio.Queue[Message | _Asked | _Over] = asyncio.Queue()
        self._ids: defaultdict[tuple[str, str], deque[str]] = defaultdict(deque)
        self._seen: set[str] = set()
        self._early: dict[str, _Asked] = {}
        self._asked: list[_Asked] = []
        self._words = ""
        self._model = "claude"
        self._message_id: str | None = None
        self._nudged_message_id: str | None = None
        self._usage: dict[str, Usage] = {}
        self._recorded: set[str] = set()
        self._error: str | None = None
        # How every session of the turn signs in, which its failure's words follow.
        self._sign_in: claude_subscription.ClaudeSignIn = claude_subscription.signed_in_with(
            run.connection
        )
        sub = model_keys.saved_subagent(run.connection) if run.tool_context.run.subagent else None
        if sub is not None and sub.mode == "subscription" and sub.subscription == "claude":
            self._chosen_model: str | None = sub.model
        else:
            chosen_sub = model_keys.subscription(run.connection)
            self._chosen_model = (
                chosen_sub.model if chosen_sub and chosen_sub.name == "claude" else None
            )
        self._resets_at: float | None = None
        self._ended = False
        self._redirected = False
        self._response_done = False
        self._draining = False

    async def events(self, request: Callable[[], ModelRequest]) -> AsyncGenerator[RunEvent]:
        """The session's events, ending with the run's MessageComplete, or with none when the run
        goes on in a fresh session (for example after compaction or an interrupt timeout)."""
        if subscription_choice.atlas_folder_gone("claude", self._sign_in):
            words = claude_subscription.SIGN_IN_WORDS["atlas-signed-out"]
            model_holds.noted(
                self._run.connection,
                words,
                cause="claude sign-in",
                now=self._run.now(),
                raises=True,
                kind="subscription_auth",
            )
            yield self._failed(words, "your_key")
            return
        body = self._run.transport.responses_body(request())
        # Closing a generator inside the SDK's client would tear its task group down from the wrong
        # frame.
        ending: MessageComplete | None = None
        # On the command line the instructions would pass Linux's longest argument (128 KiB).
        folder = tempfile.TemporaryDirectory(prefix="atlas-claude-")
        instructions = Path(folder.name) / "instructions.md"
        instructions.write_text(str(body["instructions"]), encoding="utf-8")
        try:
            async with open_session(self._options(instructions)) as client:
                await client.query(first_message(cast(list[JsonObject], body["input"])))
                while True:
                    reader = asyncio.ensure_future(self._read(client))
                    try:
                        async for event in self._steps():
                            if isinstance(event, MessageComplete):
                                ending = event
                            else:
                                yield event
                        if not self._redirected or ending is not None:
                            break
                        if not await self._drain_for_redirect(client, reader):
                            break
                    finally:
                        if not reader.done():
                            reader.cancel()
                            with suppress(asyncio.CancelledError):
                                await reader
                        for asked in self._asked:
                            if not asked.answer.done():
                                asked.answer.set_result(_NOT_ANSWERED)
                    if self._run.control.stop_requested:
                        for event in stopped_calls.stop(self._run, self._so_far(), self.total):
                            if isinstance(event, MessageComplete):
                                ending = event
                            else:
                                yield event
                        break
                    compacted_any = False
                    async for compacted in compress_due(self._run):
                        compacted_any = True
                        yield compacted
                    if compacted_any:
                        break
                    if _steps_left(self._run) <= 0:
                        self.spent = True
                        break
                    self._run.skill_note = await skill_context_prompt(
                        replace(
                            self._run.tool_context,
                            catalog=replace(self._run.tool_context.catalog, offered=self._offered),
                        )
                    )
                    taken, prompt = await self._next_follow_up(request)
                    for event in taken:
                        yield event
                    if prompt is None:
                        break
                    self._reset_for_follow_up()
                    await client.query(prompt)
        except CLINotFoundError:
            said = claude_subscription.not_installed(self._sign_in)
            model_holds.noted(
                self._run.connection,
                said,
                cause="claude sign-in",
                now=self._run.now(),
                raises=True,
                kind="subscription_auth",
            )
            ending = self._failed(said, "your_key")
        except TimeoutError:
            logger.warning("the Claude session timed out waiting for output")
            ending = self._failed(NOT_FINISHED, "other")
        except ClaudeSDKError as error:
            logger.warning("the Claude session failed: %s", type(error).__name__)
            ending = self._failed(NOT_FINISHED, "other")
        finally:
            folder.cleanup()
        if ending is not None:
            yield ending

    async def _next_follow_up(
        self, request: Callable[[], ModelRequest]
    ) -> tuple[Sequence[RunEvent], str | None]:
        before = len(cast(list[JsonObject], self._run.transport.responses_body(request())["input"]))
        taken = await take_corrections(self._run, cut=None)
        if not taken:
            return [], None
        conversation_notes.write(self._run, grace=False)
        sync_instruction_revision(self._run)
        after = cast(list[JsonObject], self._run.transport.responses_body(request())["input"])
        return taken, follow_up(after[before:])

    async def _drain_for_redirect(self, client: ClaudeClient, reader: asyncio.Task[None]) -> bool:
        self._draining = True
        try:
            for asked in self._asked:
                if not asked.answer.done():
                    asked.answer.set_result(stopped_calls.CANCELLED_FOR_CORRECTION)
            if not self._response_done and not reader.done():
                await client.interrupt()
            await asyncio.wait_for(asyncio.shield(reader), timeout=_DRAIN_SECONDS)
        except (TimeoutError, ClaudeSDKError):
            return False
        finally:
            self._draining = False
            while not self._queue.empty():
                self._queue.get_nowait()
            self._early.clear()
            self._asked.clear()
            self._ids.clear()
        return True

    def _reset_for_follow_up(self) -> None:
        self._ended = False
        self._redirected = False
        self._response_done = False
        self._words = ""
        self._error = None

    async def _steps(self) -> AsyncGenerator[RunEvent]:
        from atlas import config
        from atlas.harness.model_call_limits import Limits

        control = self._run.control
        limits = Limits.of(config.execution_policy(), quiet_thinking=True)
        wait = limits.first_token
        try:
            while not self._ended:
                if control.has_corrections and not control.stop_requested:
                    self._words = ""
                    self._redirected = True
                    return
                item: Message | _Asked | _Over | None = None
                async with aclosing(
                    control.model_call(self._one_item(wait), cut_when_stuck=True)
                ) as items:
                    async for got in items:
                        item = got
                if item is None:
                    return
                wait = limits.longest
                async for event in self._took(item):
                    yield event
                if isinstance(item, _Over):
                    return
        except CallCancelled:
            if control.stop_requested:
                self._ended = True
                for event in stopped_calls.stop(self._run, self._so_far(), self.total):
                    yield event
            else:
                self._words = ""
                self._redirected = True

    async def _one_item(self, wait: float) -> AsyncGenerator[Message | _Asked | _Over]:
        async with asyncio.timeout(wait):
            item = await self._queue.get()
        yield item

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
            self._error = message.error
            return
        # The plan answered: held work goes on, as after a call on a key (`model_holds.works`).
        model_holds.works(self._run.connection, now=self._run.now())
        self._model = message.model or self._model
        self._message_id = message.message_id
        if message.message_id and message.usage:
            self._usage[message.message_id] = usage_of(message.usage)
        for block in message.content:
            if isinstance(block, TextBlock):
                self._words += block.text
            elif isinstance(block, ToolUseBlock):
                self._seen.add(block.id)

    async def _step(self, asked: _Asked) -> AsyncGenerator[RunEvent]:
        run, call = self._run, asked.call
        task = run.tool_context.run_state.task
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
        run, task = self._run, self._run.tool_context.run_state.task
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
            asked.answer.set_result(self._result(asked.call))
            self._redirected = True
            self._ended = True
            return []
        if done is not None and done.ends_run:
            if done.ok and hands_over(run, asked.call):
                run.control.hand_over()
            ended = MessageComplete(
                "complete", before, usage=self.total, before_steps=bool(before.strip())
            )
            return [self._end(ended)]
        started = done is not None and done.ok and done.name == "Task"
        if started or self._message_id is None or self._message_id != self._nudged_message_id:
            run.delegate_note = ""
            after_step.nudge(run, [asked.call.name], started=started)
            self._nudged_message_id = self._message_id
        conversation_notes.write(run, grace=False)
        run.delegate_note = ""
        asked.answer.set_result(self._result(asked.call))
        return []

    def _finished(self, result: ResultMessage | None) -> list[RunEvent]:
        words, to_type = self._delivered(self._words)
        self._words = ""
        if words.strip() and not self._save(stored.Message("assistant", words)):
            return [self._end(MessageComplete("interrupted", "", usage=self.total))]
        self._record_left()
        if result is not None and result.subtype == "error_max_turns":
            self.spent = self._ended = True
            return []
        failed = result is not None and result.is_error
        if self._error in ("rate_limit", "billing_error"):
            model_holds.noted(
                self._run.connection,
                AT_ITS_LIMIT,
                cause="claude plan limit",
                now=self._run.now(),
                raises=True,
                kind="plan_limit",
                resets_at=self._resets_at,
            )
            if self._error == "rate_limit" and (
                waiting := plan_limit.waits(self._run, self.total, self._resets_at)
            ):
                logger.info("Claude's plan is at its usage limit until %s", self._resets_at)
                return [self._end(waiting)]
        if failed or self._error is not None:
            said, why = failure(self._error, self._sign_in)
            if why == "your_key":
                model_holds.noted(
                    self._run.connection,
                    said,
                    cause="claude sign-in",
                    now=self._run.now(),
                    raises=True,
                    kind="subscription_auth",
                )
            logger.warning(
                "Claude's turn failed: %s %s", result.subtype if result else "", self._error
            )
            return [self._failed(said, why)]
        if self._run.control.has_corrections and not self._run.control.stop_requested:
            self._redirected = True
            self._response_done = True
            self._ended = True
            return []
        answered = MessageComplete("complete", words, usage=self.total, to_type=to_type)
        return [self._end(answered)]

    def _delivered(self, words: str) -> tuple[str, bool | None]:
        to_type = None
        if self._run.tool_context.run.in_compose:
            kind, words = declared_kind(words)
            to_type = kind if words.strip() else None
        filtered = self._run.answer_filter
        return (filtered(words) if filtered else words), to_type

    def _save(self, message: stored.Message) -> bool:
        run, task = self._run, self._run.tool_context.run_state.task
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
        for key in [key for key in self._usage if key not in self._recorded]:
            self._record(self._usage[key], None)
            self._recorded.add(key)

    def _record(self, usage: Usage, message_id: int | None) -> None:
        record_usage(
            self._run.connection,
            self._run.session_id,
            task="run",
            model=self._model,
            usage=usage,
            now=self._run.now(),
            message_id=message_id,
            call_id=None,
        )
        self.total += usage

    def _result(self, call: ToolCall) -> str:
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
                    news=tuple(note.news for note in message.notes if note.news),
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
            model=self._chosen_model,
            effort=claude_effort(self._run.effort),
            system_prompt={"type": "file", "path": str(instructions)},
            mcp_servers={"atlas": create_sdk_mcp_server("atlas", tools=tools)},
            tools=[],
            strict_mcp_config=True,
            setting_sources=[],
            can_use_tool=self._may_use,
            hooks={"PreToolUse": [HookMatcher(hooks=[self._pre_tool_use])]},
            max_turns=self._step_cap,
            env=claude_subscription.environment(self._sign_in),
            extra_args={"no-session-persistence": None},
            cwd=paths.atlas_home(),
            cli_path=self._claude,
        )

    def _handler(self, name: str) -> Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]:
        async def handle(arguments: dict[str, Any]) -> dict[str, Any]:
            if self._draining:
                return {
                    "content": [{"type": "text", "text": stopped_calls.CANCELLED_FOR_CORRECTION}]
                }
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


def claude_effort(effort: Effort) -> Literal["low", "medium", "high", "xhigh", "max"]:
    if effort in ("none", "minimal", "low"):
        return "low"
    if effort == "medium":
        return "medium"
    if effort == "xhigh":
        return "xhigh"
    if effort == "max":
        return "max"
    return "high"


def _function_tools(tools: object) -> list[JsonObject]:
    return [
        tool
        for tool in cast(list[JsonObject], tools)
        if tool.get("type") == "function" and isinstance(tool.get("name"), str)
    ]


def _schema(parameters: object) -> dict[str, Any]:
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
