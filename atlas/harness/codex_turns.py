"""A run's turn on the user's own ChatGPT subscription, whatever its kind: a chat, a Wake-up, a
routine's run, the Coordinator, a Subagent
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md): the
user's own Codex, started as `codex app-server` with every tool of its own off
(`codex_program`), is offered Atlas's tools alone, as dynamic tools, and runs the turn while Atlas
decides every call it makes: Codex asks Atlas to run each one (`item/tool/call`) and waits, and the
call goes through the one tool path (`tool_step.run_tool`) as on a key. Each Codex thread is fresh
and is told the chat so far from Atlas's record (`claude_history.first_message`), which stays the
only history: each step is saved as an assistant message with its call before the call runs, then
the call's result, and a call that ends or holds the turn (a question, a card, a park) interrupts
Codex's turn there. Every approval Codex asks for is declined, and a tool of Codex's own starting
anyway ends the turn.

A message the user sends while Codex works is taken in once the step going finishes, and a fresh
thread carries on from it; a Stop ends Codex at once. Once the quantum's steps are spent, Codex's
turn ends and the run makes the loop's closing call (`loop.wrap_up`): a checkpoint, a Check-in, or
a Subagent's report at its limit."""

import json
import logging
import uuid
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, cast

from atlas.config import execution_policy
from atlas.harness import (
    codex_program,
    codex_subscription,
    conversation_notes,
    early_wake,
    plan_limit,
    stopped_calls,
    task_endings,
)
from atlas.harness.after_step import hands_over
from atlas.harness.call_so_far import SoFar, safe_call
from atlas.harness.claude_history import first_message
from atlas.harness.codex_app_server import CodexBroke, Connection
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

_OPENING = "The chat so far, from Atlas's record. Call one tool at a time."
# What Codex reads when it asks for a tool that isn't Atlas's: none is offered, so this is a guard.
NOT_ATLAS = "Only Atlas's tools work here: use the tools you were given."

NOT_SIGNED_IN = (
    "Atlas can't use your ChatGPT subscription: Codex isn't signed in. Run `codex login` once and"
    " sign in with ChatGPT, or choose another in Settings › Model."
)
ON_AN_API_KEY = (
    "Atlas can't use your ChatGPT subscription: Codex here is signed in with an API key. Run"
    " `codex logout`, then `codex login` and sign in with ChatGPT, or choose another in"
    " Settings › Model."
)
AT_ITS_LIMIT = (
    "Your ChatGPT plan has reached its Codex usage limit for now. Send this again once it resets."
)
NOT_FINISHED = "Codex stopped before it finished this turn. Send it again."
OWN_TOOL = (
    "Codex started a tool of its own, which Atlas doesn't allow, so Atlas stopped this turn. Send"
    " it again, or switch back to a key in Settings › Model."
)
# Codex's errors (`codexErrorInfo`), as the user reads them and as the run's failure counts them.
FAILURES: dict[str, tuple[str, RunFailure]] = {
    "unauthorized": (NOT_SIGNED_IN, "your_key"),
    "usageLimitExceeded": (AT_ITS_LIMIT, "model_busy"),
    "rateLimitExceeded": (AT_ITS_LIMIT, "model_busy"),
    "serverOverloaded": (NOT_FINISHED, "model_busy"),
}
# Codex's errors for the user's plan at its usage limit, which the plan's reset ends.
AT_THE_PLANS_LIMIT = frozenset({"usageLimitExceeded", "rateLimitExceeded"})


def refused_words(account: codex_program.Account) -> str | None:
    """What the user reads when Codex isn't signed in with ChatGPT, which nothing runs on: an API
    key would bill an account instead of the plan; None when it is."""
    match account:
        case "chatgpt":
            return None
        case "signed-out":
            return NOT_SIGNED_IN
        case "api-key":
            return ON_AN_API_KEY


async def codex_turns(
    run: "RunContext", offered: frozenset[str], request: Callable[[], ModelRequest], codex: Path
) -> AsyncGenerator[RunEvent]:
    """The run's turn on Codex, the user's own `codex` program, ending with one MessageComplete:
    its answer, a call that ended or held the turn, a Stop, what kept Codex from finishing, or the
    loop's closing call once the quantum's steps are spent. Before each thread the run compresses
    its history when due, takes in the user's messages waiting and writes its Task note, as before
    a model call; `request` is the call the run would make next, whose history Codex is told."""
    early_wake.begin(run.connection, run.tool_context, offered)
    total = Usage()
    while True:
        async for compacted in compress_due(run):
            yield compacted
        run.skill_note = await skill_context_prompt(replace(run.tool_context, offered=offered))
        for taken in await take_corrections(run):
            yield taken
        conversation_notes.write(run, False)
        spent = _steps_left(run) <= 0
        if not spent:
            turn = _Turn(run, offered, total, codex)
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
class _Ended:
    """Codex ended before its turn completed."""


