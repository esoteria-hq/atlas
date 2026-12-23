"""One run's turns: call the model, run the tools it calls, and repeat until it answers or is
stopped; a history grown too large is compressed before the call that would carry it, and the
user's corrections are taken in as they come."""

import logging
import sqlite3
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from atlas import config
from atlas.config import Effort, ReasoningSummary, execution_policy
from atlas.harness import (
    after_step,
    card_answer,
    closing_words,
    code_run,
    conversation_notes,
    direct_control,
    disk_pressure,
    early_wake,
    frozen_prompt,
    plan_limit,
    proactive_research,
    stopped_calls,
    subscription_choice,
    subscription_waterfall,
    task_endings,
    undelivered_reply,
    who_answers,
)
from atlas.harness.async_compaction import AsyncCompactor
from atlas.harness.async_compaction import compress as _compress
from atlas.harness.async_compaction import compress_due as compress_due
from atlas.harness.budget import Closing
from atlas.harness.call_so_far import SoFar, ThoughtTracker
from atlas.harness.checkpoint_call import stream as checkpoint_stream
from atlas.harness.compose_instructions import ComposeStreamBuffer, declared_kind, visible_answer
from atlas.harness.compression import Compressor
from atlas.harness.control import CallCancelled, RunControl
from atlas.harness.corrections import sync_instruction_revision, take_corrections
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
from atlas.harness.helper_clocks import HelperClocks
from atlas.harness.loop_guards import LoopGuard
from atlas.harness.loop_history import RUN_ANSWER_TOKENS as RUN_ANSWER_TOKENS
from atlas.harness.loop_history import model_request, take_sent_request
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
from atlas.harness.tool_round import run_tool_round as _tool_round
from atlas.harness.warm_chat_sessions import WarmChatPool
from atlas.pictures import Picture
from atlas.store import (
    checkpoints,
    model_holds,
    model_keys,
    task_progress,
    task_suspension,
    tasks,
)
from atlas.store.db import transaction
from atlas.store.model_keys import SubscriptionName
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.sessions import JsonObject, active_history, add_message
from atlas.store.usage import Usage, record_usage
from atlas.tools.registry import (
    RETRIEVED_PER_TURN,
    SEND_TO_USER,
    SkillSnapshot,
    ToolContext,
    ToolOutcome,
    capability_names,
    relevant_skills_note,
    skill_context_prompt,
)

logger = logging.getLogger(__name__)

_CONTEXT_LIMIT_ERROR = (
    "This conversation reached the model's context limit, so Atlas stopped cleanly. "
    "Start a new chat, or ask about a smaller part of it."
)
_KNOWN_CONTEXT_PREFIXES = ("This conversation is too long", "This input is too large")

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
    async_compactor: AsyncCompactor = field(default_factory=AsyncCompactor)
    pictures: Mapping[int, Sequence[Picture]] = field(default_factory=dict[int, Sequence[Picture]])

    answer_filter: Callable[[str], str] | None = None
    tool_answers: ToolAnswers | None = None
    cache_scope: str | None = None
    warm_chats: WarmChatPool | None = None
    skill_note: str = ""
    relevant_skills: str = ""
    recorded_tool_outputs: dict[str, str] = field(default_factory=dict[str, str])
    reasoning_summary: ReasoningSummary = "none"
    model_override: str | None = None
    max_iterations: int | None = None

    checkpoint_revision: str | None = None
    reminding: bool = False
    answering: bool = False
    output_limited: bool = False
    own_rounds: int = 0
    handed_off: bool = False
    delegate_note: str = ""
    reminder: str = ""
    guide_reminders: list[str] = field(default_factory=list[str])
    disk_pressure_reminder: disk_pressure.DiskPressureReminder | None = None
    prefix_refreshed: bool = False
    owes_send: str = ""
    empty_retry: str = ""
    guard: LoopGuard = field(init=False)
    clocks: HelperClocks = field(init=False)
    closing: Closing = "checkpoint"
    turn_chars: int = 0
    noted: bool = False
    asked: set[str] = field(default_factory=set[str])
    note_on: int | None = None
    speaks: bool = False
    last_reply_id: int | None = None
    began_after: int | None = None
    to_type: bool | None = None
    last_request: tuple[ModelRequest, bool] | None = None

    def __post_init__(self) -> None:
        self.guard = LoopGuard(
            self.connection, self.tool_context.run_state.task, execution_policy()
        )
        self.clocks = HelperClocks.for_run(self)

    def now(self) -> float:
        return self.clock().timestamp()


