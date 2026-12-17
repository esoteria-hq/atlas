"""A run's turn on the user's own ChatGPT subscription, whatever its kind
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import asyncio
import json
import logging
import os
import uuid
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, cast

from atlas.config import execution_policy
from atlas.harness import (
    after_step,
    codex_program,
    codex_subscription,
    conversation_notes,
    early_wake,
    plan_limit,
    stopped_calls,
    subscription_choice,
    warm_chat_sessions,
)
from atlas.harness.after_step import hands_over
from atlas.harness.call_so_far import SoFar
from atlas.harness.claude_history import PromptPart, first_message, follow_up
from atlas.harness.codex_app_server import CodexBroke, Connection
from atlas.harness.codex_wire import (
    dynamic_tool as _dynamic,
)
from atlas.harness.codex_wire import (
    error_kind as error_kind,
)
from atlas.harness.codex_wire import (
    function_tools as _function_tools,
)
from atlas.harness.codex_wire import (
    resets_at as resets_at,
)
from atlas.harness.codex_wire import (
    tool_answer as _answer,
)
from atlas.harness.codex_wire import (
    turn_inputs as turn_inputs,
)
from atlas.harness.codex_wire import (
    usage_of as usage_of,
)
from atlas.harness.control import CallCancelled
from atlas.harness.corrections import sync_instruction_revision, take_corrections
from atlas.harness.events import MessageComplete, RunEvent, RunFailure, ToolComplete
from atlas.harness.loop import compress_due, deliver_reply, refresh_turn_skills, wrap_up
from atlas.harness.model_errors import PlanLimitFailover
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.subscription_turn_common import (
    ParkState,
    can_park_warm,
    chosen_subscription_model,
    pre_step_abort,
    prepare_redirect,
    record_run_usage,
    save_assistant_message,
    steps_left,
    stored_tool_result,
)
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool
from atlas.harness.warm_chat_sessions import (
    CodexWarmKey,
    HistorySnapshot,
    WarmCodexSession,
    close_codex_parts,
    close_warm_codex,
    json_digest,
    open_codex_process,
    snapshot_history,
    text_digest,
    waits_for_user,
)
from atlas.store import model_holds, runs, task_progress, tasks
from atlas.store import sessions as stored
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject, ToolCall
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

_OPENING = "The chat so far, from Atlas's record. Call one tool at a time."
_DRAIN_SECONDS = 2.0
NOT_ATLAS = "Only Atlas's tools work here: use the tools you were given."

NOT_SIGNED_IN = (
    "Atlas can't use your ChatGPT subscription: Codex isn't signed in. Run `codex login` once and"
    " sign in with ChatGPT, or choose another in Settings › Language."
)
ON_AN_API_KEY = (
    "Atlas can't use your ChatGPT subscription: Codex here is signed in with an API key. Run"
    " `codex logout`, then `codex login` and sign in with ChatGPT, or choose another in"
    " Settings › Language."
)
AT_ITS_LIMIT = (
    "Your ChatGPT plan has reached its Codex usage limit for now. Send this again once it resets."
)
NOT_FINISHED = "Codex stopped before it finished this turn. Send it again."
OWN_TOOL = (
    "Codex started a tool of its own, which Atlas doesn't allow, so Atlas stopped this turn. Send"
    " it again, or switch back to a key in Settings › Language."
)
FAILURES: dict[str, tuple[str, RunFailure]] = {
    "unauthorized": (NOT_SIGNED_IN, "your_key"),
    "usageLimitExceeded": (AT_ITS_LIMIT, "model_busy"),
    "rateLimitExceeded": (AT_ITS_LIMIT, "model_busy"),
    "serverOverloaded": (NOT_FINISHED, "model_busy"),
}
AT_THE_PLANS_LIMIT = frozenset({"usageLimitExceeded", "rateLimitExceeded"})


def failure(kind: str | None, sign_in: SignInFolder) -> tuple[str, RunFailure]:
    """What the user reads when Codex's turn failed as `kind` (`error_kind`) says, signed in from
    the folder `sign_in` names, and whose it is to fix (`subscription_choice.failure`)."""
    return subscription_choice.failure("chatgpt", FAILURES, kind, sign_in, NOT_FINISHED)


def refused_words(account: codex_program.Account, sign_in: SignInFolder) -> str | None:
    """What the user reads when Codex isn't signed in with ChatGPT from the folder `sign_in`
    names, which nothing runs on: an API key would bill an account instead of the plan; None when
    it is."""
    match account:
        case "chatgpt":
            return None
        case "signed-out" if sign_in == "atlas":
            return codex_subscription.SIGN_IN_WORDS["atlas-signed-out"]
        case "signed-out":
            return NOT_SIGNED_IN
        case "api-key" if sign_in == "atlas":
            return codex_subscription.SIGN_IN_WORDS["atlas-api-account"]
        case "api-key":
            return ON_AN_API_KEY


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
    while True:
        async for compacted in compress_due(run):
            yield compacted
        for taken in await take_corrections(run, cut=None):
            yield taken
        await refresh_turn_skills(run, offered=offered)
        conversation_notes.write(run, grace=False)
        run.relevant_skills = ""
        sync_instruction_revision(run)
        spent = steps_left(run) <= 0
        if not spent:
            turn = _Turn(run, offered, total, codex, allow_failover=allow_failover)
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
class _Ended:
    """Codex ended before its turn completed."""


class _Turn:
    """One Codex thread of a run, from its first message to its end."""

    def __init__(
        self,
        run: "RunContext",
        offered: frozenset[str],
        total: Usage,
        codex: Path,
        *,
        allow_failover: bool = False,
    ) -> None:
        self._run = run
        self._codex = codex
        self._offered = offered
        self._allow_failover = allow_failover
        self._cleared_cooldown = False
        self.total = total
        self.spent = False
        self._tools = _function_tools(run.tools)
        self._names = {str(tool["name"]) for tool in self._tools}
        self._connection: Connection | None = None
        self._thread = ""
        self._turn = ""
        self._words = ""
        self._chosen_model = chosen_subscription_model(run, "chatgpt")
        self._model = codex_program.model(self._chosen_model)
        self._usage: list[Usage] = []
        self._error: str | None = None
        self._sign_in: SignInFolder = "program"
        self._resets_at: float | None = None
        self._warm_eligible = warm_chat_sessions.eligible(run)
        self._completed = False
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
            model_holds.noted(
                self._run.connection,
                words,
                cause="chatgpt sign-in",
                now=self._run.now(),
                raises=True,
                kind="subscription_auth",
            )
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
                        break
                    if not self._redirected:
                        break
                    if not self._completed and not await self._interrupt_and_drain():
                        break
                    redirect = await prepare_redirect(
                        self._run, self._offered, self._so_far(), self.total, request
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
                if not parked and not self._completed and self._connection is not None:
                    await self._connection.ask(
                        "turn/interrupt", {"threadId": self._thread, "turnId": self._turn}
                    )
        except TimeoutError:
            logger.warning("the Codex thread timed out waiting for output")
            ending = self._failed(NOT_FINISHED, "too_slow", retryable=True)
        except OSError:
            said = codex_subscription.not_installed(sign_in)
            model_holds.noted(
                self._run.connection,
                said,
                cause="chatgpt sign-in",
                now=self._run.now(),
                raises=True,
                kind="subscription_auth",
            )
            ending = self._failed(said, "your_key")
        except CodexBroke as broke:
            logger.warning("the Codex thread failed: %s", broke)
            ending = (
                None
                if reused and not self._saw_activity
                else self._failed(NOT_FINISHED, "model_busy", retryable=True)
            )
        finally:
            if handle is not None and not parked:
                await close_warm_codex(handle)
        if reused and not self._saw_activity and self._broke:
            return
        if ending is not None:
            yield ending

    def _warm_key(self, body: dict[str, object], sign_in: SignInFolder) -> CodexWarmKey:
        return CodexWarmKey(
            codex=self._codex,
            sign_in=sign_in,
            model=self._chosen_model,
            effort=self._run.effort,
            instructions_sha256=text_digest(str(body["instructions"])),
            tools_sha256=json_digest([_dynamic(tool) for tool in self._tools]),
            codex_home=os.environ.get("CODEX_HOME", ""),
        )

    async def _acquire(
        self, body: dict[str, object], items: list[JsonObject], sign_in: SignInFolder
    ) -> tuple[WarmCodexSession | None, MessageComplete | None, bool]:
        key = self._warm_key(body, sign_in)
        if self._warm_eligible and self._run.warm_chats is not None:
            taken = self._run.warm_chats.take_codex(self._run.session_id, key, items)
            if taken is not None:
                warm, delta = taken
                reused = await self._try_reuse(warm, delta, sign_in)
                if reused is not None:
                    return reused
        return await self._open_cold(body, items, key, sign_in)

    async def _try_reuse(
        self, warm: WarmCodexSession, delta: list[JsonObject], sign_in: SignInFolder
    ) -> tuple[WarmCodexSession | None, MessageComplete | None, bool] | None:
        try:
            found = await warm.opened.connection.request("account/read", {})
            account, plan, email = codex_program.parse_account(found.get("account"))
            checked = replace(warm.opened, account=account, plan=plan, email=email)
            if (refused := self._refused(checked, sign_in)) is not None:
                await close_warm_codex(warm)
                return None, refused, False
            self._connection = warm.opened.connection
            self._thread = warm.thread_id
            self._model = warm.model
            runs.ran_on(self._model)
            await self._start_turn(follow_up(delta))
        except (CodexBroke, OSError):
            await close_warm_codex(warm)
            self._connection = None
            return None
        return warm, None, True

    async def _open_cold(
        self,
        body: dict[str, object],
        items: list[JsonObject],
        key: CodexWarmKey,
        sign_in: SignInFolder,
    ) -> tuple[WarmCodexSession | None, MessageComplete | None, bool]:
        server, codex, folder = await open_codex_process(
            self._codex, sign_in, chosen_model=self._chosen_model, effort=self._run.effort
        )
        try:
            if (refused := self._refused(codex, sign_in)) is not None:
                await close_codex_parts(server, folder)
                return None, refused, False
            self._connection = codex.connection
            await self._start(codex, body)
        except BaseException:
            await close_codex_parts(server, folder)
            raise
        warm = WarmCodexSession(
            key, server, codex, self._thread, self._model, folder, HistorySnapshot(())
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
        state = ParkState(
            self._warm_eligible, self.spent, self._error is not None, self._handed_over
        )
        return can_park_warm(self._run, ending, state)

    def _refused(
        self, codex: codex_program.Opened, sign_in: SignInFolder
    ) -> MessageComplete | None:
        if (words := refused_words(codex.account, sign_in)) is None:
            return None
        logger.warning("Codex isn't signed in with ChatGPT: %s", codex.account)
        model_holds.noted(
            self._run.connection,
            words,
            cause="chatgpt sign-in",
            now=self._run.now(),
            raises=True,
            kind="subscription_auth",
        )
        return self._failed(words, "your_key")

    async def _start(self, codex: codex_program.Opened, body: dict[str, object]) -> None:
        tools = [_dynamic(tool) for tool in self._tools]
        self._thread, self._model = await codex_program.start_thread(
            codex, tools, str(body["instructions"])
        )
        runs.ran_on(self._model)
        logger.info(
            "ChatGPT subscription session: account=%s plan=%s codex=%s model=%s tools=%d"
            " (Atlas's only; Codex's own off: %d)",
            codex.account,
            codex.plan,
            codex.version,
            self._model,
            len(self._tools),
            len(codex_program.SWITCHED_OFF),
        )
        if note := codex_program.version_note(codex.version):
            logger.warning("%s", note)
        parts = first_message(cast(list[JsonObject], body["input"]), _OPENING)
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
                        return False
                    match message:
                        case {"method": "item/tool/call", "id": asked}:
                            await self._connection.answer(
                                asked,
                                _answer(stopped_calls.CANCELLED_FOR_CORRECTION, success=False),
                            )
                        case {"method": str() as method, "id": asked}:
                            await self._decline(method, asked)
                        case {"method": "turn/completed"}:
                            self._completed = True
                            return True
                        case _:
                            pass
        except (TimeoutError, CodexBroke):
            return False

    def _reset_for_follow_up(self) -> None:
        self._completed = False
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
        raw_params = message.get("params")
        if not isinstance(raw_params, dict):
            return True
        params = cast(JsonObject, raw_params)
        turn_id: object = params.get("turnId")
        if turn_id is None and isinstance(raw_turn := params.get("turn"), dict):
            turn_id = cast(JsonObject, raw_turn).get("id")
        return not (self._turn and isinstance(turn_id, str) and turn_id != self._turn)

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
            case {"method": "account/rateLimits/updated", "params": {"rateLimits": {**limits}}}:
                self._resets_at = resets_at(cast(JsonObject, limits)) or self._resets_at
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
        name = str(params.get("tool") or "")
        if name not in self._names or params.get("namespace"):
            logger.warning("refused Codex a tool that isn't Atlas's: %s", name)
            await self._connection.answer(asked, _answer(NOT_ATLAS, success=False))
            return
        call_id = str(params.get("callId") or f"codex_{uuid.uuid4().hex}")
        arguments = json.dumps(params.get("arguments") or {}, ensure_ascii=False)
        call = ToolCall(call_id, name, arguments)
        async for event in self._step(call):
            yield event
        if not self._ended or self._redirected or self._settling_warm:
            await self._connection.answer(asked, _answer(self._result(call), success=True))

    async def _step(self, call: ToolCall) -> AsyncGenerator[RunEvent]:
        run = self._run
        if steps_left(run) <= 0:
            self.spent = self._ended = True
            return
        before, to_type = deliver_reply(run, self._words)
        if not self._save(stored.Message("assistant", before, tool_calls=[call])):
            yield self._end(MessageComplete("interrupted", "", usage=self.total))
            return
        self._words = ""
        if aborted := pre_step_abort(run, call, self._so_far(), self.total):
            self._ended = True
            for event in aborted:
                yield event
            return
        done: ToolComplete | None = None
        yield tool_start(call, at=run.now())
        async for event in run_tool(run, call, self._offered):
            yield event
            if isinstance(event, ToolComplete):
                done = event
        for event in self._after(call, done, before, to_type=to_type):
            yield event

    def _after(
        self, call: ToolCall, done: ToolComplete | None, before: str, *, to_type: bool | None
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
            self._redirected = True
            self._ended = True
            return []
        if done is not None and done.ends_run:
            if done.ok and hands_over(run, call):
                run.control.hand_over()
            if waits_for_user(call):
                self._handed_over = True
            elif self._warm_eligible:
                self._settling_warm = True
            ended = MessageComplete(
                "complete",
                before,
                usage=self.total,
                before_steps=bool(before.strip()),
                to_type=to_type,
            )
            return [self._end(ended)]
        started = done is not None and done.ok and done.name == "Task"
        run.delegate_note = ""
        after_step.nudge(run, [call.name], started=started)
        conversation_notes.write(run, grace=False)
        run.delegate_note = ""
        return []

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
                waterfall_store.record_cooldown(
                    self._run.connection,
                    "chatgpt",
                    now=self._run.now(),
                    resets_at=self._resets_at,
                    reason=err,
                )
                if self._allow_failover:
                    self._ended = True
                    raise PlanLimitFailover("chatgpt", self._resets_at, self.total)
                model_holds.noted(
                    self._run.connection,
                    AT_ITS_LIMIT,
                    cause="chatgpt plan limit",
                    now=self._run.now(),
                    raises=True,
                    kind="plan_limit",
                    resets_at=self._resets_at,
                )
                if waiting := plan_limit.waits(self._run, self.total, self._resets_at):
                    logger.info(
                        "ChatGPT's plan is at its Codex usage limit until %s", self._resets_at
                    )
                    return [self._end(waiting)]
            said, why = failure(err, self._sign_in)
            if why == "your_key":
                model_holds.noted(
                    self._run.connection,
                    said,
                    cause="chatgpt sign-in",
                    now=self._run.now(),
                    raises=True,
                    kind="subscription_auth",
                )
            logger.warning("Codex's turn failed: %s %s", status, err)
            return [self._failed(said, why, retryable=(why == "model_busy"))]
        if self._run.control.has_corrections and not self._run.control.stop_requested:
            self._redirected = True
            self._ended = True
            return []
        answered = MessageComplete("complete", words, usage=self.total, to_type=to_type)
        return [self._end(answered)]

    def _save(self, message: stored.Message) -> bool:
        return save_assistant_message(self._run, message, self._model, self._record_left)

    def _record_left(self, message_id: int | None = None) -> None:
        taken, self._usage = self._usage, []
        for usage in taken:
            self.total += record_run_usage(self._run, self._model, usage, message_id)

    def _result(self, call: ToolCall) -> str:
        return stored_tool_result(self._run, call, "Not run: the turn ended.")

    def _end(self, ending: MessageComplete) -> MessageComplete:
        self._ended = True
        return ending

    def _failed(self, said: str, why: RunFailure, *, retryable: bool = False) -> MessageComplete:
        task = self._run.tool_context.run_state.task
        if (
            retryable
            and task is not None
            and task.trigger != "chat"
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
