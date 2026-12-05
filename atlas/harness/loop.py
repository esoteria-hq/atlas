"""One run's turns: call the model, run the tools it calls, and repeat until it answers or is
stopped; a history grown too large is compressed before the call that would carry it, and the
rep's corrections are taken in as they come."""

import logging
import sqlite3
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from atlas import config
from atlas.config import Effort, ReasoningSummary, execution_policy
from atlas.harness import (
    after_step,
    card_answer,
    claude_subscription,
    closing_words,
    codex_subscription,
    conversation_notes,
    early_wake,
    frozen_prompt,
    guide_reminders,
    plan_limit,
    silence_reminders,
    stopped_calls,
    subscription_choice,
    task_endings,
    undelivered_reply,
)
from atlas.harness.browser_round import REPLAN, changes_page
from atlas.harness.budget import SUBAGENT_LIMIT_NOTE, Budget, Closing
from atlas.harness.call_so_far import SoFar
from atlas.harness.checkpoint_call import closing_kind
from atlas.harness.checkpoint_call import stream as checkpoint_stream
from atlas.harness.compose_instructions import declared_kind
from atlas.harness.compression import CompressionPlan, Compressor
from atlas.harness.control import (
    CallCancelled,
    RunControl,
)
from atlas.harness.corrections import take_corrections
from atlas.harness.events import (
    Compacted,
    Compacting,
    CorrectionTaken,
    MessageComplete,
    MessageDelta,
    MessageRetract,
    RunEvent,
    Thinking,
    ToolComplete,
)
from atlas.harness.loop_guards import LoopGuard
from atlas.harness.loop_history import model_history
from atlas.harness.model_errors import UsedUpUntil
from atlas.harness.openai_transport import (
    ContextOverflow,
    InputTooLarge,
    ModelError,
    ModelNotSetUp,
    ModelReply,
    ModelRequest,
    OpenAITransport,
    OutputLimitReached,
    ReasoningThought,
    StreamPart,
    TextDelta,
)
from atlas.harness.request_size import input_tokens
from atlas.harness.speaking import spoken
from atlas.harness.tool_batches import batches, together
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool
from atlas.pictures import Picture
from atlas.store import (
    checkpoints,
    model_holds,
    task_progress,
    task_suspension,
    tasks,
    waits,
)
from atlas.store.db import transaction
from atlas.store.model_keys import SubscriptionName
from atlas.store.sessions import JsonObject, active_history, add_message
from atlas.store.usage import Usage, record_usage
from atlas.tools.registry import (
    SEND_TO_USER,
    ToolContext,
    ToolOutcome,
    capability_names,
    concrete_call,
    skill_context_prompt,
)

logger = logging.getLogger(__name__)

# The longest answer a run may write, before the transport's reasoning headroom: room for a
# full account brief or a long table. Output is billed as produced, so the cap costs nothing.
RUN_ANSWER_TOKENS = 16_000

# What a Rerun answers a tool call with, by its tool's name and arguments, in place of running it.
type ToolAnswers = Callable[[str, str], ToolOutcome]


