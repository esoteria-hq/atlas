"""One tool call of a run's step: its step recorded once, the guard asked before and after, the
tool run as its own task (`tool_call.run_call`) with its waits on busy providers and what it prints
reported, and its result saved right after it ran (`tool_results.save_result`), then reported with
an Atlas Code step's structured outcome (`code_step_detail`)."""

import json
import time
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

from atlas.harness.code_advisor import LOOP_ADVISOR_ESCALATION_NOTE
from atlas.harness.code_step_detail import extract_code_detail
from atlas.harness.events import ToolComplete, ToolOutputDelta, ToolWaiting
from atlas.harness.loop_guards import STALLED
from atlas.harness.side_by_side import Turn, at_once
from atlas.harness.tool_call import run_call
from atlas.harness.tool_results import SaveOptions, save_result
from atlas.source_refs import merged_sources
from atlas.store import tasks
from atlas.store.sessions import ToolCall, active_messages
from atlas.tools.registry import ToolContext, ToolOutcome, concrete_call

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


def _result_info_cards(name: str, output: str) -> tuple[dict[str, Any], ...]:
    """Return tool-owned info cards for Direct Chat steps where SendToUser is not offered."""
    if name != "GetWeather" or not output:
        return ()
    try:
        parsed: object = json.loads(output)
    except ValueError:
        return ()
    if not isinstance(parsed, dict):
        return ()
    data = cast(dict[str, Any], parsed)
    if data.get("card_id") is not None:
        return ()
    card = data.get("card")
    if isinstance(card, dict) and cast(dict[str, Any], card).get("kind") == "weather":
        return (cast(dict[str, Any], card),)
    return ()


def _advisor_escalation(run: "RunContext", name: str, offered: frozenset[str], note: str) -> str:
    if (
        not note
        or run.tool_context.run.kind.name != "code"
        or "CodeAdvisor" not in offered
        or name == "CodeAdvisor"
    ):
        return note
    return f"{note} {LOOP_ADVISOR_ESCALATION_NOTE}"


def _step_context(
    run: "RunContext", call: ToolCall, name: str, offered: frozenset[str], turn: Turn | None
) -> ToolContext:
    evidence = (
        merged_sources(
            [message.source_refs for message in active_messages(run.connection, run.session_id)]
        )
        if name in {"WriteFile", "EditFile"}
        else ()
    )
    return replace(
        run.tool_context,
        run_state=replace(
            run.tool_context.run_state,
            tool_call_id=call.call_id,
            evidence_sources=evidence,
            turn=turn,
        ),
        catalog=replace(run.tool_context.catalog, offered=offered),
    )


async def run_tool(
    run: "RunContext",
    call: ToolCall,
    offered: frozenset[str],
    *,
    turn: Turn | None = None,
) -> AsyncGenerator[ToolWaiting | ToolOutputDelta | ToolComplete]:
    """Run one call, reporting its step's waits on busy providers as they start and end and what
    it prints as it prints it; save its result, once `turn` returns, then report it."""
    task = run.tool_context.run_state.task
    name, arguments = concrete_call(call.name, call.arguments)
    if task and not tasks.start_step(run.connection, task, call.call_id, name, arguments):
        previous = run.connection.execute(
            "SELECT status,output FROM task_steps WHERE task_id=? AND call_id=?",
            (task.id, call.call_id),
        ).fetchone()
        recorded = previous[1] if previous and previous[0] == "completed" else None
        outcome = ToolOutcome(
            recorded or '{"error":"This step already ran or its execution owner changed."}',
            False,
            "Step not repeated; retained recorded outcome." if recorded else "Step not repeated.",
        )
        save_result(run, call, outcome, SaveOptions(offered=offered))
        yield ToolComplete(call.call_id, name, False, outcome.summary, at=run.now())
        return
    if refusal := run.guard.before(name, arguments):
        escalation = (
            LOOP_ADVISOR_ESCALATION_NOTE
            if (
                not refusal.pause
                and run.tool_context.run.kind.name == "code"
                and "CodeAdvisor" in offered
                and name != "CodeAdvisor"
            )
            else ""
        )
        save_result(
            run,
            call,
            ToolOutcome(refusal.output, False, refusal.summary),
            SaveOptions(note=escalation, offered=offered),
        )
        if task and refusal.pause:
            tasks.stall(run.connection, task, STALLED)
        yield ToolComplete(call.call_id, name, False, refusal.summary, at=run.now())
        return
    if run.tool_answers is not None:
        answered = run.tool_answers(name, arguments)
        if answered.recorded_output is not None:
            run.recorded_tool_outputs[call.call_id] = answered.recorded_output
        save_result(run, call, answered, SaveOptions(offered=offered))
        yield ToolComplete(
            call.call_id,
            name,
            answered.ok,
            answered.summary,
            answered.ends_run,
            at=run.now(),
            detail=extract_code_detail(name, answered.output),
            cards=_result_info_cards(name, answered.output) if answered.ok else (),
        )
        return
    context = _step_context(run, call, name, offered, turn)
    waited, started = False, time.time()  # noqa: TID251 - measures how long a real call took
    async with aclosing(run_call(call.name, call.arguments, context, offered=offered)) as told:
        async for event in told:
            if isinstance(event, ToolOutputDelta):
                yield replace(event, at=run.now())
                continue
            if isinstance(event, ToolWaiting):
                waited = waited or event.wait is not None
                yield event
                continue
            await (turn or at_once)()
            if task:
                tasks.resource_wait(run.connection, run.session_id, False)
            said = _advisor_escalation(
                run,
                name,
                offered,
                run.guard.after(name, arguments, event.output, ok=event.ok, waited=waited),
            )
            save_result(
                run,
                call,
                event,
                SaveOptions(note=said, started_at=started, offered=offered),
            )
            yield ToolComplete(
                call.call_id,
                name,
                event.ok,
                event.summary,
                event.ends_run,
                at=run.now(),
                parks=event.parks,
                detail=extract_code_detail(name, event.output),
                cards=_result_info_cards(name, event.output) if event.ok else (),
            )
