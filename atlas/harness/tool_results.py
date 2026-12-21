"""A call's result as a run saves it for the model: whole, or bounded with the rest saved aside
(`task_sources`), all of one model response's results sharing TURN_CHARS; its step recorded as
done, or as uncertain, which pauses the task to be reconciled."""

import json
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from atlas.harness.loop_guards import noted
from atlas.source_evidence import tool_result
from atlas.source_refs import capture_sources, read_sources, sources_json
from atlas.store import task_sources, tasks, traces
from atlas.store.db import transaction
from atlas.store.sessions import DisplayMetadata, Message, ToolCall, add_message
from atlas.store.task_sources import SpillBudget, TaskSource
from atlas.tools.registry import ToolOutcome, concrete_call, from_others, parse_arguments

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

TURN_CHARS = 200_000
_POINTER_CHARS = 1_000
_READ_IN_PAGES = frozenset(
    {"Read", "SearchFiles", "GetDynamicTools", "SearchAppActions", "Skill", "ReadRolodexFile"}
)


@dataclass(frozen=True)
class SaveOptions:
    """Optional step metadata attached when recording one tool result."""

    note: str = ""
    started_at: float | None = None
    offered: frozenset[str] | None = None


_DEFAULT_OPTIONS = SaveOptions()


def save_result(
    run: "RunContext",
    call: ToolCall,
    outcome: ToolOutcome,
    options: SaveOptions = _DEFAULT_OPTIONS,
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
            else _bounded_result(run, call, outcome, name, offered=options.offered)
        )
    result = Message(
        "tool",
        noted(outcome.output, options.note),
        api_content=noted(sent, options.note) if sent is not None else None,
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
        started_at=options.started_at or ended,
        now=ended,
    )
    _record_result(run, call, outcome, result)


def _is_json_payload(text: str) -> bool:
    stripped = text.lstrip()
    if not stripped or stripped[0] not in "{[":
        return False
    try:
        return isinstance(json.loads(stripped), (dict, list))
    except (ValueError, RecursionError):
        return False


def _bounded_result(
    run: "RunContext",
    call: ToolCall,
    outcome: ToolOutcome,
    name: str,
    *,
    offered: frozenset[str] | None = None,
) -> str | None:
    task = run.tool_context.run_state.task
    if task:
        source = TaskSource(run.connection, task, "tool result " + call.call_id, run.now())
        available = run.tool_context.catalog.offered if offered is None else offered
        can_read = "Read" in available
        can_search = can_read and "SearchFiles" in available
        # Structured JSON tools self-bound below SOURCE_BYTES and callers parse them as JSON;
        # raw plain-text outputs spill earlier at TOOL_SOURCE_BYTES. Both use compact previews.
        max_bytes = (
            task_sources.SOURCE_BYTES
            if _is_json_payload(outcome.output)
            else task_sources.TOOL_SOURCE_BYTES
        )
        budget = (
            SpillBudget(
                max_bytes=max_bytes,
                head_bytes=task_sources.TOOL_HEAD_BYTES,
                tail_bytes=task_sources.TOOL_TAIL_BYTES,
                can_read=True,
                can_search=can_search,
            )
            if can_read
            else SpillBudget(can_read=False, can_search=False)
        )
        sent = (
            outcome.output
            if name in _READ_IN_PAGES
            else task_sources.bounded_with(source, outcome.output, budget=budget)
        )
        if run.turn_chars + len(sent) > TURN_CHARS - _POINTER_CHARS:
            sent = task_sources.preview_with(
                source,
                outcome.output,
                room=TURN_CHARS - _POINTER_CHARS - run.turn_chars,
                budget=budget,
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
