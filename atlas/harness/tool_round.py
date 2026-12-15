"""Running one model reply's tool calls in batches: read-only calls run together while mutating
calls stay sequential, respecting stop, restart, redirect, park, and browser replanning."""

from collections.abc import AsyncIterator, Sequence
from typing import TYPE_CHECKING

from atlas.harness import stopped_calls, task_endings
from atlas.harness.browser_round import REPLAN, changes_page
from atlas.harness.call_so_far import SoFar
from atlas.harness.events import MessageComplete, RunEvent, ToolComplete
from atlas.harness.openai_transport import ModelReply
from atlas.harness.tool_batches import batches, together
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool
from atlas.store import tasks, waits
from atlas.store.sessions import ToolCall
from atlas.store.usage import Usage
from atlas.tools.registry import concrete_call, holds_the_turn, waits_on_its_card

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

_WAITING_ON_CARD = (
    "[Waiting for the user's approval card: {name} did not run. "
    "Run it again after the card is decided if it is still needed.]"
)
_NOT_RUN_WAITING_ON_CARD = "Not run: waiting for your approval."


def _chat_turn(run: "RunContext", task: tasks.Task | None) -> bool:
    return (
        task is not None
        and run.tool_context.run.in_chat
        and run.tool_context.run.kind.users_chat
        and not run.tool_context.run.subagent
    )


def _raised_turn_holding_card(
    run: "RunContext",
    task: tasks.Task | None,
    calls: Sequence[ToolCall],
    *,
    was_holding: bool,
) -> bool:
    if (
        was_holding
        or not _chat_turn(run, task)
        or run.control.has_corrections
        or run.control.stop_requested
        or run.control.restart_requested
    ):
        return False
    assert task is not None
    return holds_the_turn(run.connection, task) and any(
        waits_on_its_card(run.connection, run.session_id, call.call_id) for call in calls
    )


def _end_on_card(run: "RunContext", remaining: Sequence[ToolCall], total: Usage) -> list[RunEvent]:
    return [
        *stopped_calls.not_run(run, remaining, _WAITING_ON_CARD, summary=_NOT_RUN_WAITING_ON_CARD),
        MessageComplete("complete", "", usage=total),
    ]


async def run_tool_round(
    run: "RunContext", reply: ModelReply, offered: frozenset[str], total: Usage
) -> AsyncIterator[RunEvent]:
    """Run every tool call of `reply` in batches until done, parked, stopped, or redirected."""
    task = run.tool_context.run_state.task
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
        was_holding = bool(task and _chat_turn(run, task) and holds_the_turn(run.connection, task))
        parked = False
        if len(batch) > 1:
            for call in batch:
                yield tool_start(call, at=run.now())
            async for event in together([run_tool(run, call, offered) for call in batch]):
                yield event
                parked = parked or (isinstance(event, ToolComplete) and event.parks)
        else:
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
            async for event in run_tool(run, tool_call, offered):
                yield event
                parked = parked or (isinstance(event, ToolComplete) and event.parks)
            browser_changed = browser_changed or browser_input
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
        if _raised_turn_holding_card(run, task, batch, was_holding=was_holding):
            for event in _end_on_card(run, reply.tool_calls[index:], total):
                yield event
            return
    current = tasks.find(run.connection, task.id) if task else None
    if current and current.wait_reason == "stalled":
        yield MessageComplete("complete", current.result, usage=total, stalled=True)
