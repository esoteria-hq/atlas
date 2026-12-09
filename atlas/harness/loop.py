"""One run's turns: call the model, run the tools it calls, and repeat until it answers or is
stopped; a history grown too large is compressed before the call that would carry it, and the
user's corrections are taken in as they come."""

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
    MessageSentDelta,
    MessageSentRetract,
    RunEvent,
    Thinking,
    ToolComplete,
)
from atlas.harness.loop_guards import LoopGuard
from atlas.harness.loop_history import model_history
from atlas.harness.model_errors import AllowanceUsedUp, UsedUpUntil, YourKeyNeeded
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
    ToolCallArgsDelta,
    ToolCallStart,
)
from atlas.harness.request_size import input_tokens
from atlas.harness.send_stream import SendStreamParser
from atlas.harness.speaking import spoken
from atlas.harness.tool_batches import batches, together
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool
from atlas.pictures import Picture
from atlas.store import (
    checkpoints,
    model_holds,
    model_keys,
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
    RETRIEVED_PER_TURN,
    SEND_TO_USER,
    ToolContext,
    ToolOutcome,
    capability_names,
    concrete_call,
    relevant_skills_note,
    skill_context_prompt,
)

logger = logging.getLogger(__name__)

# Output is billed as produced, so the cap costs nothing.
RUN_ANSWER_TOKENS = 16_000

type ToolAnswers = Callable[[str, str], ToolOutcome]


@dataclass
class RunContext:
    """What one run's turns share: the session and the database it is stored in, the model they
    call and what every call sends besides the history (compression swaps the instructions), the
    tools' context, and the control through which the user stops the run or corrects it."""

    connection: sqlite3.Connection
    transport: OpenAITransport
    session_id: str
    instructions: str
    tools: Sequence[JsonObject]
    effort: Effort
    clock: Callable[[], datetime]
    zone: ZoneInfo | None
    tool_context: ToolContext
    control: RunControl
    compressor: Compressor
    pictures: Mapping[int, Sequence[Picture]] = field(default_factory=dict[int, Sequence[Picture]])

    answer_filter: Callable[[str], str] | None = None
    tool_answers: ToolAnswers | None = None
    skill_note: str = ""
    relevant_skills: str = ""
    recorded_tool_outputs: dict[str, str] = field(default_factory=dict[str, str])
    reasoning_summary: ReasoningSummary = "none"

    checkpoint_revision: str | None = None
    reminding: bool = False
    answering: bool = False
    output_limited: bool = False
    own_rounds: int = 0
    handed_off: bool = False
    delegate_note: str = ""
    reminder: str = ""
    guide_reminders: list[str] = field(default_factory=list[str])
    owes_send: str = ""
    guard: LoopGuard = field(init=False)
    closing: Closing = "checkpoint"
    turn_chars: int = 0
    noted: bool = False
    asked: set[str] = field(default_factory=set[str])
    note_on: int | None = None
    speaks: bool = False
    last_reply_id: int | None = None
    began_after: int | None = None
    to_type: bool | None = None

    def __post_init__(self) -> None:
        self.guard = LoopGuard(self.connection, self.tool_context.task, execution_policy())

    def now(self) -> float:
        return self.clock().timestamp()


async def run_turns(run: RunContext) -> AsyncGenerator[RunEvent]:
    """Run one quantum, ending with an answer, blocker, Stop or private checkpoint yield."""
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
        run.control.end()


def on_subscription(run: RunContext) -> SubscriptionName | None:
    """The subscription of the user's the run's turn runs on: every kind's does there, but a
    Rerun's, which replays the record, a background run routed to a dedicated background model,
    and a Subagent type's on a model of its own (the video types' on Gemini), which only that
    model can do; None on a key."""
    if (
        run.tool_answers is not None
        or run.transport.model != config.language_model().model
        or run.transport.uses_background_model()
    ):
        return None
    return subscription_choice.chosen(run.connection)


