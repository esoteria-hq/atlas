"""A call's result as a run saves it for the model: whole, or bounded with the rest saved aside
(`task_sources`), all of one model response's results sharing TURN_CHARS; its step recorded as
done, or as uncertain, which pauses the task to be reconciled."""

import time
from typing import TYPE_CHECKING

from atlas.harness import rlm_context
from atlas.harness.loop_guards import noted
from atlas.source_evidence import tool_result
from atlas.source_refs import capture_sources, read_sources, sources_json
from atlas.store import task_sources, tasks, traces
from atlas.store.db import transaction
from atlas.store.sessions import DisplayMetadata, Message, ToolCall, add_message
from atlas.tools.registry import (
    RLM_EXECUTE,
    SEND_TO_USER,
    ToolOutcome,
    concrete_call,
    from_others,
    parse_arguments,
)

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

TURN_CHARS = 200_000
_POINTER_CHARS = 1_000
_READ_IN_PAGES = frozenset({"Read", "SearchFiles", "GetDynamicTools", "SearchAppActions", "Skill"})


def save_result(
    run: "RunContext",
    call: ToolCall,
    outcome: ToolOutcome,
    note: str = "",
    *,
    started_at: float | None = None,
) -> None:
    """Save a call's result for the model, with a loop guardrail's `note` (never in the step's
    recorded outcome), and trace it as sent, run from `started_at` (wall clock) until now; a call
    that never ran starts and ends now."""
    task = run.tool_context.run_state.task
    if task and not tasks.same_execution(run.connection, task):
        return
    name, arguments = concrete_call(call.name, call.arguments)
    with capture_sources(initial=outcome.source_refs):
        sent = (
            outcome.recorded_output
            if outcome.recorded_output is not None
            else _bounded_result(run, call, outcome, name)
        )
    result = Message(
        "tool",
        noted(outcome.output, note),
        api_content=noted(sent, note) if sent is not None else None,
        tool_call_id=call.call_id,
        tool_name=name,
        display_metadata=DisplayMetadata(ok=outcome.ok, summary=outcome.summary),
        source_refs=outcome.source_refs,
    )
    ended = time.time()  # noqa: TID251 - measures how long a real call took
    traces.tool_called(
        run.connection,
        call_id=call.call_id,
        name=name,
        arguments=arguments,
        output=outcome.recorded_output
        if outcome.recorded_output is not None
        else tool_result(
            result.api_content if result.api_content is not None else result.content,
            tool=name,
            from_others=from_others(name),
            call_id=call.call_id,
            references=read_sources(sources_json(result.source_refs)),
        ),
        ok=outcome.ok,
        summary=outcome.summary,
        ends_run=outcome.ends_run,
        started_at=started_at or ended,
        now=ended,
    )
    _record_result(run, call, outcome, result)


def _bounded_result(
    run: "RunContext", call: ToolCall, outcome: ToolOutcome, name: str
) -> str | None:
    if run.rlm is not None and name not in {RLM_EXECUTE, SEND_TO_USER}:
        offloaded = rlm_context.offload_tool_output(
            call.call_id, name, outcome.output, run.rlm.workspace, run.rlm.policy
        )
        if offloaded is not None:
            pointer, raw_chars = offloaded
            run.rlm.metrics.offloaded_tool_chars += raw_chars
            run.turn_chars += len(pointer)
            return pointer
    task = run.tool_context.run_state.task
    if task:
        label = "tool result " + call.call_id
        sent = (
            outcome.output
            if name in _READ_IN_PAGES
            else task_sources.bounded(run.connection, task, label, outcome.output, now=run.now())
        )
        if run.turn_chars + len(sent) > TURN_CHARS - _POINTER_CHARS:
            sent = task_sources.preview(
                run.connection,
                task,
                label,
                outcome.output,
                now=run.now(),
                room=TURN_CHARS - _POINTER_CHARS - run.turn_chars,
            )
        run.turn_chars += len(sent)
        return sent
    return None


def _record_result(
    run: "RunContext", call: ToolCall, outcome: ToolOutcome, result: Message
) -> None:
    task = run.tool_context.run_state.task
    with transaction(run.connection):
        if task and not tasks.same_execution(run.connection, task):
            return
        add_message(
            run.connection,
            run.session_id,
            result,
            now=run.now(),
            task_id=task.id if task else None,
        )
        if task:
            payload = parse_arguments(outcome.output)
            if payload and payload.get("uncertain") is True:
                run.connection.execute(
                    (
                        "UPDATE task_steps SET status='uncertain',output=? WHERE task_id=?"
                        " AND call_id=?"
                    ),
                    (outcome.output, task.id, call.call_id),
                )
                tasks.pause(run.connection, task, "reconciliation")
            else:
                tasks.complete_step(run.connection, task, call.call_id, outcome.output)
