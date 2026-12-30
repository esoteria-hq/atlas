"""Shared turn-loop plumbing for Claude and Codex subscription runs."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, cast

from atlas import web_providers
from atlas.config import execution_policy
from atlas.harness import (
    claude_history,
    code_run,
    conversation_notes,
    stopped_calls,
    subscription_choice,
    task_endings,
    warm_chat_sessions,
)
from atlas.harness.budget import Budget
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


def join_turn_text(existing: str, chunk: str) -> str:
    """Join two assistant text segments within a turn with one blank-line separator."""
    if not chunk.strip():
        return existing
    if not existing.strip():
        return chunk
    return f"{existing.rstrip(' \t\r\n')}\n\n{chunk.lstrip('\r\n')}"


class TurnText:
    """Accumulates assistant text in a subscription turn, tracking pending paragraph breaks."""

    def __init__(self) -> None:
        self._text = ""
        self._separate = False

    @property
    def text(self) -> str:
        return self._text

    @property
    def needs_break(self) -> bool:
        return self._separate

    def break_paragraph(self) -> None:
        if self._text.strip():
            self._separate = True

    def append(self, chunk: str, *, separate: bool = False) -> None:
        if not chunk:
            return
        if separate or self._separate:
            if not chunk.strip():
                return
            self._text = join_turn_text(self._text, chunk)
            self._separate = False
        else:
            self._text += chunk

    def take(self) -> str:
        text = self._text
        self.clear()
        return text

    def clear(self) -> None:
        self._text = ""
        self._separate = False


def _session_model_for(
    connection: sqlite3.Connection,
    session_id: str,
    subscription: SubscriptionName,
    *,
    override: str | None = None,
) -> str | None:
    session = stored.find_session(connection, session_id)
    picked = override or (session.model_override if session is not None else None)
    # At one plan's limit the other carries the chat on, on a model of its own.
    if picked and subscription_choice.plan_of(picked) in (subscription, None):
        return picked
    return None


def _background_subscription_model(
    connection: sqlite3.Connection, trigger: str | None, subscription: SubscriptionName
) -> str | None:
    if trigger is None or trigger in {"chat", "compose"}:
        return None
    bg = model_keys.saved_background_setting(connection)
    if bg is not None and bg.mode == "subscription" and bg.subscription == subscription:
        return bg.model
    return None


def chosen_subscription_model(run: RunContext, subscription: SubscriptionName) -> str | None:
    run_info = run.tool_context.run
    if not run_info.subagent:
        picked = _session_model_for(
            run.connection, run.session_id, subscription, override=run.model_override
        ) or _background_subscription_model(run.connection, run_info.trigger, subscription)
    elif run_info.subagent_type == "clone":
        task = run.tool_context.run_state.task
        root_override = (
            _session_model_for(
                run.connection, tasks.root(run.connection, task).session_id, subscription
            )
            if task is not None
            else None
        )
        picked = root_override or _background_subscription_model(
            run.connection, run_info.root_trigger, subscription
        )
    else:
        sub = model_keys.saved_subagent(run.connection)
        picked = (
            sub.model
            if sub is not None and sub.mode == "subscription" and sub.subscription == subscription
            else None
        )
    if picked is not None:
        return picked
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
class RedirectInput:
    so_far: SoFar
    total: Usage
    code_state: SubscriptionCodeState | None = None


@dataclass(frozen=True)
class RedirectStep:
    events: list[RunEvent]
    ending: MessageComplete | None = None
    spent: bool = False
    follow_up: tuple[PromptPart, ...] | None = None


async def prepare_redirect(
    run: RunContext,
    offered: frozenset[str],
    request: Callable[[], ModelRequest],
    state: RedirectInput,
) -> RedirectStep:
    """Handle stop/compaction/budget/follow-up between mid-turn redirect rounds."""
    if run.control.stop_requested:
        events: list[RunEvent] = []
        ending: MessageComplete | None = None
        for event in stopped_calls.stop(run, state.so_far, state.total):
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
    if state.code_state is not None and state.code_state.empty_retry is not None:
        retry = state.code_state.empty_retry
        state.code_state.empty_retry = None
        return RedirectStep([], follow_up=retry)
    taken, follow = await _next_follow_up(run, offered, request)
    return RedirectStep(list(taken), follow_up=follow)


_CODEX_CHAT_OPENING = (
    "The chat so far, from Atlas's record. Batch independent read tool calls in parallel when"
    " useful."
)
_CODEX_CODE_OPENING = (
    "The chat so far, from Atlas's record. Batch multi-file reads or searches via CodeScript "
    "or parallel read-only tool calls when helpful."
)


@dataclass
class SubscriptionCodeState:
    """Per-turn Atlas Code safety-net state shared by Claude and Codex subscription loops."""

    budget_warned: bool = False
    advisor_escalated: bool = False
    empty_nudged: bool = False
    had_tools: bool = False
    pending_note: str = ""
    empty_retry: tuple[PromptPart, ...] | None = None


def codex_opening(run: RunContext) -> str:
    """Return the opening prompt hint for a Codex subscription thread."""
    if run.tool_context.run.kind.name == "code":
        return _CODEX_CODE_OPENING
    return _CODEX_CHAT_OPENING


async def after_subscription_code_step(
    run: RunContext,
    call: ToolCall,
    state: SubscriptionCodeState,
) -> None:
    """Apply Atlas Code step-budget countdown and automatic CodeAdvisor loop-breaker escalation
    on Claude and Codex subscription runs."""
    if run.tool_context.run.kind.name != "code":
        return
    state.had_tools = True
    notes: list[str] = []
    if not state.budget_warned:
        task = run.tool_context.run_state.task
        current = tasks.find(run.connection, task.id) if task else None
        limit = (
            run.max_iterations if run.max_iterations is not None else execution_policy().iterations
        )
        budget = Budget(max_iterations=limit, spent=current.iterations if current else 0)
        if warning := budget.code_warning():
            state.budget_warned = True
            notes.append(warning)
    if not state.advisor_escalated and call.name != "CodeAdvisor":
        reason = code_run.detect_call_loop_trip(run, call)
        if reason:
            before_reminder = run.reminder
            escalated = await code_run.maybe_escalate_to_advisor(
                run,
                tripped_tool=call.name,
                reason=reason,
                already_escalated=False,
            )
            if escalated:
                state.advisor_escalated = True
                added = (
                    run.reminder.removeprefix(before_reminder).strip()
                    if before_reminder
                    else run.reminder.strip()
                )
                if added:
                    notes.append(added)
    if notes:
        state.pending_note = "\n\n".join(notes)


def consume_code_note(result_text: str, state: SubscriptionCodeState) -> str:
    """Attach any pending Atlas Code reminder (budget warning or advisor diagnosis) to a
    subscription tool result so the model sees it on the very next turn."""
    note = state.pending_note
    if not note:
        return result_text
    state.pending_note = ""
    return f"{result_text}\n\n[Atlas note]\n{note}"


def _maybe_empty_code_retry(
    run: RunContext,
    words: str,
    state: SubscriptionCodeState,
) -> bool:
    """Queue a single corrective follow-up when a `code` subscription turn finishes empty with
    no tool calls."""
    if (
        run.tool_context.run.kind.name != "code"
        or state.empty_nudged
        or state.had_tools
        or words.strip()
    ):
        return False
    state.empty_nudged = True
    state.empty_retry = (code_run.EMPTY_RESPONSE_NUDGE,)
    return True


def should_redirect_on_finish(
    run: RunContext,
    words: str,
    state: SubscriptionCodeState,
) -> bool:
    """Return True if a completed subscription turn should redirect for pending user corrections
    or a single corrective retry after an empty `code` turn."""
    if run.control.has_corrections and not run.control.stop_requested:
        return True
    return _maybe_empty_code_retry(run, words, state)


def uses_native_web_search(run: RunContext, offered: frozenset[str]) -> bool:
    """True when a subscription run should execute web searches natively inside its active
    session instead of booting an isolated subprocess per `WebSearch` tool call."""
    if "WebSearch" not in offered or run.tool_context.run.kind.sealed:
        return False
    subscription_web = run.tool_context.services.subscription_web
    available = subscription_web is not None and subscription_web.available()
    return web_providers.uses_subscription_search(subscription_available=available)


def profile_uses_native_web_search(database: sqlite3.Connection, *, now: float) -> bool:
    """Whether the profile's default web search route is a connected subscription."""
    from atlas.harness import subscription_waterfall

    available = bool(subscription_waterfall.ordered_subscriptions(database, now=now))
    return web_providers.uses_subscription_search(subscription_available=available)


