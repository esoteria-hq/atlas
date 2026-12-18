"""Clock-injected pacing for long runs and helpers: wrap-up reminders, progress pings, and
4.5-minute prompt-cache keepalive tracking."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from atlas.config import execution_policy
from atlas.harness import proactive_research
from atlas.store.sessions import ToolCall

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

_EPSILON = 1e-9


def _format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    minutes, rem = divmod(total, 60)
    if minutes == 0:
        return f"{rem}s"
    if rem == 0:
        return f"{minutes}m"
    return f"{minutes}m {rem}s"


def format_progress_ping(completed_steps: int, last_tool: str | None, elapsed_s: float) -> str:
    """Format a concise, calm progress update for a long-running helper."""
    duration = _format_duration(elapsed_s)
    steps_word = "step" if completed_steps == 1 else "steps"
    detail = f", last: {last_tool}" if last_tool else ""
    return f"Still working ({duration} elapsed, {completed_steps} {steps_word} completed{detail})."


@dataclass
class WrapUpClock:
    """Emits periodic wrap-up reminders once a run nears its step or wall-clock budget."""

    started_at: float
    wall_budget_s: float | None = None
    step_budget: int | None = None
    repeat_interval_s: float = field(default=300.0, kw_only=True)
    wrap_fraction: float = field(default=0.85, kw_only=True)
    final_window_s: float = field(default=300.0, kw_only=True)
    _last_reminded_at: float | None = field(default=None, init=False)

    @property
    def last_reminded_at(self) -> float | None:
        return self._last_reminded_at

    def due_reminder(self, now: float, step: int) -> str | None:
        """Return a wrap-up instruction when budget threshold is met and repeat interval elapsed."""
        step_due = (
            self.step_budget is not None
            and self.step_budget > 0
            and step >= self.step_budget * self.wrap_fraction - _EPSILON
        )
        wall_due = False
        remaining_s: float | None = None
        if self.wall_budget_s is not None and self.wall_budget_s > 0:
            elapsed_s = max(0.0, now - self.started_at)
            remaining_s = max(0.0, self.wall_budget_s - elapsed_s)
            threshold_s = max(
                self.wall_budget_s * self.wrap_fraction,
                self.wall_budget_s - self.final_window_s,
            )
            wall_due = elapsed_s >= threshold_s - _EPSILON

        if not (step_due or wall_due):
            return None
        if (
            self._last_reminded_at is not None
            and (now - self._last_reminded_at) < self.repeat_interval_s - _EPSILON
        ):
            return None

        self._last_reminded_at = now
        return self._build_reminder(step=step, step_due=step_due, remaining_s=remaining_s)

    def _build_reminder(self, *, step: int, step_due: bool, remaining_s: float | None) -> str:
        reasons: list[str] = []
        if step_due and self.step_budget is not None:
            left = max(0, self.step_budget - step)
            reasons.append(f"step {step} of {self.step_budget} ({left} left)")
        if remaining_s is not None:
            reasons.append(f"{_format_duration(remaining_s)} of wall-clock budget left")
        budget_note = "; ".join(reasons) if reasons else "budget limit approaching"
        return (
            f"Wrap-up notice ({budget_note}): stop opening new branches of exploration, "
            "finish any quick verification, and synthesize your partial or complete findings "
            "and remaining gaps now so work is not lost at the hard limit."
        )


@dataclass
class ProgressPingClock:
    """Schedules calm progress pings on long-running background helpers (>90s by default)."""

    started_at: float
    first_ping_s: float = field(default=90.0, kw_only=True)
    interval_s: float = field(default=120.0, kw_only=True)
    _last_ping_at: float | None = field(default=None, init=False)
    ping_count: int = field(default=0, init=False)

    @property
    def last_ping_at(self) -> float | None:
        return self._last_ping_at

    def should_ping(self, now: float) -> bool:
        """Return whether a progress ping is due at `now`."""
        if self._last_ping_at is None:
            return (now - self.started_at) >= self.first_ping_s - _EPSILON
        return (now - self._last_ping_at) >= self.interval_s - _EPSILON

    def mark_pinged(self, now: float) -> None:
        """Record that a progress ping was emitted at `now`."""
        self._last_ping_at = now
        self.ping_count += 1

    @staticmethod
    def format_progress_ping(completed_steps: int, last_tool: str | None, elapsed_s: float) -> str:
        return format_progress_ping(completed_steps, last_tool, elapsed_s)


@dataclass
class CacheKeepaliveTracker:
    """Tracks elapsed time since the last model request to keep 5-minute prompt caches warm."""

    interval_s: float = 270.0
    _last_activity_at: float | None = field(default=None, init=False)

    @property
    def last_activity_at(self) -> float | None:
        return self._last_activity_at

    def record_activity(self, now: float) -> None:
        """Record model-request activity at `now`."""
        self._last_activity_at = now

    def is_due(self, now: float) -> bool:
        """Return True once `interval_s` has elapsed since the last recorded model activity."""
        if self._last_activity_at is None:
            return False
        return (now - self._last_activity_at) >= self.interval_s - _EPSILON

    def due_at(self) -> float | None:
        """Return the next timestamp when a cache keepalive ping becomes due."""
        if self._last_activity_at is None:
            return None
        return self._last_activity_at + self.interval_s


@dataclass
class HelperClocks:
    """Per-run bundle of wrap-up, progress-ping, and cache-keepalive clocks."""

    wrap_up: WrapUpClock
    progress_ping: ProgressPingClock
    keepalive: CacheKeepaliveTracker
    initial_calls: int = 0
    _calls: int = field(default=0, init=False)
    completed_steps: int = field(default=0, init=False)
    last_tool: str | None = field(default=None, init=False)
    last_progress_ping: str | None = field(default=None, init=False)

    @classmethod
    def for_run(cls, run: RunContext) -> HelperClocks:
        task = run.tool_context.run_state.task
        policy = execution_policy()
        started_at = task.created_at if task is not None else run.now()
        if proactive_research.is_proactive_researcher(task):
            step_budget: int | None = proactive_research.MAX_RESEARCHER_CALLS
            wall_budget_s: float | None = proactive_research.RESEARCHER_WAIT_SECONDS
        elif task is not None and task.parent_id is not None:
            step_budget = policy.subagent_calls
            wall_budget_s = None
        else:
            step_budget = policy.check_in_calls
            wall_budget_s = None
        return cls(
            wrap_up=WrapUpClock(started_at, wall_budget_s, step_budget),
            progress_ping=ProgressPingClock(started_at),
            keepalive=CacheKeepaliveTracker(),
            initial_calls=task.calls_since_direction if task is not None else 0,
        )

    def before_model_call(self, run: RunContext, *, grace: bool) -> None:
        """Update keepalive activity, inject due wrap-up notes, and record helper progress pings."""
        now = run.now()
        self.keepalive.record_activity(now)
        if grace:
            return
        step = self.initial_calls + self._calls
        reminder = self.wrap_up.due_reminder(now, step)
        if reminder is not None and reminder not in run.guide_reminders:
            run.guide_reminders.append(reminder)
        task = run.tool_context.run_state.task
        if task is not None and task.parent_id is not None and self.progress_ping.should_ping(now):
            self.progress_ping.mark_pinged(now)
            self.last_progress_ping = format_progress_ping(
                self.completed_steps, self.last_tool, now - self.progress_ping.started_at
            )
            logger.info("helper progress task=%s: %s", task.id, self.last_progress_ping)

    def after_reply(self, run: RunContext, *, now: float, tool_calls: Sequence[ToolCall]) -> None:
        """Advance step counts, refresh cache keepalive, and inform the message-flood guard."""
        self.keepalive.record_activity(now)
        self._calls += 1
        if tool_calls:
            self.completed_steps += len(tool_calls)
            self.last_tool = tool_calls[-1].name
            return
        run.guard.record_assistant_message(has_tool_calls=False)