async def run_turns(run: RunContext) -> AsyncGenerator[RunEvent]:
    """Run one quantum, ending with an answer, blocker, Stop or private checkpoint yield."""
    offered = capability_names(run.tools, run.tool_context.catalog.tool_catalog)
    run.speaks = SEND_TO_USER in offered and not run.tool_context.run.subagent
    if run.speaks and run.tool_answers is None:
        run.disk_pressure_reminder = await disk_pressure.check(run)
    if run.speaks and (stored := active_history(run.connection, run.session_id)):
        run.began_after = stored[-1].id
    if (
        on_subscription(run) is not None
        and (
            sub_turns := subscription_waterfall.turns(
                run, offered, lambda: model_request(run, grace=False)
            )
        )
        is not None
    ):
        turns = sub_turns
    else:
        if run.warm_chats is not None:
            run.warm_chats.evict(run.session_id)
        turns = who_answers.on_a_key(run, _turns(run, offered))
    if run.speaks:
        turns = spoken(
            turns,
            run.connection,
            lambda: run.last_reply_id,
            lambda sent: closing_words.keep(run, sent),
            run.now,
            run.tool_context.session_id,
            run.tool_context.run_state.task,
        )
    try:
        async with aclosing(turns) as events:
            async for event in events:
                yield event
    finally:
        run.control.end()
        await run.async_compactor.aclose()


def on_subscription(run: RunContext) -> SubscriptionName | None:
    """The subscription of the user's the run's turn runs on: every kind's does there, but a
    Rerun's, which replays the record, a background run routed to a dedicated background model,
    a chat subagent routed to a dedicated provider subagent model, and a Subagent type's on a
    model of its own (the video types' on Gemini), which only that model can do; None on a key."""
    if (
        run.tool_answers is not None
        or run.transport.model not in {config.language_model().model, run.model_override}
        or run.transport.uses_background_model()
        or run.transport.uses_subagent_model()
    ):
        return None
    return subscription_choice.chosen(run.connection)


async def wrap_up(run: RunContext, total: Usage) -> AsyncGenerator[RunEvent]:
    """Close an exhausted quantum with a checkpoint, check-in or subagent report."""
    run.closing = code_run.closing_for_grace(run, budget_grace=True, timed_out=False)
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