@dataclass
class RunContext:
    """What one run's turns share: the session and the database it is stored in, the model they
    call and what every call sends besides the history (compression swaps the instructions), the
    tools' context, and the control through which the rep stops the run or corrects it."""

    connection: sqlite3.Connection
    transport: OpenAITransport
    session_id: str
    instructions: str
    tools: Sequence[JsonObject]
    effort: Effort
    clock: Callable[[], datetime]
    # The rep's timezone, which dates each correction's sent copy; None while unknown.
    zone: ZoneInfo | None
    tool_context: ToolContext
    control: RunControl
    compressor: Compressor
    # Pictures sent with a stored message on this run's calls, by the message's id; never stored.
    pictures: Mapping[int, Sequence[Picture]] = field(default_factory=dict[int, Sequence[Picture]])

    # A surface may validate generated text before it is stored or delivered.
    answer_filter: Callable[[str], str] | None = None
    # A Rerun's: each tool call is answered by this (its tool's name and arguments), never run.
    tool_answers: ToolAnswers | None = None
    skill_note: str = ""
    recorded_tool_outputs: dict[str, str] = field(default_factory=dict[str, str])
    reasoning_summary: ReasoningSummary = "none"

    checkpoint_revision: str | None = None
    # The next call's note carries TODO_REMINDER (Hermes's stop gate).
    reminding: bool = False
    # The next call asks, without tools, for the answer a card ended the run before.
    answering: bool = False
    # The last call's reply reached its output limit: the next carries OUTPUT_LIMIT_NOTE.
    output_limited: bool = False
    # A run told to delegate: its rounds of tool calls of its own, whether it started a Subagent,
    # and the note its newest tool result gets (`delegating_prompt.DELEGATE_NOW`, `HANDED_OFF`).
    own_rounds: int = 0
    handed_off: bool = False
    delegate_note: str = ""
    # The silence reminder its newest tool result gets (`silence_reminders`).
    reminder: str = ""
    # The guide reminders its newest tool result gets (`guide_reminders`).
    guide_reminders: list[str] = field(default_factory=list[str])
    # The undelivered-reply reminder the next call's note carries (`undelivered_reply`).
    owes_send: str = ""
    # Hermes's loop guardrails for the run's Task, and the run's web searches.
    guard: LoopGuard = field(init=False)
    # What the quantum's closing (grace) call is: a private checkpoint, a Check-in, a limit.
    closing: Closing = "checkpoint"
    # Characters of tool results sent for the latest model response's calls, within TURN_CHARS.
    turn_chars: int = 0
    # The Task note was written into the conversation since the run started or last took in the
    # user's words, and the requests it has carried this run.
    noted: bool = False
    asked: set[str] = field(default_factory=set[str])
    # The message the run's newest Task note follows.
    note_on: int | None = None
    # The run talks to the user only through SendToUser, so what it writes is stored private
    # (`speaking`); the message its latest model call was stored as.
    speaks: bool = False
    last_reply_id: int | None = None
    # The session's newest message when the run began: what a run a helper's report woke wrote
    # comes after it (`undelivered_reply.due`).
    began_after: int | None = None
    # What a Compose press's latest answer with words said it is (`declared_kind`): text to type,
    # words to read, or None when it said neither.
    to_type: bool | None = None

    def __post_init__(self) -> None:
        self.guard = LoopGuard(self.connection, self.tool_context.task, execution_policy())

    def now(self) -> float:
        return self.clock().timestamp()


async def run_turns(run: RunContext) -> AsyncGenerator[RunEvent]:
    """Run one quantum, ending with an answer, blocker, Stop or private checkpoint yield. A run
    offered SendToUser talks only through it (`speaking.spoken`). On the user's Claude
    or ChatGPT subscription the run's turn runs on Claude or Codex (`claude_subscription.turns`,
    `codex_subscription.turns`, `on_subscription`)."""
    offered = capability_names(run.tools, run.tool_context.tool_catalog)
    run.speaks = SEND_TO_USER in offered
    if run.speaks and (stored := active_history(run.connection, run.session_id)):
        run.began_after = stored[-1].id
    match on_subscription(run):
        case "claude":
            turns = claude_subscription.turns(run, offered, lambda: _request(run, False))
        case "chatgpt":
            turns = codex_subscription.turns(run, offered, lambda: _request(run, False))
        case None:
            turns = _turns(run, offered)
    if run.speaks:
        turns = spoken(
            turns,
            run.connection,
            lambda: run.last_reply_id,
            lambda sent: closing_words.keep(run, sent),
            run.now,
            run.tool_context.session_id,
            run.tool_context.task,
        )
    try:
        async with aclosing(turns) as events:
            async for event in events:
                yield event
    finally:
        # A word handed to the run after its last look is refused, never left waiting on a run
        # that is over: a parent's MessageSubagent waits for it to be read.
        run.control.end()


def on_subscription(run: RunContext) -> SubscriptionName | None:
    """The subscription of the user's the run's turn runs on: every kind's does there, but a
    Rerun's, which replays the record, and a Subagent type's on a model of its own (the video
    types' on Gemini), which only that model can do; None on a key."""
    if run.tool_answers is not None or run.transport.model != config.language_model().model:
        return None
    return subscription_choice.chosen(run.connection)


