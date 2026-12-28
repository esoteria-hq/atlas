"""A run's turn on the user's own ChatGPT subscription, whatever its kind
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import asyncio
import json
import logging
import os
import uuid
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from atlas.config import execution_policy
from atlas.harness import (
    codex_compaction,
    codex_program,
    codex_standby,
    codex_subscription,
    codex_wire,
    early_wake,
    plan_limit,
    stopped_calls,
    subscription_choice,
    warm_chat_sessions,
)
from atlas.harness import subscription_turn_common as sub_common
from atlas.harness.call_so_far import SoFar
from atlas.harness.claude_history import PromptPart, first_message, follow_up
from atlas.harness.codex_app_server import CodexBroke, Connection
from atlas.harness.codex_standby import (
    RecycleState,
    check_account,
    close_codex_parts,
    maybe_recycle,
    start_codex_process,
)
from atlas.harness.codex_wire import (
    AT_ITS_LIMIT,
    AT_THE_PLANS_LIMIT,
    FAILURES,
    NOT_FINISHED,
    NOT_SIGNED_IN,
    ON_AN_API_KEY,
    OWN_TOOL,
    error_kind,
    failure,
    refused_words,
    resets_at,
    turn_inputs,
    usage_of,
)
from atlas.harness.control import CallCancelled
from atlas.harness.events import MessageComplete, RunEvent, RunFailure
from atlas.harness.loop import deliver_reply, wrap_up
from atlas.harness.model_errors import PlanLimitFailover
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.subscription_parallel import (
    CodexBatchContext,
    CodexBatchOutcome,
    collect_codex_burst,
    run_codex_batches,
)
from atlas.harness.tool_step import run_tool
from atlas.harness.warm_chat_sessions import (
    CodexWarmKey,
    HistorySnapshot,
    WarmCodexSession,
    can_use_codex_standby,
    close_warm_codex,
    json_digest,
    snapshot_history,
    standby_key_from_warm,
    text_digest,
)
from atlas.store import model_holds, runs, task_progress
from atlas.store import sessions as stored
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import SignInFolder
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.sessions import JsonObject, ToolCall
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

_DRAIN_SECONDS = 2.0
NOT_ATLAS = "Only Atlas's tools work here: use the tools you were given."
__all__ = [
    "AT_ITS_LIMIT",
    "AT_THE_PLANS_LIMIT",
    "FAILURES",
    "NOT_ATLAS",
    "NOT_FINISHED",
    "NOT_SIGNED_IN",
    "ON_AN_API_KEY",
    "OWN_TOOL",
    "codex_turns",
    "error_kind",
    "failure",
    "refused_words",
    "resets_at",
    "turn_inputs",
    "usage_of",
]


async def codex_turns(
    run: "RunContext",
    offered: frozenset[str],
    request: Callable[[], ModelRequest],
    codex: Path,
    *,
    allow_failover: bool = False,
) -> AsyncGenerator[RunEvent]:
    """The run's turn on Codex, the user's own `codex` program, ending with one MessageComplete: its
    answer, a call that ended or held the turn, a Stop, what kept Codex from finishing, or the
    loop's closing call once the quantum's steps are spent."""
    early_wake.begin(run.connection, run.tool_context, offered)
    total = Usage()
    use_standby = True
    overflow_compacted = False
    while True:
        async for prepared in codex_compaction.prepare_turn(
            run, offered, request, check_oversized=not overflow_compacted
        ):
            yield prepared
        if sub_common.steps_left(run) > 0:
            policy = _TurnPolicy(
                allow_failover=allow_failover,
                use_standby=use_standby,
                allow_overflow_retry=not overflow_compacted,
            )
            turn = _Turn(run, offered, total, codex, policy)
            async with aclosing(turn.events(request)) as events:
                async for event in events:
                    yield event
                    if isinstance(event, MessageComplete):
                        return
            total = turn.total
            overflow_compacted = overflow_compacted or turn.overflow_refused
            use_standby = use_standby and not (turn.retried_warm or turn.overflow_refused)
            if not turn.spent:
                continue
        async with aclosing(wrap_up(run, total)) as closing:
            async for event in closing:
                yield event
        return


@dataclass(frozen=True)
class _Ended:
    """Codex ended before its turn completed."""


@dataclass(frozen=True)
class _TurnPolicy:
    allow_failover: bool = False
    use_standby: bool = True
    allow_overflow_retry: bool = True


_DEFAULT_POLICY = _TurnPolicy()


class _Turn:
    """One Codex thread of a run, from its first message to its end."""

    def __init__(
        self,
        run: "RunContext",
        offered: frozenset[str],
        total: Usage,
        codex: Path,
        policy: _TurnPolicy = _DEFAULT_POLICY,
    ) -> None:
        self._run = run
        self._codex = codex
        self._offered = offered
        self._allow_failover = policy.allow_failover
        self._use_standby = policy.use_standby
        self._allow_overflow_retry = policy.allow_overflow_retry
        self._cleared_cooldown = False
        self.total = total
        self.spent = False
        self.retried_warm = False
        self.overflow_refused = False
        self._tools = codex_wire.function_tools(run.tools)
        self._names = {str(tool["name"]) for tool in self._tools}
        self._connection: Connection | None = None
        self._disabled: JsonObject | None = None
        self._thread = ""
        self._turn = ""
        self._words = ""
        self._chosen_model = sub_common.chosen_subscription_model(run, "chatgpt")
        self._code = sub_common.SubscriptionCodeState()
        self._model = codex_program.model(self._chosen_model)
        self._usage: list[Usage] = []
        self._error: str | None = None
        self._sign_in: SignInFolder = "program"
        self._resets_at: float | None = None
        self._can_take_warm = warm_chat_sessions.can_take(run)
        self._completed = False
        self._clean_completed = False
        self._ended = False
        self._redirected = False
        self._saw_activity = False
        self._broke = False
        self._handed_over = False
        self._settling_warm = False

    async def events(self, request: Callable[[], ModelRequest]) -> AsyncGenerator[RunEvent]:
        """The thread's events, ending with the run's MessageComplete, or with none when the run
        goes on in a fresh thread (for example after compaction or an interrupt timeout)."""
        body = self._run.transport.responses_body(request())
        items = cast(list[JsonObject], body["input"])
        ending: MessageComplete | None = None
        sign_in = self._sign_in = codex_subscription.signed_in_with(self._run.connection)
        if subscription_choice.atlas_folder_gone("chatgpt", sign_in):
            words = codex_subscription.SIGN_IN_WORDS["atlas-signed-out"]
            self._note_auth_hold(words)
            yield self._failed(words, "your_key")
            return
        handle: WarmCodexSession | None = None
        reused = False
        parked = False
        try:
            handle, ending, reused = await self._acquire(body, items, sign_in)
            if handle is not None and ending is None:
                while True:
                    async for event in self._steps():
                        if isinstance(event, MessageComplete):
                            ending = event
                        else:
                            yield event
                    if ending is not None:
                        parked = await self._maybe_park(handle, ending, request)
                        if not parked:
                            parked = maybe_recycle(self._run, handle, ending, self._recycle_state())
                        break
                    if not self._redirected:
                        break
                    if not self._completed and not await self._interrupt_and_drain():
                        break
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
                    await self._start_turn(redirect.follow_up)
                if (
                    not parked
                    and not self._completed
                    and not self._broke
                    and self._connection is not None
                ):
                    with suppress(OSError, CodexBroke):
                        await self._connection.ask(
                            "turn/interrupt", {"threadId": self._thread, "turnId": self._turn}
                        )
        except TimeoutError:
            logger.warning("the Codex thread timed out waiting for output")
            ending = self._failed(NOT_FINISHED, "too_slow", retryable=True)
        except OSError:
            said = codex_subscription.not_installed(sign_in)
            self._note_auth_hold(said)
            ending = self._failed(said, "your_key")
        except CodexBroke as broke:
            ending = self._handle_codex_broke(broke, reused=reused)
        finally:
            if self._connection is not None and not parked:
                await self._connection.cancel_pending()
            if handle is not None and not parked:
                await close_warm_codex(handle)
        if self.overflow_refused:
            async for event in codex_compaction.recover_overflow(self._run, request, self.total):
                yield event
            return
        if reused and not self._saw_activity and self._broke:
            self.retried_warm = True
            return
        if ending is not None:
            yield ending

    def _handle_codex_broke(self, broke: CodexBroke, *, reused: bool) -> MessageComplete | None:
        logger.warning("the Codex thread failed: %s", broke)
        if codex_compaction.is_input_length_error(broke):
            if self._allow_overflow_retry:
                self.overflow_refused = True
                return None
            return self._end(codex_compaction.overflow_failed(self._run, self.total))
        if reused and not self._saw_activity:
            self.retried_warm = True
            return None
        return self._failed(NOT_FINISHED, "model_busy", retryable=True)

    def _recycle_state(self) -> RecycleState:
        return RecycleState(
            clean_completed=self._clean_completed,
            spent=self.spent,
            has_error=self._error is not None,
            broke=self._broke,
            handed_over=self._handed_over,
            redirected=self._redirected,
        )

    def _warm_key(self, body: dict[str, object], sign_in: SignInFolder) -> CodexWarmKey:
        return CodexWarmKey(
            codex=self._codex,
            sign_in=sign_in,
            model=self._chosen_model,
            effort=self._run.effort,
            instructions_sha256=text_digest(str(body["instructions"])),
            tools_sha256=json_digest([codex_wire.dynamic_tool(tool) for tool in self._tools]),
            codex_home=os.environ.get("CODEX_HOME", ""),
        )

    async def _acquire(
        self, body: dict[str, object], items: list[JsonObject], sign_in: SignInFolder
    ) -> tuple[WarmCodexSession | None, MessageComplete | None, bool]:
        key = self._warm_key(body, sign_in)
        if self._can_take_warm and self._run.warm_chats is not None:
            taken = self._run.warm_chats.take_codex(self._run.session_id, key, items)
            if taken is not None:
                warm, delta = taken
                if (reused := await self._try_reuse(warm, delta, sign_in)) is not None:
                    return reused
        if (
            self._use_standby
            and can_use_codex_standby(self._run)
            and (standby := await self._try_standby(body, key, sign_in)) is not None
        ):
            return standby
        return await self._open_cold(body, key, sign_in)

    async def _try_reuse(
        self, warm: WarmCodexSession, delta: list[JsonObject], sign_in: SignInFolder
    ) -> tuple[WarmCodexSession | None, MessageComplete | None, bool] | None:
        try:
            checked = await check_account(warm.opened)
            if (refused := self._refused(checked, sign_in)) is not None:
                await close_warm_codex(warm)
                return None, refused, False
            self._connection, self._thread, self._model = (
                warm.opened.connection,
                warm.thread_id,
                warm.model,
            )
            runs.ran_on(self._model)
            await self._start_turn(follow_up(delta))
        except (CodexBroke, OSError) as error:
            await close_warm_codex(warm)
            self._connection = None
            if isinstance(error, CodexBroke) and codex_compaction.is_input_length_error(error):
                raise
            return None
        return warm, None, True

    async def _try_standby(
        self, body: dict[str, object], key: CodexWarmKey, sign_in: SignInFolder
    ) -> tuple[WarmCodexSession | None, MessageComplete | None, bool] | None:
        assert self._run.warm_chats is not None
        standby = self._run.warm_chats.take_codex_standby(standby_key_from_warm(key))
        if standby is None:
            return None
        try:
            checked = await check_account(standby.opened)
            if (refused := self._refused(checked, sign_in)) is not None:
                await codex_standby.close_standby(standby)
                return None, refused, False
            self._connection = checked.connection
            self._disabled = standby.disabled
            await self._start(checked, body)
        except (CodexBroke, OSError) as error:
            await codex_standby.close_standby(standby)
            self._connection = None
            self._disabled = None
            if isinstance(error, CodexBroke) and codex_compaction.is_input_length_error(error):
                raise
            return None
        warm = WarmCodexSession(
            key,
            standby.server,
            checked,
            self._thread,
            self._model,
            standby.folder,
            HistorySnapshot(()),
            disabled=standby.disabled,
        )
        return warm, None, True

    async def _open_cold(
        self,
        body: dict[str, object],
        key: CodexWarmKey,
        sign_in: SignInFolder,
    ) -> tuple[WarmCodexSession | None, MessageComplete | None, bool]:
        started = await start_codex_process(
            self._codex, sign_in, chosen_model=self._chosen_model, effort=self._run.effort
        )
        try:
            if (refused := self._refused(started.opened, sign_in)) is not None:
                await close_codex_parts(started.server, started.folder)
                return None, refused, False
            self._connection = started.opened.connection
            self._disabled = started.disabled
            await self._start(started.opened, body)
        except BaseException:
            await close_codex_parts(started.server, started.folder)
            raise
        warm = WarmCodexSession(
            key,
            started.server,
            started.opened,
            self._thread,
            self._model,
            started.folder,
            HistorySnapshot(()),
            disabled=started.disabled,
        )
        return warm, None, False

    async def _maybe_park(
        self,
        handle: WarmCodexSession,
        ending: MessageComplete,
        request: Callable[[], ModelRequest],
    ) -> bool:
        if not self._can_park(ending):
            return False
        settled = await self._interrupt_and_drain() if self._settling_warm else self._completed
        if not settled or self._run.warm_chats is None:
            return False
        after = cast(list[JsonObject], self._run.transport.responses_body(request())["input"])
        handle.history = snapshot_history(after)
        self._run.warm_chats.park(self._run.session_id, handle)
        return True

    def _can_park(self, ending: MessageComplete) -> bool:
        state = sub_common.ParkState(self.spent, self._error is not None, self._handed_over)
        return sub_common.can_park_warm(self._run, ending, state)

    def _note_auth_hold(self, words: str) -> None:
        model_holds.noted(
            self._run.connection,
            words,
            cause="chatgpt sign-in",
            now=self._run.now(),
            raises=True,
            kind="subscription_auth",
        )

    def _refused(
        self, codex: codex_program.Opened, sign_in: SignInFolder
    ) -> MessageComplete | None:
        if (words := refused_words(codex.account, sign_in)) is None:
            return None
        logger.warning("Codex isn't signed in with ChatGPT: %s", codex.account)
        self._note_auth_hold(words)
        return self._failed(words, "your_key")

    async def _start(self, codex: codex_program.Opened, body: dict[str, object]) -> None:
        tools = [codex_wire.dynamic_tool(tool) for tool in self._tools]
        self._thread, self._model = await codex_program.start_thread(
            codex, tools, str(body["instructions"]), disabled=self._disabled
        )
        runs.ran_on(self._model)
        codex_wire.log_session_start(codex, self._model, len(self._tools))
        parts = first_message(
            cast(list[JsonObject], body["input"]), sub_common.codex_opening(self._run)
        )
        await self._start_turn(parts)

    async def _start_turn(self, parts: Sequence[PromptPart]) -> None:
        assert self._connection is not None
        turn = await self._connection.request(
            "turn/start",
            {
                "threadId": self._thread,
                "input": turn_inputs(parts),
            },
        )
        self._turn = str(cast(JsonObject, turn.get("turn") or {}).get("id") or "")

    async def _interrupt_and_drain(self) -> bool:
        assert self._connection is not None
        try:
            async with asyncio.timeout(_DRAIN_SECONDS):
                await self._connection.request(
                    "turn/interrupt", {"threadId": self._thread, "turnId": self._turn}
                )
                while True:
                    message = await self._connection.next()
                    if message is None:
                        self._broke = True
                        return False
                    match message:
                        case {"method": "item/tool/call", "id": asked}:
                            await self._connection.answer(
                                asked,
                                codex_wire.tool_answer(
                                    stopped_calls.CANCELLED_FOR_CORRECTION, success=False
                                ),
                            )
                        case {"method": str() as method, "id": asked}:
                            await self._decline(method, asked)
                        case {"method": "turn/completed"} if self._for_this_turn(message):
                            self._completed = True
                            return True
                        case _:
                            pass
        except TimeoutError:
            return False
        except (CodexBroke, OSError):
            self._broke = True
            return False

    def _reset_for_follow_up(self) -> None:
        self._completed = False
        self._clean_completed = False
        self._ended = False
        self._redirected = False
        self._words = ""
        self._error = None

    async def _steps(self) -> AsyncGenerator[RunEvent]:
        from atlas.harness.model_call_limits import Limits

        control = self._run.control
        limits = Limits.of(execution_policy(), quiet_thinking=True)
        wait = limits.first_token
        try:
            while not self._ended:
                if control.has_corrections and not control.stop_requested:
                    self._words = ""
                    self._redirected = True
                    return
                message: JsonObject | _Ended | None = None
                async with aclosing(
                    control.model_call(self._one_message(wait), cut_when_stuck=True)
                ) as messages:
                    async for got in messages:
                        message = got
                if message is None:
                    return
                wait = limits.longest
                async for event in self._took(message):
                    yield event
                if isinstance(message, _Ended) or message.get("method") == "turn/completed":
                    return
        except CallCancelled:
            if control.stop_requested:
                self._ended = True
                for event in stopped_calls.stop(self._run, self._so_far(), self.total):
                    yield event
            else:
                self._words = ""
                self._redirected = True

    async def _one_message(self, wait: float) -> AsyncGenerator[JsonObject | _Ended]:
        assert self._connection is not None
        async with asyncio.timeout(wait):
            while True:
                message = await self._connection.next()
                if message is None:
                    yield _Ended()
                    return
                if "id" in message or self._for_this_turn(message):
                    yield message
                    return

    def _answered(self) -> None:
        """The plan's model answered: held work goes on, as after a call on a key
        (`model_holds.works`)."""
        self._saw_activity = True
        model_holds.works(self._run.connection, now=self._run.now())
        if not self._cleared_cooldown:
            waterfall_store.clear_cooldown(self._run.connection, "chatgpt")
            self._cleared_cooldown = True

    def _for_this_turn(self, message: JsonObject) -> bool:
        return codex_wire.matches_turn(message, self._thread, self._turn)

    async def _took(self, message: JsonObject | _Ended) -> AsyncGenerator[RunEvent]:
        match message:
            case {"method": "item/tool/call", "id": asked, "params": {**params}}:
                self._answered()
                async for event in self._call(asked, cast(JsonObject, params)):
                    yield event
            case {"method": str() as method, "id": asked}:
                await self._decline(method, asked)
            case {"method": "item/completed", "params": {"item": {"type": "agentMessage", **item}}}:
                self._answered()
                self._words += str(item.get("text") or "")
            case {
                "method": "item/started",
                "params": {"item": {"type": str() as kind, **rest}},
            } if kind not in codex_program.CODEX_MAY:
                logger.warning(
                    "Codex started a tool of its own: %s",
                    codex_program.own_tool_label({"type": kind, **rest}),
                )
                yield self._failed(OWN_TOOL, "other")
            case {"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {**usage}}}:
                self._usage.append(usage_of(cast(JsonObject, usage.get("last") or {})))
            case {"method": "account/rateLimits/updated", "params": {**params}}:
                self._resets_at = (
                    codex_wire.rate_limit_reset(
                        cast(JsonObject, params), now=self._run.now(), read_resets=resets_at
                    )
                    or self._resets_at
                )
            case {"method": "error", "params": {"error": {**error}, "willRetry": False}}:
                self._error = error_kind(cast(JsonObject, error))
            case {"method": "turn/completed", "params": {"turn": {**turn}}}:
                self._completed = True
                for event in self._finished(cast(JsonObject, turn)):
                    yield event
            case _Ended() if not self._ended:
                self._broke = True
                logger.warning("Codex ended before its turn completed")
                yield self._failed(NOT_FINISHED, "model_busy", retryable=True)
            case _:
                pass

    async def _decline(self, method: str, asked: object) -> None:
        assert self._connection is not None
        logger.warning("declined Codex's %s", method)
        if (declined := codex_program.DECLINE.get(method)) is not None:
            await self._connection.answer(asked, declined)
        else:
            await self._connection.refuse(asked, codex_program.DECLINED)

    async def _call(self, asked: object, params: JsonObject) -> AsyncGenerator[RunEvent]:
        assert self._connection is not None
        burst = await collect_codex_burst(
            self._connection, (asked, params), matches_turn=self._for_this_turn
        )
        valid: list[tuple[object, ToolCall]] = []
        for req_id, req_params in burst:
            name = str(req_params.get("tool") or "")
            if name not in self._names or req_params.get("namespace"):
                logger.warning("refused Codex a tool that isn't Atlas's: %s", name)
                await self._connection.answer(
                    req_id, codex_wire.tool_answer(NOT_ATLAS, success=False)
                )
                continue
            call_id = str(req_params.get("callId") or f"codex_{uuid.uuid4().hex}")
            arguments = json.dumps(req_params.get("arguments") or {}, ensure_ascii=False)
            valid.append((req_id, ToolCall(call_id, name, arguments)))
        if not valid:
            return
        async for event in self._step_batch([call for _, call in valid]):
            yield event
        if not self._ended or self._redirected or self._settling_warm:
            for req_id, call in valid:
                await self._connection.answer(
                    req_id, codex_wire.tool_answer(self._result(call), success=True)
                )

    async def _step_batch(self, calls: Sequence[ToolCall]) -> AsyncGenerator[RunEvent]:
        run = self._run
        if sub_common.steps_left(run) <= 0:
            self.spent = self._ended = True
            return
        before, to_type = deliver_reply(run, self._words)
        if not self._save(stored.Message("assistant", before, tool_calls=list(calls))):
            yield self._end(MessageComplete("interrupted", "", usage=self.total))
            return
        self._words = ""
        outcome = CodexBatchOutcome()
        context = CodexBatchContext(
            offered=self._offered,
            before=before,
            to_type=to_type,
            so_far=self._so_far,
            total=lambda: self.total,
            run_tool=run_tool,
            code_state=self._code,
        )
        async for event in run_codex_batches(run, calls, context, outcome):
            yield event
        if outcome.ended:
            self._ended = True
        if outcome.redirected:
            self._redirected = True
        if outcome.handed_over:
            self._handed_over = True
        if outcome.settling_warm:
            self._settling_warm = True

    def _finished(self, turn: JsonObject) -> list[RunEvent]:
        words, to_type = deliver_reply(self._run, self._words)
        self._words = ""
        if words.strip() and not self._save(stored.Message("assistant", words)):
            return [self._end(MessageComplete("interrupted", "", usage=self.total))]
        self._record_left()
        status = turn.get("status")
        if status != "completed":
            error = turn.get("error")
            kind = error_kind(cast(JsonObject, error)) if isinstance(error, dict) else None
            err = kind or self._error
            if err in AT_THE_PLANS_LIMIT:
                now = self._run.now()
                safe_reset = (
                    self._resets_at
                    if self._resets_at is not None and self._resets_at > now
                    else None
                )
                waterfall_store.record_cooldown(
                    self._run.connection,
                    "chatgpt",
                    now=now,
                    resets_at=safe_reset,
                    reason=err,
                )
                if self._allow_failover:
                    self._ended = True
                    raise PlanLimitFailover("chatgpt", safe_reset, self.total)
                model_holds.noted(
                    self._run.connection,
                    AT_ITS_LIMIT,
                    cause="chatgpt plan limit",
                    now=now,
                    raises=True,
                    kind="plan_limit",
                    resets_at=safe_reset,
                )
                met = PlanLimit("ChatGPT", AT_ITS_LIMIT, safe_reset)
                if waiting := plan_limit.waits(self._run, self.total, met):
                    logger.info("ChatGPT's plan is at its Codex usage limit until %s", safe_reset)
                    return [self._end(waiting)]
            said, why = failure(err, self._sign_in)
            if why == "your_key":
                self._note_auth_hold(said)
            logger.warning("Codex's turn failed: %s %s", status, err)
            return [self._failed(said, why, retryable=(why == "model_busy"))]
        if sub_common.should_redirect_on_finish(self._run, words, self._code):
            self._redirected = True
            self._ended = True
            return []
        self._clean_completed = True
        answered = MessageComplete("complete", words, usage=self.total, to_type=to_type)
        return [self._end(answered)]

    def _save(self, message: stored.Message) -> bool:
        return sub_common.save_assistant_message(self._run, message, self._model, self._record_left)

    def _record_left(self, message_id: int | None = None) -> None:
        taken, self._usage = self._usage, []
        for usage in taken:
            self.total += sub_common.record_run_usage(self._run, self._model, usage, message_id)

    def _result(self, call: ToolCall) -> str:
        text = sub_common.stored_tool_result(self._run, call, "Not run: the turn ended.")
        return sub_common.consume_code_note(text, self._code)

    def _end(self, ending: MessageComplete) -> MessageComplete:
        self._ended = True
        return ending

    def _failed(self, said: str, why: RunFailure, *, retryable: bool = False) -> MessageComplete:
        task = self._run.tool_context.run_state.task
        if (
            retryable
            and task is not None
            and not (task.trigger == "chat" and self._run.tool_context.run.users_words)
            and not self._run.tool_context.run.in_compose
            and task_progress.defer(
                self._run.connection,
                task,
                now=self._run.now(),
                asked=None,
                most=execution_policy().model_api_attempts,
            )
        ):
            return self._end(
                MessageComplete("yielded", "", usage=self.total, retry_after=self._run.now())
            )
        return self._end(MessageComplete("error", "", said, usage=self.total, reason=why))

    def _so_far(self) -> SoFar:
        words, _ = deliver_reply(self._run, self._words)
        return SoFar(self._model, text=words)
