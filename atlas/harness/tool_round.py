"""Running one model reply's tool calls in batches: read-only calls run together while mutating
calls stay sequential, respecting stop, restart, redirect, park, and browser replanning."""

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from atlas.harness import stopped_calls, task_endings
from atlas.harness.browser_round import REPLAN, changes_page
from atlas.harness.call_so_far import SoFar
from atlas.harness.events import MessageComplete, RunEvent, ToolComplete
from atlas.harness.openai_transport import ModelReply
from atlas.harness.side_by_side import may_run_beside, saved_in_order
from atlas.harness.tool_batches import batches, together
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool
from atlas.store import tasks, waits
from atlas.store.usage import Usage
from atlas.tools.registry import concrete_call

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


async def run_tool_round(
    run: "RunContext", reply: ModelReply, offered: frozenset[str], total: Usage
) -> AsyncIterator[RunEvent]:
    """Run every tool call of `reply` in batches until done, parked, stopped, or redirected."""
    run.guard.begin_turn()
    task = run.tool_context.run_state.task
    browser_changed, index = False, 0
    for batch in batches(
        reply.tool_calls, side_by_side=lambda call: may_run_beside(call, run.tool_context)
    ):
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
            async for event in together(
                saved_in_order(batch, lambda call, turn: run_tool(run, call, offered, turn=turn))
            ):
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