async def wrap_up(run: RunContext, total: Usage) -> AsyncGenerator[RunEvent]:
    """The quantum's closing call once its steps are spent, as the loop makes it: a private
    checkpoint the task carries on from, a Check-in with the user, or a Subagent's report at its
    limit (`closing_kind`). A run's turn on Claude ends here at its step cap."""
    run.closing = closing_kind(run.connection, run.tool_context.task)
    reply = None
    async for event in _reply_events(run, True, total):
        if isinstance(event, ModelReply):
            reply = event
        else:
            yield event
            if isinstance(event, MessageComplete):
                return
    if reply is not None:
        for event in _checkpoint_events(run, reply, total + reply.usage):
            yield event


async def compress_due(
    run: RunContext, *, grace: bool = False
) -> AsyncIterator[Compacting | Compacted]:
    """Compress the history first when the run's next call would reach the threshold; a failed
    compression is logged and the call goes as it is. A run's turn on Claude does it before each
    Claude session."""
    plan = run.compressor.plan(run.session_id, request=_request(run, grace))
    if plan is None:
        return
    try:
        async for event in _compress(run, plan):
            yield event
    except ModelError as error:
        logger.warning("compression failed session=%s status=%s", run.session_id, error.status)


async def _turns(run: RunContext, offered: frozenset[str]) -> AsyncGenerator[RunEvent]:
    task = run.tool_context.task
    budget = Budget(
        max_iterations=execution_policy().iterations, spent=task.iterations if task else 0
    )
    if run.tool_answers is None:  # a Rerun's tools answer from the record and wake nothing
        early_wake.begin(run.connection, run.tool_context, offered)
    total = Usage()
    reminded = False
    # The answer a to-do reminder followed: its files are published too, and it stands when the
    # last call wrote nothing (Hermes keeps it as the fallback).
    held = ""
    # The words a run ended on before the undelivered-reply reminder, which goes once, and
    # the reminder.
    owed: tuple[str, undelivered_reply.Due] | None = None
    while True:
        lost = task is not None and task_endings.lost(
            run.connection, task, run.control, now=run.now()
        )
        if task and not lost and task_suspension.stops_at_its_turn(run.connection, task):
            yield MessageComplete("interrupted", "", usage=total)
            return
        if run.control.restart_requested and not run.control.stop_requested:
            yield MessageComplete("yielded", "", usage=total, restarting=True)
            return
        grace = budget.grace or run.guard.searched_out
        if grace:
            run.closing = closing_kind(run.connection, task) if budget.grace else "searched"
        reply = None
        async for event in _reply_events(run, grace, total):
            if isinstance(event, ModelReply):
                reply = event
            else:
                yield event
                if isinstance(event, MessageComplete):
                    return
        if reply is None:
            continue
        total += reply.usage
        model_holds.works(run.connection, now=run.now())
        if grace:
            events = _checkpoint_events(run, reply, total)
            for event in events:
                yield event
            if events:
                return
            continue
        budget.spend()
        if task:
            task_progress.reset_retry(run.connection, task.id)
            tasks.advance_iteration(run.connection, task)
        _save_reply(run, reply)
        run.reminding = run.output_limited = False
        run.delegate_note = run.reminder = run.owes_send = ""
        # The answer a card was owed ends the run as the card did, with no to-do reminder after it.
        ends_run, run.answering = run.answering, False
        ended_by: set[str] = set()
        started = False
        async for event in _tool_round(run, reply, offered, total):
            yield event
            if isinstance(event, MessageComplete):
                return
            if isinstance(event, ToolComplete) and event.ends_run:
                ends_run = True
                ended_by.add(event.name)
                if event.ok and after_step.hands_over_after(run, reply, event.call_id):
                    run.control.hand_over()
            if isinstance(event, ToolComplete) and event.name == "Task" and event.ok:
                started = True
        after_step.nudge(run, [call.name for call in reply.tool_calls], started=started)
        run.guide_reminders = guide_reminders.after_step(run.connection, run.tool_context, offered)
        if run.speaks:
            run.reminder = silence_reminders.after_step(
                run.connection, run.session_id, delegates="Task" in offered
            )
        # A restart yield ends the run where it is, too: the Connect card waits on the user.
        interrupted = (
            run.control.stop_requested
            or run.control.has_corrections
            or run.control.restart_requested
        )
        if card_answer.owed(ended_by, reply.text, last_call=budget.grace, interrupted=interrupted):
            run.answering = True
            continue
        if (not reply.tool_calls or ends_run) and not run.control.has_corrections:
            if after_step.needs_reminder(run, ends_run, reminded, budget.grace):
                # Hermes's stop gate: the answer stays as written; one more call settles the list.
                # Never when the quantum's next call is its checkpoint, which would yield it.
                reminded = run.reminding = True
                held = reply.text
                continue
            if owed is None and (due := after_step.owes_send(run, reply, budget.grace)):
                owed, run.owes_send = (reply.text, due), due.text
                continue
            yield _answered(reply, total, held, owed, to_type=run.to_type)
            return