async def wrap_up(run: RunContext, total: Usage) -> AsyncGenerator[RunEvent]:
    """The quantum's closing call once its steps are spent, as the loop makes it: a private
    checkpoint the task carries on from, a Check-in with the user, or a Subagent's report at its
    limit (`closing_kind`)."""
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
    compression is logged and the call goes as it is."""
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
    if run.tool_answers is None:
        early_wake.begin(run.connection, run.tool_context, offered)
    total = Usage()
    reminded = False
    held = ""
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
    raises = run.tool_context.run.users_words
    kind: model_holds.ModelProblemKind = (
        "allowance_used"
        if isinstance(error, AllowanceUsedUp)
        else ("no_model" if model_keys.saved(run.connection) is None else "key_refused")
        if isinstance(error, YourKeyNeeded)
        else "model_error"
    )
    if pressed:
        model_holds.noted(
            run.connection, str(error), cause=error.cause, now=run.now(), raises=raises, kind=kind
        )
        return False
    model_holds.hold(
        run.connection, task, str(error), cause=error.cause, now=run.now(), raises=raises, kind=kind
    )
    return True


def _plan_limit_hit(
    run: RunContext, error: UsedUpUntil, total: Usage, *, grace: bool
) -> MessageComplete | None:
    model_holds.noted(
        run.connection,
        str(error),
        cause="provider usage limit",
        now=run.now(),
        raises=True,
        kind="plan_limit",
        resets_at=error.resets_at,
    )
    return None if grace else plan_limit.waits(run, total, error.resets_at)


def _tried_later(run: RunContext, task: tasks.Task, error: ModelError) -> bool:
    most = error.most_tries(execution_policy().model_api_attempts, side=False)
    return task_progress.defer(
        run.connection, task, now=run.now(), asked=error.retry_after, most=most
    )


def _retract_send_streams(send_streams: dict[str, SendStreamParser]) -> list[RunEvent]:
    return [
        MessageSentRetract(call_id) for call_id, parser in send_streams.items() if parser.emitted
    ]


def _send_stream_events(
    send_streams: dict[str, SendStreamParser], call_id: str, delta: str
) -> list[RunEvent]:
    update = send_streams[call_id].feed(delta)
    events: list[RunEvent] = []
    if update.delta:
        events.append(MessageSentDelta(call_id, update.delta))
    if update.retract:
        events.append(MessageSentRetract(call_id))
    return events


def _reply_error_events(
    run: RunContext,
    error: ModelError,
    grace: bool,
    total: Usage,
    call: SoFar,
    said: str,
) -> list[RunEvent]:
    task = run.tool_context.task
    if isinstance(error, OutputLimitReached) and not grace and not run.output_limited:
        run.output_limited = True
        return [MessageRetract(said)] if said else []
    # A Compose press never waits
    # (docs/adr/2026-10-25-a-model-nobody-can-call-holds-the-work.md).
    pressed = run.tool_context.run.in_compose
    if isinstance(error, UsedUpUntil):
        if waiting := _plan_limit_hit(run, error, total, grace=grace):
            return [*([] if not said else [MessageRetract(said)]), waiting]
    elif task and not grace and not pressed and error.retryable and _tried_later(run, task, error):
        return [
            *([] if not said else [MessageRetract(said)]),
            MessageComplete("yielded", "", usage=total, retry_after=run.now()),
        ]
    model_held = False
    if task and isinstance(error, ModelNotSetUp):
        model_held = _model_off(run, task, error, pressed=pressed)
    elif task and (grace or isinstance(error, InputTooLarge | ContextOverflow)):
        tasks.pause(run.connection, task, "checkpoint" if grace else "context")
    text = _delivered(run, call.text)
    return [
        MessageComplete(
            "error",
            "" if grace else text,
            str(error),
            usage=total,
            reason=error.failure,
            model_held=model_held,
        )
    ]


async def _reply_events(
    run: RunContext, grace: bool, total: Usage
) -> AsyncIterator[RunEvent | ModelReply]:
    call = SoFar(run.transport.model)
    deltas: list[str] = []
    said = ""
    send_streams: dict[str, SendStreamParser] = {}
    shown = not grace or run.closing in {"check-in", "searched"}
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
                case ToolCallStart(call_id=call_id, name=name) if (
                    run.speaks and shown and not held_back and name == SEND_TO_USER
                ):
                    send_streams[call_id] = SendStreamParser()
                case ToolCallArgsDelta(call_id=call_id, delta=delta) if call_id in send_streams:
                    for event in _send_stream_events(send_streams, call_id, delta):
                        yield event
                case Compacting() | Compacted() | CorrectionTaken():
                    yield part
                case ReasoningThought(text=text) if shown:
                    yield Thinking(text, at=run.now())
                case _:
                    pass
    except ModelError as error:
        for event in [
            *_retract_send_streams(send_streams),
            *_reply_error_events(run, error, grace, total, call, said),
        ]:
            yield event
        return
    except CallCancelled:
        for event in _retract_send_streams(send_streams):
            yield event
        call.text = _delivered(run, call.text) if shown else ""
        if call.reply is None and run.control.stop_requested:
            for event in stopped_calls.stop(run, call, total):
                yield event
            return
        if call.reply is None:
            for event in [
                *(stopped_calls.cut_short(run, call) if shown else []),
                *await take_corrections(run, cut=call.call_id),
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
    if run.tool_context.run.in_compose:
        text = declared_kind(text)[1]
    return run.answer_filter(text) if run.answer_filter else text


def _checkpoint_events(run: RunContext, reply: ModelReply, total: Usage) -> list[RunEvent]:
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
        call_id=reply.call_id,
        now=run.now(),
    )


def _closing_answer(run: RunContext, reply: ModelReply) -> bool:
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
        if run.control.has_redirect:
            for event in stopped_calls.not_run(
                run,
                rest,
                stopped_calls.CANCELLED_FOR_CORRECTION,
                summary=stopped_calls.NOT_RUN_CORRECTED,
            ):
                yield event
            return
        current = tasks.find(run.connection, task.id) if task else None
        if current and current.wait_reason in waits.STOPS_A_RUNS_CALLS:
            for event in stopped_calls.not_run(
                run, rest, "Paused to reconcile an unknown outcome."
            ):
                yield event
            break
        if len(batch) > 1:
            for call in batch:
                yield tool_start(call, at=run.now())
            parked = False
            async for event in together([run_tool(run, call, offered) for call in batch]):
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
    if run.compressor.try_prune(run.session_id, plan):
        return
    yield Compacting()
    compaction = await run.compressor.compress(run.session_id, plan)
    if compaction is not None:
        run.instructions = compaction.instructions
        conversation_notes.after_summary(run)
        yield Compacted(compaction.compacted_through)


async def _relevant_skills(run: RunContext, *, grace: bool) -> str:
    if grace or RETRIEVED_PER_TURN not in run.instructions:
        return ""
    stored = active_history(run.connection, run.session_id)
    if not stored:
        return ""
    newest = stored[-1]
    shown = newest.message.display_metadata
    if (
        newest.message.role != "user"
        or newest.message.summary
        or shown.hidden
        or shown.from_atlas
        or (run.noted and run.note_on == newest.id)
    ):
        return ""
    offered = capability_names(run.tools, run.tool_context.tool_catalog)
    return await relevant_skills_note(
        replace(run.tool_context, offered=offered),
        newest.message.content,
        tool_names=offered,
    )


async def _call(run: RunContext, *, grace: bool) -> AsyncIterator[StreamPart | CorrectionTaken]:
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
    run.relevant_skills = await _relevant_skills(run, grace=grace)
    for taken in await take_corrections(run, cut=None):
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
    async with aclosing(stream) as parts:
        async for part in parts:
            yield part


def _request(run: RunContext, grace: bool) -> ModelRequest:
    """Each call is the one before plus what happened since
    (docs/adr/2026-10-22-the-conversation-is-written-once.md)."""
    return ModelRequest(
        run.instructions,
        model_history(run),
        run.effort,
        RUN_ANSWER_TOKENS,
        run.tools,
        cache_scope=run.session_id,
        runs_own=True,
        calls_allowed=not grace and not run.answering,
        recorded_tool_outputs=run.recorded_tool_outputs,
        reasoning_summary=run.reasoning_summary,
        note=conversation_notes.private_request(run, grace),
    )


def _save_reply(run: RunContext, reply: ModelReply) -> None:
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
            call_id=reply.call_id,
            now=now,
            message_id=message_id,
        )