def steps_left(run: RunContext) -> int:
    task = run.tool_context.run_state.task
    spent = tasks.find(run.connection, task.id) if task else None
    limit = run.max_iterations if run.max_iterations is not None else execution_policy().iterations
    return limit - (spent.iterations if spent else 0)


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
    run: RunContext,
    calls: ToolCall | Sequence[ToolCall],
    so_far: SoFar,
    total: Usage,
    *,
    skipped: bool = False,
) -> list[RunEvent] | None:
    """Return abort events when a step or batch must stop before executing `calls`, else None."""
    pending = [calls] if isinstance(calls, ToolCall) else list(calls)
    task = run.tool_context.run_state.task
    if task is not None:
        task_endings.lost(run.connection, task, run.control, now=run.now())
    if run.control.stop_requested:
        reason = stopped_calls.SKIPPED if skipped else stopped_calls.CANCELLED
        return [
            *stopped_calls.not_run(run, pending, reason),
            *stopped_calls.stop(run, so_far, total),
        ]
    if run.control.restart_requested:
        return [
            *stopped_calls.not_run(
                run, pending, stopped_calls.RESTARTED, summary=stopped_calls.NOT_RUN_RESTARTED
            ),
            MessageComplete("yielded", "", usage=total, restarting=True),
        ]
    current = tasks.find(run.connection, task.id) if task else None
    if current and current.wait_reason in waits.STOPS_A_RUNS_CALLS:
        return [
            *stopped_calls.not_run(run, pending, "Paused to reconcile an unknown outcome."),
            MessageComplete("interrupted", "", usage=total),
        ]
    return None