def _answered(
    reply: ModelReply,
    total: Usage,
    held: str,
    owed: tuple[str, undelivered_reply.Due] | None,
    *,
    to_type: bool | None,
) -> MessageComplete:
    """The run's ending on `reply` (which ended the run when it made calls): its words, else the
    to-do reminder's `held` answer, else the words `owed` before the undelivered-reply reminder.
    Words after that reminder are sent for it, unless the reminder keeps them private
    (`undelivered_reply.Due`, `speaking`)."""
    text = reply.text if reply.text.strip() or not held else held
    told: Literal["sent", "private"] | None = None
    if owed is not None and owed[1].private:
        told = "private"
    elif owed is not None and not reply.tool_calls and text.strip():
        told = "sent"
    return MessageComplete(
        "complete",
        text or ("" if reply.tool_calls or owed is None else owed[0]),
        usage=total,
        held=held,
        before_steps=bool(reply.tool_calls) and bool(reply.text.strip()),
        told=told,
        to_type=to_type,
    )


def _model_off(run: RunContext, task: tasks.Task, error: ModelNotSetUp, *, pressed: bool) -> bool:
    """The run met a model nobody can call: the problem is kept, and its task waits for the model
    unless a Compose press ran it. The user's own run raises it for their line at once; work
    nobody asked for waits a minute, as one failed background call is no outage (`model_holds`).
    Whether the task now waits."""
    raises = run.tool_context.run.users_words
    if pressed:
        model_holds.noted(
            run.connection, str(error), cause=error.cause, now=run.now(), raises=raises
        )
        return False
    model_holds.hold(
        run.connection, task, str(error), cause=error.cause, now=run.now(), raises=raises
    )
    return True


def _tried_later(run: RunContext, task: tasks.Task, error: ModelError) -> bool:
    """Whether the run's failed call is set to be tried later (`task_progress.defer`), as often
    as its route allows a model too busy (`ModelError.most_tries`)."""
    most = error.most_tries(execution_policy().model_api_attempts, side=False)
    return task_progress.defer(
        run.connection, task, now=run.now(), asked=error.retry_after, most=most
    )