class _Turn:
    """One Codex thread of a run, from its first message to its end."""

    def __init__(
        self, run: "RunContext", offered: frozenset[str], total: Usage, codex: Path
    ) -> None:
        self._run = run
        self._codex = codex
        self._offered = offered
        self.total = total
        # Codex asked for a step past the quantum's last: the run makes its closing call.
        self.spent = False
        self._tools = _function_tools(run.tools)
        self._names = {str(tool["name"]) for tool in self._tools}
        self._connection: Connection | None = None
        self._thread = ""
        self._turn = ""
        self._words = ""
        self._model = codex_program.model()
        # Each model call's usage, until a saved step takes it.
        self._usage: list[Usage] = []
        self._error: str | None = None
        # When the plan's usage limit Codex last said was used up resets (Unix seconds).
        self._resets_at: float | None = None
        self._completed = False
        self._ended = False

    async def events(self, request: ModelRequest) -> AsyncGenerator[RunEvent]:
        """The thread's events, ending with the run's MessageComplete, or with none when the run
        goes on in a fresh thread (the user sent a message while Codex worked)."""
        body = self._run.transport.responses_body(request)
        # Yielded once Codex has ended, so the run never goes on beside it.
        ending: MessageComplete | None = None
        folder = codex_subscription.work_folder()
        try:
            async with codex_program.opened(self._codex, Path(folder.name)) as codex:
                ending = self._refused(codex)
                if ending is None:
                    self._connection = codex.connection
                    await self._start(codex, body)
                    async for event in self._steps():
                        if isinstance(event, MessageComplete):
                            ending = event
                        else:
                            yield event
                    if not self._completed:
                        # The turn ended on Atlas's side: Codex's ends there too.
                        await self._connection.ask(
                            "turn/interrupt", {"threadId": self._thread, "turnId": self._turn}
                        )
        except OSError:
            ending = self._failed(codex_subscription.NOT_INSTALLED, "your_key")
        except CodexBroke as broke:
            logger.warning("the Codex thread failed: %s", broke)
            ending = self._failed(NOT_FINISHED, "other")
        finally:
            folder.cleanup()
        if ending is not None:
            yield ending

    def _refused(self, codex: codex_program.Opened) -> MessageComplete | None:
        """The turn's end before it starts when Codex isn't signed in with ChatGPT."""
        if (words := refused_words(codex.account)) is None:
            return None
        logger.warning("Codex isn't signed in with ChatGPT: %s", codex.account)
        return self._failed(words, "your_key")

    async def _start(self, codex: codex_program.Opened, body: dict[str, object]) -> None:
        connection = codex.connection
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
        text = first_message(cast(list[JsonObject], body["input"]), _OPENING)
        turn = await connection.request(
            "turn/start",
            {
                "threadId": self._thread,
                "input": [{"type": "text", "text": text, "text_elements": []}],
            },
        )
        self._turn = str(cast(JsonObject, turn.get("turn") or {}).get("id") or "")

    async def _steps(self) -> AsyncGenerator[RunEvent]:
        control = self._run.control
        try:
            async with aclosing(control.model_call(self._messages())) as messages:
                async for message in messages:
                    async for event in self._took(message):
                        yield event
                    if self._ended:
                        return
        except CallCancelled:
            self._ended = True
            for event in stopped_calls.stop(self._run, self._so_far(), self.total):
                yield event

    async def _messages(self) -> AsyncGenerator[JsonObject | _Ended]:
        assert self._connection is not None
        while (message := await self._connection.next()) is not None:
            yield message
            if message.get("method") == "turn/completed":
                return
        yield _Ended()

    async def _took(self, message: JsonObject | _Ended) -> AsyncGenerator[RunEvent]:
        match message:
            case {"method": "item/tool/call", "id": asked, "params": {**params}}:
                async for event in self._call(asked, cast(JsonObject, params)):
                    yield event
            case {"method": str() as method, "id": asked}:
                await self._decline(method, asked)
            case {"method": "item/completed", "params": {"item": {"type": "agentMessage", **item}}}:
                self._words += str(item.get("text") or "")
            case {"method": "item/started", "params": {"item": {"type": str() as kind}}} if (
                kind not in codex_program.CODEX_MAY
            ):
                logger.warning("Codex started a tool of its own: %s", kind)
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
                yield self._failed(NOT_FINISHED, "other")
            case _:
                pass

    async def _decline(self, method: str, asked: object) -> None:
        """Decline an approval Codex asks for, in its answer's own words; refuse anything else it
        asks of Atlas (a question of its own, a sign-in refresh)."""
        assert self._connection is not None
        logger.warning("declined Codex's %s", method)
        if (declined := codex_program.DECLINE.get(method)) is not None:
            await self._connection.answer(asked, declined)
        else:
            await self._connection.refuse(asked, codex_program.DECLINED)

    async def _call(self, asked: object, params: JsonObject) -> AsyncGenerator[RunEvent]:
        """Run the call Codex asked for as the loop does, unless it isn't one of Atlas's tools,
        and answer Codex with its result, unless the call ended the turn."""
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
        if not self._ended:
            await self._connection.answer(asked, _answer(self._result(call), success=True))

    async def _step(self, call: ToolCall) -> AsyncGenerator[RunEvent]:
        """Save Codex's step with its call, then run the call as the loop does, unless something
        stopped it first. The turn has ended after it unless the result goes back to Codex."""
        run = self._run
        task = run.tool_context.task
        if _steps_left(run) <= 0:
            self.spent = self._ended = True
            return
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
        for event in self._after(call, done, before):
            yield event

    def _after(self, call: ToolCall, done: ToolComplete | None, before: str) -> list[RunEvent]:
        """What follows a call that ran: the turn's end when the run was stopped, its task stalled
        or the call parked; a fresh thread when the user's message waits; the turn's end when the
        call ended or held it; otherwise nothing, and its result goes back to Codex."""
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
            # Ended here without an ending: the run carries on in a fresh thread that reads the
            # user's message, even after a call that would end the turn, as the loop goes on.
            self._ended = True
            return []
        if done is not None and done.ends_run:
            if done.ok and hands_over(run, call):
                run.control.hand_over()
            ended = MessageComplete(
                "complete", before, usage=self.total, before_steps=bool(before.strip())
            )
            return [self._end(ended)]
        return []

    def _finished(self, turn: JsonObject) -> list[RunEvent]:
        """Codex ended its turn: its last words saved as its answer; a fresh thread instead when
        the user's message waits; what went wrong when Codex's turn failed."""
        words, to_type = self._delivered(self._words)
        self._words = ""
        if words.strip() and not self._save(stored.Message("assistant", words)):
            return [self._end(MessageComplete("interrupted", "", usage=self.total))]
        self._record_left()
        status = turn.get("status")
        if status != "completed":
            failure = turn.get("error")
            kind = error_kind(cast(JsonObject, failure)) if isinstance(failure, dict) else None
            if (kind or self._error) in AT_THE_PLANS_LIMIT and (
                waiting := plan_limit.waits(self._run, self.total, self._resets_at)
            ):
                logger.info("ChatGPT's plan is at its Codex usage limit until %s", self._resets_at)
                return [self._end(waiting)]
            said, why = FAILURES.get(kind or self._error or "", (NOT_FINISHED, "other"))
            logger.warning("Codex's turn failed: %s %s", status, kind or self._error)
            return [self._failed(said, why)]
        if self._run.control.has_corrections and not self._run.control.stop_requested:
            self._ended = True
            return []
        answered = MessageComplete("complete", words, usage=self.total, to_type=to_type)
        return [self._end(answered)]

    def _delivered(self, words: str) -> tuple[str, bool | None]:
        """Codex's last words as the user is shown them, as the loop delivers a reply: a Compose
        press's without its opening line saying what kind of answer it is (whether they are text
        to type), then through the surface's filter."""
        to_type = None
        if self._run.tool_context.run.in_compose:
            kind, words = declared_kind(words)
            to_type = kind if words.strip() else None
        filtered = self._run.answer_filter
        return (filtered(words) if filtered else words), to_type

    def _save(self, message: stored.Message) -> bool:
        """Save Codex's step as the run's reply, with the usage of the calls that wrote it;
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
            self._record_left(message_id)
        if task:
            task_progress.reset_retry(run.connection, task.id)
            tasks.advance_iteration(run.connection, task)
        return True

    def _record_left(self, message_id: int | None = None) -> None:
        """Record the usage of Codex's calls no saved step took yet, for `message_id`. The user's
        own plan pays for it: kept at no cost to Esoteria."""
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
        return "Not run: the turn ended."

    def _end(self, ending: MessageComplete) -> MessageComplete:
        self._ended = True
        return ending

    def _failed(self, said: str, why: RunFailure) -> MessageComplete:
        return self._end(MessageComplete("error", "", said, usage=self.total, reason=why))

    def _so_far(self) -> SoFar:
        return SoFar(self._model, text=self._words)


def _function_tools(tools: object) -> list[JsonObject]:
    return [
        tool
        for tool in cast(list[JsonObject], tools)
        if tool.get("type") == "function" and isinstance(tool.get("name"), str)
    ]


def _dynamic(tool: JsonObject) -> JsonObject:
    """One of Atlas's tools as Codex is offered it: a dynamic tool Codex asks Atlas to run."""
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
