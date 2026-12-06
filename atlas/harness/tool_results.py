"""A call's result as a run saves it for the model: whole, or bounded with the rest saved aside
(`task_sources`), all of one model response's results sharing TURN_CHARS; its step recorded as
done, or as uncertain, which pauses the task to be reconciled."""

import time
from typing import TYPE_CHECKING

from atlas.harness.loop_guards import noted
from atlas.source_evidence import tool_result
from atlas.source_refs import capture_sources, read_sources, sources_json
from atlas.store import task_sources, tasks, traces
from atlas.store.db import transaction
from atlas.store.sessions import DisplayMetadata, Message, ToolCall, add_message
from atlas.tools.registry import ToolOutcome, concrete_call, from_others, parse_arguments

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

# One model response's tool results together; past it a result is sent as a short preview, or
# only where it is saved, within the room kept for that.
TURN_CHARS = 200_000
_POINTER_CHARS = 1_000
# Tools whose results are saved again only past TURN_CHARS: Read and SearchFiles give bounded
# pages already, a catalog of tools or actions cut in the middle would hide the ones there
# (each takes a query to narrow it), and a skill cut in the middle would hide its rules: a
# skill may run to tens of KB (Skill keeps each file under 512 KiB).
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
    if run.tool_context.task and not tasks.same_execution(run.connection, run.tool_context.task):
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
        # As the model gets it: wrapped as evidence with its sources as saved (`openai_transport`).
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
    task = run.tool_context.task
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
    with transaction(run.connection):
        if run.tool_context.task and not tasks.same_execution(
            run.connection, run.tool_context.task
        ):
            return
        add_message(
            run.connection,
            run.session_id,
            result,
            now=run.now(),
            task_id=run.tool_context.task.id if run.tool_context.task else None,
        )
        if run.tool_context.task:
            payload = parse_arguments(outcome.output)
            if payload and payload.get("uncertain") is True:
                run.connection.execute(
                    (
                        "UPDATE task_steps SET status='uncertain',output=? WHERE task_id=?"
                        " AND call_id=?"
                    ),
                    (outcome.output, run.tool_context.task.id, call.call_id),
                )
                tasks.pause(run.connection, run.tool_context.task, "reconciliation")
            else:
                tasks.complete_step(
                    run.connection, run.tool_context.task, call.call_id, outcome.output
                )