async def _reply_events(
    run: RunContext, grace: bool, total: Usage
) -> AsyncIterator[RunEvent | ModelReply]:
    task = run.tool_context.task
    call = SoFar(run.transport.model)
    deltas: list[str] = []
    # The words this call streamed to the user, taken back when the call is given up.
    said = ""
    # A Check-in, or the answer once searching is over, is said to the user as it comes; a
    # checkpoint or a Subagent's report never is.
    shown = not grace or run.closing in {"check-in", "searched"}
    # Words that wait for the whole call, to be checked or have a press's opening line taken off.
    held_back = run.answer_filter is not None or run.tool_context.run.in_compose
    try:
        async for part in _model_call(run, grace=grace):
            call.add(part)
            match part:
                case TextDelta(text=text) if shown:
                    if not held_back:
                        said += text
                        yield MessageDelta(text)
                    else:
                        deltas.append(text)
                case Compacting() | Compacted() | CorrectionTaken():
                    yield part
                case ReasoningThought(text=text) if shown:
                    yield Thinking(text, at=run.now())
                case _:
                    pass
    except ModelError as error:
        if isinstance(error, OutputLimitReached) and not grace and not run.output_limited:
            # Asked again at once, never later: the same request would stop at the same place.
            run.output_limited = True
            if said:
                yield MessageRetract(said)
            return
        # A Compose press never waits: its pill shows no answer that comes later, so it says why
        # at once (docs/adr/2026-10-25-a-model-nobody-can-call-holds-the-work.md).
        pressed = run.tool_context.run.in_compose
        if isinstance(error, UsedUpUntil):
            if not grace and (waiting := plan_limit.waits(run, total, error.resets_at)):
                if said:
                    yield MessageRetract(said)
                yield waiting
                return
        elif (
            task
            and not grace
            and not pressed
            and error.retryable
            and _tried_later(run, task, error)
        ):
            if said:
                yield MessageRetract(said)
            yield MessageComplete("yielded", "", usage=total, retry_after=run.now())
            return
        model_held = False
        if task and isinstance(error, ModelNotSetUp):
            model_held = _model_off(run, task, error, pressed=pressed)
        elif task and (grace or isinstance(error, InputTooLarge | ContextOverflow)):
            tasks.pause(run.connection, task, "checkpoint" if grace else "context")
        text = _delivered(run, call.text)
        yield MessageComplete(
            "error",
            "" if grace else text,
            str(error),
            usage=total,
            reason=error.failure,
            model_held=model_held,
        )
        return
    except CallCancelled:
        if not shown:
            call.text = ""
        else:
            call.text = _delivered(run, call.text)
        if call.reply is None and run.control.stop_requested:
            for event in stopped_calls.stop(run, call, total):
                yield event
            return
        if call.reply is None:
            for event in [
                *(stopped_calls.cut_short(run, call) if shown else []),
                *await take_corrections(run),
            ]:
                yield event
            return
    reply = call.reply
    assert reply is not None, "the transport ends every stream with its reply"
    if run.tool_context.run.in_compose:
        to_type, words = declared_kind(reply.text)
        if words.strip():
            run.to_type = to_type
    if held_back and shown:
        delivered = _delivered(run, reply.text)
        for text in deltas if delivered == reply.text else [delivered]:
            if text:
                yield MessageDelta(text)
        reply = replace(reply, text=delivered)
    yield reply


def _delivered(run: RunContext, text: str) -> str:
    """A call's words as the user is shown them and the session keeps them: a Compose press's
    without the opening line saying what kind of answer it is, then through the surface's
    filter."""
    if run.tool_context.run.in_compose:
        text = declared_kind(text)[1]
    return run.answer_filter(text) if run.answer_filter else text


def _checkpoint_events(run: RunContext, reply: ModelReply, total: Usage) -> list[RunEvent]:
    """End the quantum with its closing call's reply: a private checkpoint the task yields with,
    or the answer of a Check-in or a Subagent's limit, saved and shown as the run's own."""
    valid = checkpoints.fits(reply.text) and not reply.tool_calls
    answers = run.closing != "checkpoint"
    if not answers or not valid or run.control.stop_requested or run.control.has_corrections:
        _record_closing(run, reply)
    if run.control.stop_requested:
        return stopped_calls.stop(run, SoFar(run.transport.model), total)
    if run.control.has_corrections:
        return []
    if not valid or (answers and not _closing_answer(run, reply)):
        if run.tool_context.task:
            tasks.pause(run.connection, run.tool_context.task, "checkpoint")
        return [
            MessageComplete("error", "", "Atlas could not save a valid checkpoint.", usage=total)
        ]
    if run.closing == "limit":
        note = SUBAGENT_LIMIT_NOTE.format(calls=execution_policy().subagent_calls)
        return [MessageComplete("complete", f"{note}\n\n{reply.text}", usage=total)]
    if run.closing == "check-in":
        return [MessageComplete("complete", reply.text, usage=total, checked_in=True)]
    if run.closing == "searched":
        return [MessageComplete("complete", reply.text, usage=total)]
    return [
        MessageComplete(
            "yielded", reply.text, usage=total, instruction_revision=run.checkpoint_revision
        )
    ]


