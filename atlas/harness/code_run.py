"""Atlas Code run helpers kept beside `agent.py` and `loop.py`: model and effort overrides,
advisor wiring, step-budget warning, clean limit closing, and single empty-response retry."""

import sqlite3
from typing import TYPE_CHECKING

from atlas.config import ReasoningSummary, execution_policy
from atlas.harness import code_advisor, guide_reminders, proactive_research, silence_reminders
from atlas.harness.budget import Budget, Closing
from atlas.harness.checkpoint_call import closing_kind
from atlas.harness.code_advisor import AdvisorRuntime, CodeAdvisorCallable
from atlas.harness.openai_transport import ModelReply
from atlas.model_settings import Effort
from atlas.store import code_sessions, tasks

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

EMPTY_RESPONSE_NUDGE = (
    "Your last turn returned an empty response with no tool calls. Continue your work with "
    "tools, or summarize cleanly what was completed and any blockers."
)


def is_code_run(run: "RunContext") -> bool:
    """Whether `run` is an Atlas Code session run."""
    return run.tool_context.run.kind.name == "code"


def model_override_for(
    connection: sqlite3.Connection, session_id: str, kind: str | None, fallback: str
) -> str:
    """Resolve `code_sessions.model_override` on top-level turns, else `fallback`."""
    if kind is not None:
        return fallback
    session = code_sessions.get(connection, session_id)
    return session.model_override if session is not None and session.model_override else fallback


def effort_override_for(
    connection: sqlite3.Connection, session_id: str, kind: str | None, fallback: Effort
) -> Effort:
    """Resolve `code_sessions.effort_override` on top-level turns, else `fallback`."""
    if kind is not None:
        return fallback
    session = code_sessions.get(connection, session_id)
    return session.effort_override if session is not None and session.effort_override else fallback


def turn_settings(
    connection: sqlite3.Connection, task: tasks.Task, default_summary: ReasoningSummary
) -> tuple[ReasoningSummary, int | None]:
    """Return `(reasoning_summary, max_iterations)` for `task`."""
    session = code_sessions.get(connection, task.session_id)
    summary: ReasoningSummary = (
        "auto" if task.toolset == "code" or session is not None else default_summary
    )
    return summary, session.step_budget if session is not None else None


def advisor_for_task(runtime: AdvisorRuntime, task: tasks.Task) -> CodeAdvisorCallable | None:
    """Bind `CodeAdvisor` for Atlas Code sessions; None for other runs."""
    if task.toolset != "code" and code_sessions.get(runtime.connection, task.session_id) is None:
        return None
    return code_advisor.advisor_port(runtime, task.session_id)


def closing_for_grace(run: "RunContext", *, budget_grace: bool, timed_out: bool) -> Closing:
    """Select the closing call kind when a run enters its grace turn."""
    if is_code_run(run) and budget_grace:
        return "code_limit"
    if budget_grace or timed_out:
        return closing_kind(run.connection, run.tool_context.run_state.task)
    return "searched"


def budget_for_run(run: "RunContext") -> Budget:
    """Build the iteration `Budget` for `run`, honoring `run.max_iterations` when set."""
    task = run.tool_context.run_state.task
    limit = run.max_iterations if run.max_iterations is not None else execution_policy().iterations
    return Budget(
        max_iterations=proactive_research.budget_iterations_for(task, limit),
        spent=task.iterations if task else 0,
    )


def apply_step_reminders(
    run: "RunContext",
    budget: Budget,
    offered: frozenset[str],
    *,
    warned: bool,
    had_tool_calls: bool,
) -> bool:
    """Update post-step guide, silence, and Atlas Code step-budget reminders on `run`."""
    run.guide_reminders = guide_reminders.after_step(run.connection, run.tool_context, offered)
    if run.speaks:
        run.reminder = silence_reminders.after_step(
            run.connection, run.session_id, delegates="Task" in offered
        )
        return warned
    return warn_step_budget(run, budget, warned=warned, had_tool_calls=had_tool_calls)


def warn_step_budget(
    run: "RunContext", budget: Budget, *, warned: bool, had_tool_calls: bool
) -> bool:
    """Inject the step-budget countdown warning once on `code` runs entering the last 10 steps."""
    if not warned and had_tool_calls and is_code_run(run) and (warning := budget.code_warning()):
        run.reminder = warning
        return True
    return warned


def retry_empty_response(run: "RunContext", reply: ModelReply, *, skip: bool) -> bool:
    """Queue a single corrective nudge when a `code` turn returns empty text and no tool calls."""
    if skip or not is_code_run(run) or reply.tool_calls or reply.text.strip():
        return False
    run.empty_retry = EMPTY_RESPONSE_NUDGE
    return True
