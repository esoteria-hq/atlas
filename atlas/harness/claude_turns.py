"""A run's turn on the user's own Claude subscription, whatever its kind: a chat, a Wake-up, a
routine's run, the Coordinator, a Subagent
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import asyncio
import json
import logging
import uuid
from collections import defaultdict, deque
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    CLINotFoundError,
    Message,
    RateLimitEvent,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolUseBlock,
)
from claude_agent_sdk.types import HookContext, HookInput, HookJSONOutput

from atlas import paths
from atlas.harness import (
    after_step,
    claude_history,
    claude_subscription,
    conversation_notes,
    early_wake,
    stopped_calls,
    subscription_choice,
    warm_chat_sessions,
)
from atlas.harness import subscription_turn_common as sub_common
from atlas.harness.after_step import hands_over
from atlas.harness.call_so_far import SoFar
from atlas.harness.claude_history import (
    ATLAS_TOOLS,
    PromptPart,
    argument_key,
    function_tools,
)
from atlas.harness.claude_history import claude_effort as claude_effort
from atlas.harness.claude_history import usage_of as usage_of
from atlas.harness.claude_sends import SendStreams, Words
from atlas.harness.claude_turn_helpers import (
    AT_ITS_LIMIT as AT_ITS_LIMIT,
)
from atlas.harness.claude_turn_helpers import (
    NOT_FINISHED as NOT_FINISHED,
)
from atlas.harness.claude_turn_helpers import (
    NOT_SIGNED_IN as NOT_SIGNED_IN,
)
from atlas.harness.claude_turn_helpers import (
    ClaudeClient as ClaudeClient,
)
from atlas.harness.claude_turn_helpers import (
    ClaudeOptionsSpec,
    FinishContext,
    build_agent_options,
    classify_finished,
    note_signed_out,
)
from atlas.harness.claude_turn_helpers import (
    failure as failure,
)
from atlas.harness.control import CallCancelled
from atlas.harness.corrections import sync_instruction_revision, take_corrections
from atlas.harness.events import MessageComplete, RunEvent, RunFailure, ToolComplete
from atlas.harness.loop import compress_due, deliver_reply, refresh_turn_skills, wrap_up
from atlas.harness.model_errors import PlanLimitFailover
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.subscription_parallel import (
    ParallelWave,
    WaveDone,
    WaveEvent,
    poll_wave_and_queue,
)
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool
from atlas.harness.warm_chat_sessions import ClaudeSessionBridge, ClaudeWarmKey, WarmClaudeSession
from atlas.store import model_holds, runs, tasks
from atlas.store import sessions as stored
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.sessions import JsonObject, ToolCall
from atlas.store.usage import Usage
from atlas.tools.registry import SEND_TO_USER

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

NOT_ATLAS = "Only Atlas's tools work here: use the mcp__atlas__ tools you were given."
_NOT_ANSWERED = "Not run: the turn ended."
_DRAIN_SECONDS = 2.0


type _Item = Message | _Asked | Words | _Over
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
    run: "RunContext",
    offered: frozenset[str],
    request: Callable[[], ModelRequest],
    claude: Path,
    *,
    allow_failover: bool = False,
) -> AsyncGenerator[RunEvent]:
    """The chat run's turn on Claude, the user's own `claude` program, ending with one
    MessageComplete: its answer, a call that ended or held the turn, a Stop, or what kept Claude
    from finishing."""
    early_wake.begin(run.connection, run.tool_context, offered)
    total = Usage()
    while True:
        async for compacted in compress_due(run):
            yield compacted
        for taken in await take_corrections(run, cut=None):
            yield taken
        await refresh_turn_skills(run, offered=offered)
        conversation_notes.write(run, grace=False)
        run.relevant_skills = ""
        sync_instruction_revision(run)
        spent = (left := sub_common.steps_left(run)) <= 0
        if not spent:
            spec = _TurnSpec(offered, total, claude, left, allow_failover=allow_failover)
            turn = _Turn(run, spec)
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


@dataclass(frozen=True)
class _TurnSpec:
    offered: frozenset[str]
    total: Usage
    claude: Path
    steps: int
    allow_failover: bool = False


class _Turn:
    """One Claude session of a chat run, from its first message to its end."""

    def __init__(self, run: "RunContext", spec: _TurnSpec) -> None:
        self._run = run
        self._claude = spec.claude
        self._offered = spec.offered
        self._step_cap = spec.steps
        self._allow_failover = spec.allow_failover
        self._cleared_cooldown = False
        self.total = spec.total
        self.spent = False
        self._names = {str(tool["name"]) for tool in function_tools(run.tools)}
        self._queue: asyncio.Queue[_Item] = asyncio.Queue()
        self._wave: ParallelWave[_Asked] = ParallelWave()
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
        self._chosen_model = sub_common.chosen_subscription_model(run, "claude")
        self._code = sub_common.SubscriptionCodeState()
        self._resets_at: float | None = None
        self._can_take_warm = warm_chat_sessions.can_take(run)
        self._reused_warm = False
        self._ended = False
        self._over = False
        self._redirected = False
        self._response_done = False
        self._draining = False
        self._saw_activity = False
        self._broke = False
        self._handed_over = False
        self._settle_asked: _Asked | None = None
        self._sends = SendStreams(ATLAS_TOOLS + SEND_TO_USER)

    async def events(self, request: Callable[[], ModelRequest]) -> AsyncGenerator[RunEvent]:
        """The session's events, ending with the run's MessageComplete, or with none when the run
        goes on in a fresh session (for example after compaction or an interrupt timeout)."""
        if subscription_choice.atlas_folder_gone("claude", self._sign_in):
            yield self._signed_out(claude_subscription.SIGN_IN_WORDS["atlas-signed-out"])
            return
        body = self._run.transport.responses_body(request())
        items = cast(list[JsonObject], body["input"])
        # Closing a generator inside the SDK's client would tear its task group down from the wrong
        # frame.
        ending: MessageComplete | None = None
        handle: WarmClaudeSession | None = None
        reused = False
        parked = False
        try:
            handle, prompt, reused = await self._acquire(body, items)
            handle, reused = await self._send_initial(handle, prompt, body, reused=reused)
            self._reused_warm = reused
            while True:
                reader = asyncio.ensure_future(self._read(handle.client))
                try:
                    async for event in self._sends.settled(self._steps()):
                        if isinstance(event, MessageComplete):
                            ending = event
                        else:
                            yield event
                    if ending is not None:
                        parked = await self._maybe_park(handle, reader, ending, request)
                        break
                    if not self._redirected or not await self._drain(handle.client, reader):
                        break
                finally:
                    if not reader.done():
                        reader.cancel()
                        with suppress(asyncio.CancelledError):
                            await reader
                    for asked in self._asked:
                        if not asked.answer.done():
                            asked.answer.set_result(_NOT_ANSWERED)
                redirect = await sub_common.prepare_redirect(
                    self._run,
                    self._offered,
                    request,
                    sub_common.RedirectInput(self._so_far(), self.total, self._code),
                )
                for event in redirect.events:
                    yield event
                if redirect.ending is not None:
                    ending = redirect.ending
                    break
                if redirect.spent:
                    self.spent = True
                    break
                if redirect.follow_up is None:
                    break
                self._reset_for_follow_up()
                await handle.client.query(claude_history.claude_prompt(redirect.follow_up))
        except CLINotFoundError:
            ending = self._signed_out(claude_subscription.not_installed(self._sign_in))
        except TimeoutError:
            logger.warning("the Claude session timed out waiting for output")
            ending = self._failed(NOT_FINISHED, "other")
        except ClaudeSDKError as error:
            logger.warning("the Claude session failed: %s", type(error).__name__)
            ending = (
                None if reused and not self._saw_activity else self._failed(NOT_FINISHED, "other")
            )
        finally:
            if handle is not None:
                handle.bridge.unbind()
                if not parked:
                    await warm_chat_sessions.close_warm_claude(handle)
        if reused and not self._saw_activity and self._broke:
            return
        if ending is not None:
            yield ending

    def _warm_key(self, body: dict[str, object]) -> ClaudeWarmKey:
        return ClaudeWarmKey(
            claude=self._claude,
            sign_in_key=warm_chat_sessions.sign_in_digest(self._sign_in),
            model=self._chosen_model,
            effort=claude_effort(self._run.effort),
            instructions_sha256=warm_chat_sessions.text_digest(str(body["instructions"])),
            tools_sha256=warm_chat_sessions.json_digest(function_tools(self._run.tools)),
            cwd=paths.atlas_home(),
        )

    async def _acquire(
        self, body: dict[str, object], items: list[JsonObject]
    ) -> tuple[WarmClaudeSession, tuple[PromptPart, ...], bool]:
        key = self._warm_key(body)
        if (
            self._can_take_warm
            and self._run.warm_chats is not None
            and (taken := self._run.warm_chats.take_claude(self._run.session_id, key, items))
            is not None
        ):
            handle, delta = taken
            handle.bridge.bind(self)
            if handle.model:
                self._model = handle.model
                runs.ran_on(self._model)
            return handle, claude_history.follow_up(delta), True
        return await self._open_cold(body, key), claude_history.first_message(items), False

    async def _open_cold(self, body: dict[str, object], key: ClaudeWarmKey) -> WarmClaudeSession:
        bridge = ClaudeSessionBridge(
            frozenset(self._names), not_atlas=NOT_ATLAS, not_answered=_NOT_ANSWERED
        )
        bridge.bind(self)
        return await warm_chat_sessions.open_cold_claude(
            key,
            str(body["instructions"]),
            bridge,
            lambda instructions, br: open_session(self._options(instructions, br)),
        )

    async def _send_initial(
        self,
        handle: WarmClaudeSession,
        prompt: tuple[PromptPart, ...],
        body: dict[str, object],
        *,
        reused: bool,
    ) -> tuple[WarmClaudeSession, bool]:
        try:
            await handle.client.query(claude_history.claude_prompt(prompt))
        except (ClaudeSDKError, OSError):
            if not reused:
                raise
            await warm_chat_sessions.close_warm_claude(handle)
            fresh = await self._open_cold(body, handle.key)
            items = cast(list[JsonObject], body["input"])
            await fresh.client.query(
                claude_history.claude_prompt(claude_history.first_message(items))
            )
            return fresh, False
        return handle, reused

    async def _maybe_park(
        self,
        handle: WarmClaudeSession,
        reader: asyncio.Task[None],
        ending: MessageComplete,
        request: Callable[[], ModelRequest],
    ) -> bool:
        state = sub_common.ParkState(self.spent, self._error is not None, self._handed_over)
        if not sub_common.can_park_warm(self._run, ending, state):
            return False
        settled = (
            await self._drain(
                handle.client,
                reader,
                answer_asked=(self._settle_asked, self._result(self._settle_asked.call)),
            )
            if self._settle_asked is not None
            else self._response_done
        )
        if not settled:
            return False
        handle.model = self._model
        after = cast(list[JsonObject], self._run.transport.responses_body(request())["input"])
        return warm_chat_sessions.park_warm_session(self._run, handle, after)

    async def _drain(
        self,
        client: ClaudeClient,
        reader: asyncio.Task[None],
        *,
        answer_asked: tuple[_Asked, str] | None = None,
    ) -> bool:
        self._draining = True
        try:
            if not self._response_done and not reader.done():
                await client.interrupt()
            if answer_asked is None:
                for asked in self._asked:
                    if not asked.answer.done():
                        asked.answer.set_result(stopped_calls.CANCELLED_FOR_CORRECTION)
            else:
                asked, answer = answer_asked
                if not asked.answer.done():
                    asked.answer.set_result(answer)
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
        self._over = False
        self._redirected = False
        self._response_done = False
        self._words = ""
        self._error = None

    async def _steps(self) -> AsyncGenerator[RunEvent]:
        from atlas import config
        from atlas.harness.model_call_limits import Limits

        control = self._run.control
        limits = Limits.of(config.execution_policy(), quiet_thinking=True)
        try:
            async for event in self._drive_steps(control, limits.first_token, limits.longest):
                yield event
        except CallCancelled:
            if control.stop_requested:
                self._ended = True
                for event in stopped_calls.stop(self._run, self._so_far(), self.total):
                    yield event
            else:
                self._words = ""
                self._redirected = True
        finally:
            await self._wave.cancel_all()

    async def _drive_steps(
        self, control: Any, first_wait: float, longest_wait: float
    ) -> AsyncGenerator[RunEvent]:
        wait = first_wait
        while not self._ended and not self._over:
            if control.has_corrections and not control.stop_requested:
                async for event in self._drain_wave():
                    yield event
                if not self._ended:
                    self._words = ""
                    self._redirected = True
                return
            if self._wave.active:
                async for event in self._poll_active_wave():
                    yield event
            else:
                item = await self._next_idle_item(control, wait)
                if item is None:
                    return
                async for event in self._took(item):
                    yield event
                self._over = isinstance(item, _Over)
            wait = longest_wait

    async def _next_idle_item(self, control: Any, wait: float) -> _Item | None:
        item: _Item | None = None
        async with aclosing(control.model_call(self._one_item(wait), cut_when_stuck=True)) as items:
            async for got in items:
                item = got
        return item

    async def _poll_active_wave(self) -> AsyncGenerator[RunEvent]:
        wave_item, queue_item = await poll_wave_and_queue(self._queue, self._wave)
        if wave_item is not None:
            async for event in self._took_wave(wave_item):
                yield event
        if queue_item is not None and not self._ended:
            async for event in self._took(queue_item):
                yield event
            if isinstance(queue_item, _Over):
                self._over = True

    async def _one_item(self, wait: float) -> AsyncGenerator[_Item]:
        async with asyncio.timeout(wait):
            item = await self._queue.get()
        yield item

    async def _read(self, client: ClaudeClient) -> None:
        try:
            async for message in self._sends.heard(client.receive_response()):
                self._queue.put_nowait(message)
        except ClaudeSDKError as error:
            self._queue.put_nowait(_Over(error))
        else:
            self._queue.put_nowait(_Over())

    async def _took(self, item: _Item) -> AsyncGenerator[RunEvent]:
        match item:
            case Words(event=words) if self._sends.still(words):
                yield words
            case AssistantMessage():
                self._said(item)
                for block in item.content:
                    if self._ended:
                        return
                    if isinstance(block, ToolUseBlock) and (
                        early := self._early.pop(block.id, None)
                    ):
                        async for event in self._dispatch_asked(early):
                            yield event
            case _Asked(call=call) if call.call_id in self._seen or not item.hooked:
                if not item.hooked:
                    # With no id of Claude's, which words on screen are its own isn't known.
                    for taken in self._sends.take_back():
                        yield taken
                async for event in self._dispatch_asked(item):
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
                raw = float(limit.resets_at) if limit.resets_at is not None else None
                norm = raw / 1000.0 if raw is not None and raw > 10_000_000_000 else raw
                self._resets_at = norm if norm is not None and norm > self._run.now() else None
            case ResultMessage():
                async for event in self._drain_wave():
                    yield event
                if not self._ended:
                    for event in self._finished(item):
                        yield event
            case _Over(error=error):
                async for event in self._drain_wave():
                    yield event
                if self._ended:
                    return
                if error is not None:
                    self._broke = True
                    logger.warning("the Claude session broke: %s", type(error).__name__)
                    yield self._failed(NOT_FINISHED, "other")
                else:
                    for event in self._finished(None):
                        yield event
            case _:
                pass

    async def _took_wave(
        self, event: WaveEvent[_Asked] | WaveDone[_Asked]
    ) -> AsyncGenerator[RunEvent]:
        if isinstance(event, WaveEvent):
            yield event.event
            return
        if event.error is not None:
            await self._wave.cancel_all()
            raise event.error
        await sub_common.after_subscription_code_step(self._run, event.item.call, self._code)
        for out in self._after(event.item, event.done, event.before, to_type=event.to_type):
            yield out
        if self._ended:
            await self._wave.cancel_all()

    async def _drain_wave(self) -> AsyncGenerator[RunEvent]:
        while self._wave.active and not self._ended:
            async for out in self._took_wave(await self._wave.next_event()):
                yield out

    async def _dispatch_asked(self, asked: _Asked) -> AsyncGenerator[RunEvent]:
        if not self._wave.can_join(asked.call):
            async for event in self._drain_wave():
                yield event
            if self._ended:
                return
        in_wave = self._wave.can_join(asked.call)
        run, call = self._run, asked.call
        if sub_common.steps_left(run) <= 0:
            self.spent = self._ended = True
            return
        self._saw_activity = True
        before, to_type = deliver_reply(run, self._words)
        if not self._save(stored.Message("assistant", before, tool_calls=[call])):
            yield self._end(MessageComplete("interrupted", "", usage=self.total))
            return
        self._words = ""
        if aborted := sub_common.pre_step_abort(run, call, self._so_far(), self.total):
            self._ended = True
            for event in aborted:
                yield event
            return
        yield tool_start(call, at=run.now())
        if in_wave:
            self._wave.start(
                asked, call, run_tool(run, call, self._offered), before=before, to_type=to_type
            )
            return
        async for event in self._run_sequential(asked, before, to_type=to_type):
            yield event

    async def _run_sequential(
        self, asked: _Asked, before: str, *, to_type: bool | None
    ) -> AsyncGenerator[RunEvent]:
        done: ToolComplete | None = None
        async for event in run_tool(self._run, asked.call, self._offered):
            yield event
            if isinstance(event, ToolComplete):
                done = event
        await sub_common.after_subscription_code_step(self._run, asked.call, self._code)
        for event in self._after(asked, done, before, to_type=to_type):
            yield event

    def _said(self, message: AssistantMessage) -> None:
        self._saw_activity = True
        if message.error is not None:
            self._error = message.error
            return
        # The plan answered: held work goes on, as after a call on a key (`model_holds.works`).
        model_holds.works(self._run.connection, now=self._run.now())
        if not self._cleared_cooldown:
            waterfall_store.clear_cooldown(self._run.connection, "claude")
            self._cleared_cooldown = True
        self._model = message.model or self._model
        self._message_id = message.message_id
        if message.message_id and message.usage:
            self._usage[message.message_id] = usage_of(message.usage)
        for block in message.content:
            if isinstance(block, TextBlock):
                self._words += block.text
            elif isinstance(block, ToolUseBlock):
                self._seen.add(block.id)
        if any(isinstance(block, ToolUseBlock) for block in message.content):
            self._run.guard.begin_turn(message.message_id)

    def _after(
        self, asked: _Asked, done: ToolComplete | None, before: str, *, to_type: bool | None
    ) -> list[RunEvent]:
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
            if warm_chat_sessions.waits_for_user(asked.call):
                self._handed_over = True
            elif warm_chat_sessions.should_park(run):
                self._settle_asked = asked
            ended = MessageComplete(
                "complete",
                before,
                usage=self.total,
                before_steps=bool(before.strip()),
                to_type=to_type,
            )
            return [self._end(ended)]
        started = done is not None and done.ok and done.name == "Task"
        if started or self._message_id is None or self._message_id != self._nudged_message_id:
            run.delegate_note = ""
            if after_step.nudge(run, [asked.call.name], started=started):
                self._nudged_message_id = self._message_id
        conversation_notes.write(run, grace=False)
        run.delegate_note = ""
        asked.answer.set_result(self._result(asked.call))
        return []

    def _finished(self, result: ResultMessage | None) -> list[RunEvent]:
        if result is not None:
            self._response_done = True
        words, to_type = deliver_reply(self._run, self._words)
        self._words = ""
        if words.strip() and not self._save(stored.Message("assistant", words)):
            return [self._end(MessageComplete("interrupted", "", usage=self.total))]
        self._record_left()
        ctx = FinishContext(
            error=self._error,
            sign_in=self._sign_in,
            resets_at=self._resets_at,
            allow_failover=self._allow_failover,
            reused_warm=self._reused_warm,
            total=self.total,
            at_its_limit=AT_ITS_LIMIT,
            failure_for=failure,
            code_state=self._code,
        )
        try:
            decision = classify_finished(self._run, result, words, to_type=to_type, ctx=ctx)
        except PlanLimitFailover:
            self._ended = True
            raise
        if decision.ending is not None:
            return [self._end(decision.ending)]
        self._ended = True
        self.spent = decision.spent
        self._redirected = decision.redirected
        if decision.response_done:
            self._response_done = True
        return []

    def _save(self, message: stored.Message) -> bool:
        return sub_common.save_assistant_message(self._run, message, self._model, self._record_left)

    def _record_left(self, message_id: int | None = None) -> None:
        for key in [key for key in self._usage if key not in self._recorded]:
            self.total += sub_common.record_run_usage(
                self._run, self._model, self._usage[key], message_id
            )
            self._recorded.add(key)

    def _result(self, call: ToolCall) -> str:
        text = sub_common.stored_tool_result(self._run, call, _NOT_ANSWERED)
        return sub_common.consume_code_note(text, self._code)

    def _end(self, ending: MessageComplete) -> MessageComplete:
        self._ended = True
        return ending

    def _signed_out(self, said: str) -> MessageComplete:
        note_signed_out(self._run, said)
        return self._failed(said, "your_key")

    def _failed(self, said: str, why: RunFailure) -> MessageComplete:
        return self._end(MessageComplete("error", "", said, usage=self.total, reason=why))

    def _so_far(self) -> SoFar:
        words, _ = deliver_reply(self._run, self._words)
        return SoFar(self._model, text=words)

    def _options(self, instructions: Path, bridge: ClaudeSessionBridge) -> ClaudeAgentOptions:
        spec = ClaudeOptionsSpec(self._chosen_model, self._step_cap, self._sign_in, self._claude)
        return build_agent_options(self._run, instructions, bridge, spec)

    async def handle_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self._draining:
            return {"content": [{"type": "text", "text": stopped_calls.CANCELLED_FOR_CORRECTION}]}
        ids = self._ids.get((ATLAS_TOOLS + name, argument_key(arguments)))
        hooked = bool(ids)
        call_id = ids.popleft() if ids else f"claude_{uuid.uuid4().hex}"
        text = json.dumps(arguments, ensure_ascii=False)
        asked = _Asked(
            ToolCall(call_id, name, text), asyncio.get_running_loop().create_future(), hooked
        )
        self._asked.append(asked)
        self._queue.put_nowait(asked)
        return {"content": [{"type": "text", "text": await asked.answer}]}

    async def pre_tool_use(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        del context
        if tool_use_id and data["hook_event_name"] == "PreToolUse":
            self._ids[(data["tool_name"], argument_key(data["tool_input"]))].append(tool_use_id)
        return {}