def _record_closing(run: RunContext, reply: ModelReply) -> None:
    record_usage(
        run.connection,
        run.session_id,
        task="task_checkpoint",
        model=reply.model,
        usage=reply.usage,
        now=run.now(),
    )


def _closing_answer(run: RunContext, reply: ModelReply) -> bool:
    """Save a Check-in's or a Subagent's closing reply as the run's answer; a Check-in is also
    saved as the task's checkpoint, and the task then waits on the rep. False saves nothing."""
    task = run.tool_context.task
    with transaction(run.connection):
        if run.closing == "check-in" and not (
            task
            and checkpoints.check_in(
                run.connection, task, reply.text, run.checkpoint_revision, now=run.now()
            )
        ):
            _record_closing(run, reply)
            return False
        _save_reply(run, reply)
    return True


async def _tool_round(
    run: RunContext, reply: ModelReply, offered: frozenset[str], total: Usage
) -> AsyncIterator[RunEvent]:
    task = run.tool_context.task
    browser_changed, index = False, 0
    for batch in batches(reply.tool_calls):
        rest, index = reply.tool_calls[index:], index + len(batch)
        if task:
            task_endings.lost(run.connection, task, run.control, now=run.now())
        if run.control.stop_requested:
            skipped = (
                stopped_calls.SKIPPED
                if len(rest) < len(reply.tool_calls)
                else stopped_calls.CANCELLED
            )
            for event in stopped_calls.not_run(run, rest, skipped):
                yield event
            for event in stopped_calls.stop(run, SoFar(run.transport.model), total):
                yield event
            return
        if run.control.restart_requested:
            for event in stopped_calls.not_run(
                run, rest, stopped_calls.RESTARTED, summary=stopped_calls.NOT_RUN_RESTARTED
            ):
                yield event
            yield MessageComplete("yielded", "", usage=total, restarting=True)
            return
        current = tasks.find(run.connection, task.id) if task else None
        if current and current.wait_reason in waits.STOPS_A_RUNS_CALLS:
            for event in stopped_calls.not_run(
                run, rest, "Paused to reconcile an unknown outcome."
            ):
                yield event
            break
        if len(batch) > 1:
            # Reads of the web only (`tool_batches.TOGETHER`): they run at the same time.
            for call in batch:
                yield tool_start(call, at=run.now())
            async for event in together([run_tool(run, call, offered) for call in batch]):
                yield event
            continue
        [tool_call] = batch
        name, arguments = concrete_call(tool_call.name, tool_call.arguments)
        browser_input = changes_page(name, arguments)
        if browser_changed and browser_input:
            for event in stopped_calls.not_run(
                run, [tool_call], REPLAN, summary="Browser input needs replanning."
            ):
                yield event
            continue
        yield tool_start(tool_call, at=run.now())
        parked = False
        async for event in run_tool(run, tool_call, offered):
            yield event
            parked = parked or (isinstance(event, ToolComplete) and event.parks)
        if parked:
            for event in stopped_calls.not_run(
                run,
                reply.tool_calls[index:],
                stopped_calls.PARKED,
                summary=stopped_calls.NOT_RUN_PARKED,
            ):
                yield event
            yield MessageComplete("yielded", "", usage=total, parked=True)
            return
        browser_changed = browser_changed or browser_input
    current = tasks.find(run.connection, task.id) if task else None
    if current and current.wait_reason == "stalled":
        yield MessageComplete("complete", current.result, usage=total, stalled=True)