async def _turns(run: RunContext, offered: frozenset[str]) -> AsyncGenerator[RunEvent]:
    task = run.tool_context.run_state.task
    budget = code_run.budget_for_run(run)
    if run.tool_answers is None:
        early_wake.begin(run.connection, run.tool_context, offered)
    total = Usage()
    reminded = budget_warned = empty_nudged = truncated_nudged = advisor_escalated = False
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
        timed_out = proactive_research.time_budget_expired(task, run.now())
        grace = budget.grace or timed_out or run.guard.searched_out
        if grace:
            run.closing = code_run.closing_for_grace(
                run, budget_grace=budget.grace, timed_out=timed_out
            )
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
        run.delegate_note = run.reminder = run.owes_send = run.empty_retry = ""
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
        budget_warned = code_run.apply_step_reminders(
            run, budget, offered, warned=budget_warned, had_tool_calls=bool(reply.tool_calls)
        )
        advisor_escalated = await code_run.maybe_escalate_round(
            run, reply, already_escalated=advisor_escalated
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
            skip_retry = ends_run or budget.grace or interrupted
            if code_run.retry_truncated_response(run, reply, skip=skip_retry or truncated_nudged):
                truncated_nudged = True
                continue
            if code_run.retry_empty_response(run, reply, skip=skip_retry or empty_nudged):
                empty_nudged = True
                continue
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
    if notice := direct_control.terminal_notice(reply):
        return MessageComplete("complete", notice, usage=total, to_type=False)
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
    met = PlanLimit(who_answers.key_name(run.connection), str(error), error.resets_at)
    return None if grace else plan_limit.waits(run, total, met)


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
    run: RunContext, error: ModelError, grace: bool, total: Usage, call: SoFar, said: str
) -> list[RunEvent]:
    task = run.tool_context.run_state.task
    retract: list[RunEvent] = [MessageRetract(said)] if said else []
    if isinstance(error, OutputLimitReached) and not grace and not run.output_limited:
        run.output_limited = True
        return retract
    # A Compose press never waits
    # (docs/adr/2026-10-25-a-model-nobody-can-call-holds-the-work.md).
    pressed = run.tool_context.run.in_compose
    context_limit = isinstance(error, InputTooLarge | ContextOverflow)
    retryable = not (grace or pressed or context_limit) and error.retryable
    if isinstance(error, UsedUpUntil):
        if waiting := _plan_limit_hit(run, error, total, grace=grace):
            return [*retract, waiting]
    elif task and retryable and _tried_later(run, task, error):
        return [*retract, MessageComplete("yielded", "", usage=total, retry_after=run.now())]
    model_held = False
    if task and isinstance(error, ModelNotSetUp):
        model_held = _model_off(run, task, error, pressed=pressed)
    elif task and (grace or context_limit):
        tasks.pause(run.connection, task, "checkpoint" if grace else "context")
    text, _ = deliver_reply(run, call.text)
    raw = str(error).strip()
    if context_limit and not raw.startswith(_KNOWN_CONTEXT_PREFIXES):
        raw = _CONTEXT_LIMIT_ERROR
    return [
        MessageComplete(
            "error",
            "" if grace else text,
            raw,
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
    shown = not grace or run.closing in {"check-in", "searched", "code_limit"}
    in_compose = run.tool_context.run.in_compose
    held_back = run.answer_filter is not None
    compose_buffer = ComposeStreamBuffer() if in_compose and not held_back and shown else None
    saw_tool_call = False
    thinking = ThoughtTracker()
    try:
        async for part in _model_call(run, grace=grace):
            call.add(part)
            thinking.note(part, run.now())
            match part:
                case TextDelta(text=text) if shown:
                    if compose_buffer is not None:
                        if not saw_tool_call and (chunk := compose_buffer.feed(text)):
                            said += chunk
                            yield MessageDelta(chunk)
                    elif not held_back:
                        said += text
                        yield MessageDelta(text)
                    else:
                        deltas.append(text)
                case ToolCallStart(call_id=call_id, name=name):
                    if compose_buffer is not None:
                        saw_tool_call = True
                        if said:
                            yield MessageRetract(said)
                            said = ""
                    elif run.speaks and shown and not held_back and name == SEND_TO_USER:
                        send_streams[call_id] = SendStreamParser()
                case ToolCallArgsDelta(call_id=call_id, delta=delta) if call_id in send_streams:
                    for event in _send_stream_events(send_streams, call_id, delta):
                        yield event
                case Compacting() | Compacted() | CorrectionTaken():
                    yield part
                case ReasoningThought(text=text) if shown:
                    now = run.now()
                    thinking.record(text, now)
                    yield Thinking(text, at=now)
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
        call.text = deliver_reply(run, call.text)[0] if shown else ""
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
    if not grace and not reply.tool_calls and direct_control.used_computer(run):
        reply = replace(reply, text=visible_answer(reply.text))
    if compose_buffer is not None:
        if reply.tool_calls:
            if said:
                yield MessageRetract(said)
                said = ""
        elif tail := compose_buffer.flush():
            said += tail
            yield MessageDelta(tail)
        delivered, _ = deliver_reply(run, reply.text)
        if delivered and not said and not reply.tool_calls:
            yield MessageDelta(delivered)
        reply = replace(reply, text=delivered)
    elif held_back and shown:
        delivered, _ = deliver_reply(run, reply.text)
        for text in deltas if delivered == reply.text else [delivered]:
            if text:
                yield MessageDelta(text)
        reply = replace(reply, text=delivered)
    elif in_compose:
        to_type, words = declared_kind(reply.text)
        if words.strip():
            run.to_type = to_type
    yield thinking.attach(reply, speaks=run.speaks, now=run.now())


def deliver_reply(run: RunContext, words: str) -> tuple[str, bool | None]:
    """Strip Compose's opening kind marker, apply `run.answer_filter`, and update `run.to_type`."""
    to_type: bool | None = None
    if run.tool_context.run.in_compose:
        kind, words = declared_kind(words)
        to_type = kind if words.strip() else None
    if (filtered := run.answer_filter) is not None:
        after = filtered(words)
        if after != words:
            to_type = False
        words = after
    if to_type is not None:
        run.to_type = to_type
    return words, to_type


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
        if run.tool_context.run_state.task:
            tasks.pause(run.connection, run.tool_context.run_state.task, "checkpoint")
        return [
            MessageComplete("error", "", "Atlas could not save a valid checkpoint.", usage=total)
        ]
    if run.closing == "limit":
        note = proactive_research.limit_note(
            run.tool_context.run_state.task, execution_policy().subagent_calls
        )
        return [MessageComplete("complete", f"{note}\n\n{reply.text}", usage=total)]
    if run.closing == "check-in":
        return [MessageComplete("complete", reply.text, usage=total, checked_in=True)]
    if run.closing in {"searched", "code_limit"}:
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
    task = run.tool_context.run_state.task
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


async def _model_call(
    run: RunContext, *, grace: bool
) -> AsyncIterator[StreamPart | Compacting | Compacted | CorrectionTaken]:
    # Defer summaries until a call uses history. A named press uses only its own observations.
    if grace or not direct_control.current_window_only(run):
        async for event in compress_due(run, grace=grace):
            yield event
    try:
        async for part in _call(run, grace=grace):
            yield part
        return
    except (ContextOverflow, InputTooLarge) as overflow:
        plan = run.compressor.plan(
            run.session_id, overflowed=True, request=model_request(run, grace=grace)
        )
        if plan is None:
            raise
        compacting = compacted = False
        try:
            async for event in _compress(run, plan):
                compacting = compacting or isinstance(event, Compacting)
                compacted = compacted or isinstance(event, Compacted)
                yield event
        except ModelError as error:
            raise ContextOverflow(_CONTEXT_LIMIT_ERROR) from error
        if compacting and not compacted:
            raise overflow
    async for part in _call(run, grace=grace):
        yield part


async def _relevant_skills(
    run: RunContext,
    *,
    grace: bool,
    offered: frozenset[str] | None = None,
    skills: list[dict[str, Any]] | None = None,
) -> str:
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
        or (run.noted and run.note_on == newest.id)
    ):
        return ""
    names = (
        offered
        if offered is not None
        else capability_names(run.tools, run.tool_context.catalog.tool_catalog)
    )
    context = replace(run.tool_context, catalog=replace(run.tool_context.catalog, offered=names))
    return await relevant_skills_note(
        context, newest.message.content, tool_names=names, skills=skills
    )


async def refresh_turn_skills(
    run: RunContext, *, offered: frozenset[str], grace: bool = False
) -> None:
    """Populate `run.skill_note` and `run.relevant_skills` for the next
    `conversation_notes.write`."""
    if run.tool_context.run.kind.name == "code":
        run.skill_note = ""
        run.relevant_skills = ""
        return
    snapshot: SkillSnapshot | None = None
    if conversation_notes.will_write_note(run, grace=grace):
        if frozen_prompt.frozen_size(run.connection, run.session_id) == "slim":
            run.skill_note = ""
        else:
            snapshot = SkillSnapshot()
            context = replace(
                run.tool_context, catalog=replace(run.tool_context.catalog, offered=offered)
            )
            run.skill_note = await skill_context_prompt(context, snapshot=snapshot)
    run.relevant_skills = await _relevant_skills(
        run, grace=grace, offered=offered, skills=snapshot.skills if snapshot is not None else None
    )


async def _call(run: RunContext, *, grace: bool) -> AsyncIterator[StreamPart | CorrectionTaken]:
    for taken in await take_corrections(run, cut=None):
        yield taken
    offered = capability_names(run.tools, run.tool_context.catalog.tool_catalog)
    await refresh_turn_skills(run, offered=offered, grace=grace)
    run.clocks.before_model_call(run, grace=grace)
    conversation_notes.write(run, grace)
    task = run.tool_context.run_state.task
    if grace and task:
        run.checkpoint_revision = checkpoints.revision(run.connection, task)
    sync_instruction_revision(run)
    run.last_request = None
    request = model_request(run, grace=grace)
    run.last_request = (request, grace)
    run.turn_chars = 0
    direct = None if grace else direct_control.decide(run, offered)
    stream = (
        checkpoint_stream(run, request)
        if grace
        else run.control.model_call(
            direct_control.answer(direct)
            if direct
            else run.transport.stream(request, heard=run.control.heard),
            cut_when_stuck=run.transport.reports_events,
        )
    )
    async with aclosing(stream) as parts:
        async for part in parts:
            yield part


def _save_reply(run: RunContext, reply: ModelReply) -> None:
    now = run.now()
    run.clocks.after_reply(run, now=now, tool_calls=reply.tool_calls)
    task = run.tool_context.run_state.task
    with transaction(run.connection):
        if task and not tasks.same_execution(run.connection, task):
            return
        estimate = input_tokens(take_sent_request(run) or model_request(run, grace=False))
        message_id = add_message(
            run.connection,
            run.session_id,
            stopped_calls.kept(run, reply.message()),
            now=now,
            task_id=task.id if task else None,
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
