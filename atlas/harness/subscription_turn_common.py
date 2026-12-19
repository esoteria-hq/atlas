"""Shared turn-loop plumbing for Claude and Codex subscription runs."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, cast

from atlas.config import execution_policy
from atlas.harness import (
    claude_history,
    conversation_notes,
    stopped_calls,
    task_endings,
    warm_chat_sessions,
)
from atlas.harness.call_so_far import SoFar, safe_call
from atlas.harness.claude_history import PromptPart
from atlas.harness.corrections import sync_instruction_revision, take_corrections
from atlas.harness.events import MessageComplete, RunEvent
from atlas.harness.loop import compress_due, refresh_turn_skills
from atlas.harness.openai_transport import ModelRequest
from atlas.source_evidence import tool_result
from atlas.store import model_keys, task_progress, tasks, waits
from atlas.store import sessions as stored
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.db import transaction
from atlas.store.model_keys import SubscriptionName
from atlas.store.sessions import JsonObject, ToolCall, active_history, add_message
from atlas.store.usage import Usage, record_usage
from atlas.text_security import redact
from atlas.tools.registry import from_others

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


def chosen_subscription_model(run: RunContext, subscription: SubscriptionName) -> str | None:
    if not run.tool_context.run.subagent:
        if run.model_override:
            return run.model_override
        session = stored.find_session(run.connection, run.session_id)
        if session is not None and session.model_override:
            return session.model_override
    sub = model_keys.saved_subagent(run.connection) if run.tool_context.run.subagent else None
    if sub is not None and sub.mode == "subscription" and sub.subscription == subscription:
        return sub.model
    chosen_sub = waterfall_store.subscription_for(run.connection, subscription)
    return chosen_sub.model if chosen_sub else None


def save_assistant_message(
    run: RunContext,
    message: stored.Message,
    model: str,
    on_saved: Callable[[int], None],
) -> bool:
    task = run.tool_context.run_state.task
    kept = replace(
        stopped_calls.kept(run, message),
        tool_calls=[safe_call(call) for call in message.tool_calls],
        reasoning_model=model,
    )
    now = run.now()
    with transaction(run.connection):
        if task and not tasks.same_execution(run.connection, task):
            return False
        message_id = add_message(
            run.connection, run.session_id, kept, now=now, task_id=task.id if task else None
        )
        run.last_reply_id = message_id
        on_saved(message_id)
    if task:
        task_progress.reset_retry(run.connection, task.id)
        tasks.advance_iteration(run.connection, task)
    return True


def record_run_usage(run: RunContext, model: str, usage: Usage, message_id: int | None) -> Usage:
    record_usage(
        run.connection,
        run.session_id,
        task="run",
        model=model,
        usage=usage,
        now=run.now(),
        message_id=message_id,
        call_id=None,
    )
    return usage


@dataclass(frozen=True)
class ParkState:
    spent: bool
    has_error: bool
    handed_over: bool


def can_park_warm(run: RunContext, ending: MessageComplete, state: ParkState) -> bool:
    return (
        warm_chat_sessions.should_park(run)
        and ending.status == "complete"
        and not ending.stalled
        and not state.spent
        and not state.has_error
        and not state.handed_over
        and not run.control.stop_requested
        and not run.control.restart_requested
    )


@dataclass(frozen=True)
class RedirectStep:
    events: list[RunEvent]
    ending: MessageComplete | None = None
    spent: bool = False
    follow_up: tuple[PromptPart, ...] | None = None


async def prepare_redirect(
    run: RunContext,
    offered: frozenset[str],
    so_far: SoFar,
    total: Usage,
    request: Callable[[], ModelRequest],
) -> RedirectStep:
    """Handle stop/compaction/budget/follow-up between mid-turn redirect rounds."""
    if run.control.stop_requested:
        events: list[RunEvent] = []
        ending: MessageComplete | None = None
        for event in stopped_calls.stop(run, so_far, total):
            if isinstance(event, MessageComplete):
                ending = event
            else:
                events.append(event)
        return RedirectStep(events, ending=ending)
    compacted: list[RunEvent] = [event async for event in compress_due(run)]
    if compacted:
        return RedirectStep(compacted)
    if steps_left(run) <= 0:
        return RedirectStep([], spent=True)
    taken, follow = await _next_follow_up(run, offered, request)
    return RedirectStep(list(taken), follow_up=follow)


def steps_left(run: RunContext) -> int:
    task = run.tool_context.run_state.task
    spent = tasks.find(run.connection, task.id) if task else None
    return execution_policy().iterations - (spent.iterations if spent else 0)


async def _next_follow_up(
    run: RunContext, offered: frozenset[str], request: Callable[[], ModelRequest]
) -> tuple[Sequence[RunEvent], tuple[PromptPart, ...] | None]:
    before = len(cast(list[JsonObject], run.transport.responses_body(request())["input"]))
    taken = await take_corrections(run, cut=None)
    if not taken:
        return [], None
    await refresh_turn_skills(run, offered=offered)
    conversation_notes.write(run, grace=False)
    run.relevant_skills = ""
    sync_instruction_revision(run)
    after = cast(list[JsonObject], run.transport.responses_body(request())["input"])
    return taken, claude_history.follow_up(after[before:])


def stored_tool_result(run: RunContext, call: ToolCall, fallback: str) -> str:
    for kept in reversed(active_history(run.connection, run.session_id)):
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
    return fallback


def pre_step_abort(
    run: RunContext, call: ToolCall, so_far: SoFar, total: Usage
) -> list[RunEvent] | None:
    """Return abort events when a step must stop before executing `call`, else None."""
    task = run.tool_context.run_state.task
    lost = task is not None and task_endings.lost(run.connection, task, run.control, now=run.now())
    if lost or run.control.stop_requested:
        return [
            *stopped_calls.not_run(run, [call], stopped_calls.CANCELLED),
            *stopped_calls.stop(run, so_far, total),
        ]
    if run.control.restart_requested:
        return [
            *stopped_calls.not_run(
                run, [call], stopped_calls.RESTARTED, summary=stopped_calls.NOT_RUN_RESTARTED
            ),
            MessageComplete("yielded", "", usage=total, restarting=True),
        ]
    current = tasks.find(run.connection, task.id) if task else None
    if current and current.wait_reason in waits.STOPS_A_RUNS_CALLS:
        return [
            *stopped_calls.not_run(run, [call], "Paused to reconcile an unknown outcome."),
            MessageComplete("interrupted", "", usage=total),
        ]
    return None