async def _model_call(
    run: RunContext, *, grace: bool
) -> AsyncIterator[StreamPart | Compacting | Compacted | CorrectionTaken]:
    """One model call on the active history, as `control.model_call` streams it.

    The history is compressed first when the request would reach the threshold; a request
    OpenAI refuses as too large is compressed and sent once more. A compression that fails
    before the call is logged and the call goes as it is; after a refusal it ends the run. The
    summary call is never cut short (Hermes keeps compression atomic): a stop meanwhile is seen
    as the model call starts, and a correction waits for it. Raises ModelError and CallCancelled.
    """
    async for event in compress_due(run, grace=grace):
        yield event
    try:
        async for part in _call(run, grace=grace):
            yield part
        return
    except (ContextOverflow, InputTooLarge):
        plan = run.compressor.plan(run.session_id, overflowed=True, request=_request(run, grace))
        if plan is None:
            raise
    try:
        async for event in _compress(run, plan):
            yield event
    except ModelError as error:
        raise ContextOverflow(
            "Compression failed after provider overflow; original history retained."
        ) from error
    async for part in _call(run, grace=grace):
        yield part


async def _compress(
    run: RunContext, plan: CompressionPlan
) -> AsyncIterator[Compacting | Compacted]:
    yield Compacting()
    compaction = await run.compressor.compress(run.session_id, plan)
    if compaction is not None:
        run.instructions = compaction.instructions
        conversation_notes.after_summary(run)
        yield Compacted(compaction.compacted_through)


async def _call(run: RunContext, *, grace: bool) -> AsyncIterator[StreamPart | CorrectionTaken]:
    """Take in the corrections waiting, then stream the model call that reads them. The slim
    prompt lists no skills, so a session built with it isn't sent the list as changed: about
    20,000 tokens."""
    run.skill_note = (
        ""
        if frozen_prompt.frozen_size(run.connection, run.session_id) == "slim"
        else await skill_context_prompt(
            replace(
                run.tool_context,
                offered=capability_names(run.tools, run.tool_context.tool_catalog),
            )
        )
    )
    for taken in await take_corrections(run):
        yield taken
    conversation_notes.write(run, grace)
    if grace and run.tool_context.task:
        run.checkpoint_revision = checkpoints.revision(run.connection, run.tool_context.task)
    run.tool_context = replace(
        run.tool_context,
        instruction_revision=checkpoints.revision(run.connection, run.tool_context.task)
        if run.tool_context.task
        else None,
    )
    request = _request(run, grace)
    run.turn_chars = 0
    stream = (
        checkpoint_stream(run, request)
        if grace
        else run.control.model_call(
            run.transport.stream(request, heard=run.control.heard),
            cut_when_stuck=run.transport.reports_events,
        )
    )
    # Closed however this ends, so the call's stream is never left for the garbage collector.
    async with aclosing(stream) as parts:
        async for part in parts:
            yield part


def _request(run: RunContext, grace: bool) -> ModelRequest:
    """The next call: the frozen system prompt and the active history, well formed, with what
    was written into the conversation; each call is the one before plus what happened since
    (docs/adr/2026-10-22-the-conversation-is-written-once.md). On the grace call the wrap-up
    request, with tools it may not call; a private checkpoint's goes after the history."""

    return ModelRequest(
        run.instructions,
        model_history(run),
        run.effort,
        RUN_ANSWER_TOKENS,
        run.tools,
        cache_scope=run.session_id,
        calls_allowed=not grace and not run.answering,
        recorded_tool_outputs=run.recorded_tool_outputs,
        reasoning_summary=run.reasoning_summary,
        note=conversation_notes.private_request(run, grace),
    )


def _save_reply(run: RunContext, reply: ModelReply) -> None:
    """Save a finished reply with its usage, which names the message it was stored as."""
    now = run.now()
    with transaction(run.connection):
        if run.tool_context.task and not tasks.same_execution(
            run.connection, run.tool_context.task
        ):
            return
        estimate = input_tokens(_request(run, False))
        message_id = add_message(
            run.connection,
            run.session_id,
            stopped_calls.kept(run, reply.message()),
            now=now,
            task_id=run.tool_context.task.id if run.tool_context.task else None,
        )
        run.last_reply_id = message_id
        run.connection.execute(
            "INSERT INTO model_request_estimates VALUES (?,?,?)",
            (message_id, reply.model, estimate),
        )
        record_usage(
            run.connection,
            run.session_id,
            task="run",
            model=reply.model,
            usage=reply.usage,
            now=now,
            message_id=message_id,
        )
