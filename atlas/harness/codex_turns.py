"""A run's turn on the user's own ChatGPT subscription, whatever its kind
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import asyncio
import json
import logging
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
    task_endings,
)
from atlas.harness.after_step import hands_over
from atlas.harness.call_so_far import SoFar, safe_call
from atlas.harness.claude_history import PromptPart, first_message, follow_up
from atlas.harness.codex_app_server import CodexBroke, Connection
from atlas.harness.control import CallCancelled
from atlas.harness.corrections import sync_instruction_revision, take_corrections
from atlas.harness.events import MessageComplete, RunEvent, RunFailure, ToolComplete
from atlas.harness.loop import compress_due, deliver_reply, refresh_turn_skills, wrap_up
from atlas.harness.model_errors import PlanLimitFailover
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool
from atlas.source_evidence import tool_result
from atlas.store import model_holds, model_keys, runs, task_progress, tasks, waits
from atlas.store import sessions as stored
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.db import transaction
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject, ToolCall, active_history, add_message
from atlas.store.usage import Usage, record_usage
from atlas.text_security import redact
from atlas.tools.registry import from_others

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
        spent = _steps_left(run) <= 0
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


def _steps_left(run: "RunContext") -> int:
    task = run.tool_context.run_state.task
    spent = tasks.find(run.connection, task.id) if task else None
    return execution_policy().iterations - (spent.iterations if spent else 0)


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
        sub = model_keys.saved_subagent(run.connection) if run.tool_context.run.subagent else None
        if sub is not None and sub.mode == "subscription" and sub.subscription == "chatgpt":
            self._chosen_model: str | None = sub.model
        else:
            chosen_sub = waterfall_store.subscription_for(run.connection, "chatgpt")
            self._chosen_model = chosen_sub.model if chosen_sub else None
        self._model = codex_program.model(self._chosen_model)
        self._usage: list[Usage] = []
        self._error: str | None = None
        self._sign_in: SignInFolder = "program"
        self._resets_at: float | None = None
        self._completed = False
        self._ended = False
        self._redirected = False

    async def events(self, request: Callable[[], ModelRequest]) -> AsyncGenerator[RunEvent]:
        """The thread's events, ending with the run's MessageComplete, or with none when the run
        goes on in a fresh thread (for example after compaction or an interrupt timeout)."""
        body = self._run.transport.responses_body(request())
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
        folder = codex_subscription.work_folder()
        try:
            async with codex_program.opened(
                self._codex,
                Path(folder.name),
                sign_in,
                chosen_model=self._chosen_model,
                effort=self._run.effort,
            ) as codex:
                ending = self._refused(codex, sign_in)
                if ending is None:
                    self._connection = codex.connection
                    await self._start(codex, body)
                    while True:
                        async for event in self._steps():
                            if isinstance(event, MessageComplete):
                                ending = event
                            else:
                                yield event
                        if not self._redirected or ending is not None:
                            break
                        if not self._completed and not await self._interrupt_and_drain():
                            break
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
                        taken, prompt = await self._next_follow_up(request)
                        for event in taken:
                            yield event
                        if prompt is None:
                            break
                        self._reset_for_follow_up()
                        await self._start_turn(prompt)
                    if not self._completed:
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
            ending = self._failed(NOT_FINISHED, "model_busy", retryable=True)
        finally:
            folder.cleanup()
        if ending is not None:
            yield ending

    async def _next_follow_up(
        self, request: Callable[[], ModelRequest]
    ) -> tuple[Sequence[RunEvent], tuple[PromptPart, ...] | None]:
        before = len(cast(list[JsonObject], self._run.transport.responses_body(request())["input"]))
        taken = await take_corrections(self._run, cut=None)
        if not taken:
            return [], None
        await refresh_turn_skills(self._run, offered=self._offered)
        conversation_notes.write(self._run, grace=False)
        self._run.relevant_skills = ""
        sync_instruction_revision(self._run)
        after = cast(list[JsonObject], self._run.transport.responses_body(request())["input"])
        return taken, follow_up(after[before:])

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
            message = await self._connection.next()
        if message is None:
            yield _Ended()
            return
        yield message

    def _answered(self) -> None:
        """The plan's model answered: held work goes on, as after a call on a key
        (`model_holds.works`)."""
        model_holds.works(self._run.connection, now=self._run.now())
        if not self._cleared_cooldown:
            waterfall_store.clear_cooldown(self._run.connection, "chatgpt")
            self._cleared_cooldown = True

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
        if not self._ended or self._redirected:
            await self._connection.answer(asked, _answer(self._result(call), success=True))

    async def _step(self, call: ToolCall) -> AsyncGenerator[RunEvent]:
        run = self._run
        task = run.tool_context.run_state.task
        if _steps_left(run) <= 0:
            self.spent = self._ended = True
            return
        before, to_type = deliver_reply(run, self._words)
        if not self._save(stored.Message("assistant", before, tool_calls=[call])):
            yield self._end(MessageComplete("interrupted", "", usage=self.total))
            return
        self._words = ""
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
            self._record_left(message_id)
        if task:
            task_progress.reset_retry(run.connection, task.id)
            tasks.advance_iteration(run.connection, task)
        return True

    def _record_left(self, message_id: int | None = None) -> None:
        taken, self._usage = self._usage, []
        for usage in taken:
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
        return "Not run: the turn ended."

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


def _function_tools(tools: object) -> list[JsonObject]:
    return [
        tool
        for tool in cast(list[JsonObject], tools)
        if tool.get("type") == "function" and isinstance(tool.get("name"), str)
    ]


def _dynamic(tool: JsonObject) -> JsonObject:
    parameters = tool.get("parameters")
    schema = cast(JsonObject, parameters) if isinstance(parameters, dict) else {}
    return {
        "type": "function",
        "name": str(tool["name"]),
        "description": str(tool.get("description") or ""),
        "inputSchema": {"type": "object", **schema, "properties": schema.get("properties", {})},
    }


def _answer(text: str, *, success: bool) -> JsonObject:
    return {"contentItems": [{"type": "inputText", "text": text}], "success": success}


def error_kind(error: JsonObject) -> str | None:
    """Codex's name for what went wrong (`unauthorized`, `usageLimitExceeded`), when it gives
    one."""
    info = error.get("codexErrorInfo")
    if isinstance(info, str):
        return info
    if isinstance(info, dict):
        return next(iter(cast(JsonObject, info)), None)
    return None


def resets_at(limits: JsonObject) -> float | None:
    """When the plan's usage limit resets (Unix seconds), from Codex's rate limits
    (`account/rateLimits/updated`): the latest reset of a window used up; None when none is."""
    windows = [each for each in (limits.get("primary"), limits.get("secondary")) if each]
    resets = [
        float(window["resetsAt"])
        for window in cast(list[JsonObject], windows)
        if isinstance(window.get("usedPercent"), int)
        and cast(int, window["usedPercent"]) >= 100
        and isinstance(window.get("resetsAt"), int)
    ]
    return max(resets) if resets else None


def usage_of(reported: JsonObject) -> Usage:
    """One model call's usage as Codex reports it, at no cost: the user's plan pays for it."""

    def tokens(name: str) -> int:
        value = reported.get(name)
        return value if isinstance(value, int) else 0

    return Usage(
        input_tokens=tokens("inputTokens"),
        cached_tokens=tokens("cachedInputTokens"),
        cache_write_tokens=tokens("cacheWriteInputTokens"),
        output_tokens=tokens("outputTokens"),
    )


def turn_inputs(parts: Sequence[PromptPart]) -> list[JsonObject]:
    """Text and picture parts as Codex `turn/start` `input` items."""
    items: list[JsonObject] = [
        {"type": "text", "text": part, "text_elements": []}
        if isinstance(part, str)
        else {"type": "image", "url": f"data:{part.media_type};base64,{part.data}"}
        for part in parts
    ]
    return items or [{"type": "text", "text": "", "text_elements": []}]
