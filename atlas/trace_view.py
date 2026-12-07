"""One run's Trace as text for an Admin: its row, then each model call in order, what it was sent
that the run's calls before it weren't, and what it answered."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import UTC, datetime
from typing import Any, cast

from atlas.store import desktop_beats, research_charges, runs, trace_outbox, traces


def run_line(run: runs.Run, marks: dict[str, float] | None = None) -> str:
    """One run on one line: when (UTC), its id, Trigger and toolset, ending, its Run outcome for a
    run Atlas started itself, session, cost and its marks."""
    ending = run.ending or "running"
    if run.detail:
        ending = f"{ending} ({_short(run.detail)})"
    ending = came_to(run, ending, said=_short)
    marked = ""
    if marks:
        said = [
            f"thumbs {'up' if value else 'down'}" if name == "thumbs" else name
            for name, value in sorted(marks.items())
        ]
        marked = f"  [{', '.join(said)}]"
    return (
        f"{when(run.started_at)}  {run.id}  {run.trigger:<7} {run.toolset:<9}  {ending}"
        f"  session {run.session_id}"
        f"  ${run.usage.cost_usd:.4f}{marked}"
    )


def came_to(run: runs.Run, ending: str, *, said: Callable[[str], str] = str) -> str:
    """`ending` (how the run ended, as the line words it) followed by its Run outcome: "waiting →
    stuck: why" for a real move, and "still waiting: why, since <when it ended>" when the outcome
    is the stage the run ended in."""
    if not run.outcome:
        return ending
    if run.outcome == run.ending and run.ended_at is not None:
        reason = run.outcome_reason or run.detail
        why = f": {said(reason)}" if reason else ""
        return f"still {run.outcome}{why}, since {when(run.ended_at)}"
    why = f": {said(run.outcome_reason)}" if run.outcome_reason else ""
    return f"{ending} → {run.outcome}{why}"


def exported(database: sqlite3.Connection, run: runs.Run) -> dict[str, Any]:
    """The run's whole Trace as JSON: the run, each call with the body it sent, each tool call."""
    return {
        "run": asdict(run),
        "calls": [
            {**asdict(call), "sent": traces.sent(database, call.id)}
            for call in traces.calls(database, run.id)
        ],
        "tool_calls": [asdict(tool) for tool in traces.tool_calls(database, run.id)],
    }


def outline(database: sqlite3.Connection, run: runs.Run) -> str:
    """The run's Trace without its words: its line, then each call's line and any error it
    answered, and each tool it called by name, how long that ran and whether it worked. Never
    what a call was sent or answered, nor what a tool was given or gave back, nor the run's own
    words for why it waits or how it ended."""
    lines = [run_line(_wordless(run))]
    tools_run = {tool.call_id: tool for tool in traces.tool_calls(database, run.id)}
    for number, call in enumerate(traces.calls(database, run.id), start=1):
        lines.append(_call_line(number, call, effort=None))
        if call.error_message:
            lines.append(_failed(call))
        if call.output.reasoning_items:
            lines.append(f"  answered {call.output.reasoning_items} reasoning item(s)")
        lines.append(f"  answered {len(call.output.text):,} characters of text")
        for call_id, name, _ in call.output.tool_calls:
            lines.append(f"  answered call {name} {call_id}")
            if (tool := tools_run.get(call_id)) is not None:
                lines.append(f"    ran {tool.ended_at - tool.started_at:.1f}s, {_went(tool)}")
    return "\n".join(lines) + "\n"


def outlined(database: sqlite3.Connection, run: runs.Run) -> dict[str, Any]:
    """`outline` as JSON: the run, each call's timings, usage, error and the tools it called by
    name, and each tool call's name, timings and whether it worked."""
    return {
        "run": asdict(_wordless(run)),
        "calls": [
            {
                "id": call.id,
                "kind": call.kind,
                "model": call.model,
                "status": call.status,
                "started_at": call.started_at,
                "first_token_at": call.first_token_at,
                "ended_at": call.ended_at,
                "usage": asdict(call.usage),
                "error_status": call.error_status,
                "error_code": call.error_code,
                "error_message": call.error_message,
                "answered_characters": len(call.output.text),
                "reasoning_items": call.output.reasoning_items,
                "called": [
                    {"call_id": call_id, "name": name}
                    for call_id, name, _ in call.output.tool_calls
                ],
            }
            for call in traces.calls(database, run.id)
        ],
        "tool_calls": [
            {
                "call_id": tool.call_id,
                "name": tool.name,
                "ok": tool.ok,
                "failed_in_its_result": tool.failed_in_its_result,
                "started_at": tool.started_at,
                "ended_at": tool.ended_at,
                "ends_run": tool.ends_run,
            }
            for tool in traces.tool_calls(database, run.id)
        ],
    }


def _wordless(run: runs.Run) -> runs.Run:
    """`run` without its detail and outcome reason, which can carry what Atlas said (a quiet
    run's reason is its result)."""
    return replace(run, detail=None, outcome_reason=None)


def size_line(held: traces.Size, outbox: trace_outbox.Health) -> str:
    """How much the Traces hold; what waits to reach Langfuse and since when, how much of it was
    too large for one request; what Langfuse refused and since when; and how many copies there
    may be missing what was sent."""
    since = f", the oldest since {when(outbox.oldest_waiting)}" if outbox.oldest_waiting else ""
    line = (
        f"Traces: {held.runs:,} runs, {held.calls:,} calls (model, picture and speech),"
        f" {held.tool_calls:,} tool calls, {held.bytes / 1_000_000:.1f} MB; {outbox.waiting:,}"
        f" waiting for Langfuse{since}"
    )
    if outbox.too_large:
        line += f", {outbox.too_large:,} last found too large for one request"
    if outbox.refused:
        line += (
            f"; {outbox.refused:,} refused by Langfuse, the oldest since"
            f" {when(outbox.oldest_refused or 0)} (atlas trace outbox list, retry or discard)"
        )
    if outbox.maybe_missing:
        copies = "copy" if outbox.maybe_missing == 1 else "copies"
        line += (
            f"; {outbox.maybe_missing:,} {copies} in Langfuse may be missing what was sent"
            " (its answer was lost, so it was never sent again)"
        )
    return line


def refused_line(refused: trace_outbox.Refused) -> str:
    """One item Langfuse refused, with what it answered."""
    what = f"{refused.what} {refused.run_id}" if refused.run_id else refused.what
    return f"{refused.id}  {when(refused.refused_at)}  {what}  {refused.error}\n"


def job_line(job: traces.JobWithCalls) -> str:
    """A job run that made traced calls, on one line, beside the runs: its count holds any
    picture or speech it paid for beside its model calls."""
    return (
        f"{when(job.started_at)}  job:{job.job_run_id}  job {job.job_id}"
        f"  {job.calls} call(s)  ${job.cost_usd:.4f}"
    )


def shown_job(database: sqlite3.Connection, job: traces.JobWithCalls) -> str:
    """A job run's model calls, each as sent and answered."""
    lines = [job_line(job)]
    lines += _calls(database, traces.job_calls(database, job.job_run_id), {})
    return "\n".join(lines) + "\n"


def side_line(call: traces.Call) -> str:
    """A model call made outside any run or job, on one line, beside the runs."""
    return (
        f"{when(call.started_at)}  side:{call.id}  side call {call.kind or 'unlabelled'}"
        f"  {call.status}  ${call.usage.cost_usd:.4f}"
    )


def shown_side(database: sqlite3.Connection, call: traces.Call) -> str:
    """A side call as sent and answered."""
    return "\n".join([side_line(call), *_calls(database, [call], {})]) + "\n"


def shown(database: sqlite3.Connection, run: runs.Run) -> str:
    """The whole Trace: each call's new instructions and input items in full (a text the run's
    earlier calls sent is named, not repeated), its tools by name, and its answer."""
    lines = [
        run_line(run),
        f"  {run.toolset} toolset, {run.surface or 'no'} surface, prompt {run.prompt_version},"
        f" {run.model}, task {run.task_id}",
    ]
    if run.parent_run_id:
        lines.append(f"  a Subagent's run, assigned by run {run.parent_run_id}")
    if run.routine_id:
        lines.append(f"  routine {run.routine_id}, occurrence {run.occurrence}")
    if paid := research_charges.of_run(database, run.id):
        # Beside the model's cost on the run's line: what its web research was charged.
        lines.append(
            f"  paid research ${sum(row[4] for row in paid):.5f}: "
            + "; ".join(
                f"{provider} {operation}, {calls} call{'' if calls == 1 else 's'}, {units} units"
                for provider, operation, calls, units, _ in paid
            )
        )
    tools_run = {tool.call_id: tool for tool in traces.tool_calls(database, run.id)}
    lines += _calls(database, traces.calls(database, run.id), tools_run)
    lines += _pressed(
        [tool for tool in tools_run.values() if tool.call_id.startswith(traces.CARD_PRESS)]
    )
    beats = desktop_beats.of_run(database, run)
    if beats:
        lines += ["", "desktop:"]
        lines += [
            f"  {when(beat.at)} {beat.kind}" + (f": {beat.detail}" if beat.detail else "")
            for beat in beats
        ]
    return "\n".join(lines) + "\n"


def _calls(
    database: sqlite3.Connection,
    calls: list[traces.Call],
    tools_run: dict[str, traces.TracedTool],
) -> list[str]:
    lines: list[str] = []
    instructions_seen: dict[str, int] = {}
    items_seen: set[str] = set()
    for number, call in enumerate(calls, start=1):
        body = traces.sent(database, call.id)
        effort = str(body.get("reasoning", {}).get("effort", "?"))
        lines += ["", _call_line(number, call, effort)]
        instructions = body.get("instructions")
        if isinstance(instructions, str):
            if instructions in instructions_seen:
                lines.append(f"  instructions: as call {instructions_seen[instructions]}")
            else:
                instructions_seen[instructions] = number
                lines += ["  instructions:", _indented(instructions)]
        tools = cast(list[dict[str, Any]], body.get("tools") or [])
        if tools:
            lines.append(f"  tools: {', '.join(str(tool.get('name')) for tool in tools)}")
        items: list[Any] = body.get("input", [])
        earlier = sum(json.dumps(item, sort_keys=True) in items_seen for item in items)
        if earlier:
            lines.append(f"  input: {earlier} item(s) sent before, then:")
        for item in items:
            key = json.dumps(item, sort_keys=True)
            if key not in items_seen:
                items_seen.add(key)
                lines.append(_item(item))
        lines += _answer(call, tools_run)
    return lines


def _pressed(tools: list[traces.TracedTool]) -> list[str]:
    if not tools:
        return []
    lines = ["", "carried out on its card's press:"]
    for tool in tools:
        worked = "worked" if tool.ok else "failed"
        lines += [
            f"  {tool.name} {tool.call_id}: decided {when(tool.started_at)}, {worked}"
            f" {when(tool.ended_at)}: {tool.summary}",
            f"    arguments: {json.dumps(tool.arguments, ensure_ascii=False)}",
            f"    result: {tool.output}",
        ]
    return lines


def _call_line(number: int, call: traces.Call, effort: str | None) -> str:
    took = f"{call.ended_at - call.started_at:.1f}s" if call.ended_at else "unfinished"
    if call.first_token_at:
        took += f", first token {call.first_token_at - call.started_at:.1f}s"
    model = call.model if effort is None else f"{call.model} ({effort})"
    usage = call.usage
    sent = usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens
    return (
        f"call {number}  {call.kind or '?'}  {model}  {call.status}  {took}"
        f"  {sent:,} in ({usage.cached_tokens:,} cached) / {usage.output_tokens:,} out"
        f"  ${usage.cost_usd:.4f}  [{when(call.started_at)}]"
    )


def _item(item: dict[str, Any]) -> str:
    match item.get("type"):
        case "reasoning":
            return "  reasoning (encrypted)"
        case "function_call":
            return f"  call {item.get('name')} {item.get('call_id')}: {item.get('arguments')}"
        case "function_call_output":
            return f"  result {item.get('call_id')}:\n{_indented(str(item.get('output')))}"
        case _:
            role = item.get("role", "?")
            label = "developer (Task note)" if role == "developer" else str(role)
            # A Gemini call's contents carry their words and video in `parts`.
            said = item.get("content", item.get("parts"))
            return f"  {label}:\n{_indented(_content(said))}"


def _content(content: Any) -> str:
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for part in cast(list[dict[str, Any]], content or []):
        if part.get("type") == "input_image":
            picture = cast(dict[str, Any], part.get("picture") or {})
            parts.append(
                f"[picture {picture.get('media_type')}, {picture.get('bytes')} bytes,"
                f" {picture.get('fingerprint')}; not kept]"
            )
        elif isinstance(inline := part.get("inline_data"), dict):
            kept = cast(dict[str, Any], inline)
            parts.append(
                f"[{kept.get('media_type')}, {kept.get('bytes')} bytes,"
                f" {kept.get('fingerprint')}; not kept]"
            )
        elif isinstance(linked := part.get("file_data"), dict):
            parts.append(f"[{cast(dict[str, Any], linked).get('file_uri')}]")
        else:
            parts.append(str(part.get("text", "")))
    return "\n".join(parts)


def _answer(call: traces.Call, tools_run: dict[str, traces.TracedTool]) -> list[str]:
    lines: list[str] = []
    if call.error_message:
        lines.append(_failed(call))
    if call.output.reasoning_items:
        lines.append(f"  answered {call.output.reasoning_items} reasoning item(s)")
    if call.output.reasoning:
        lines += ["  thought:", *(_indented(thought) for thought in call.output.reasoning)]
    elif call.output.reasoning_unavailable:
        lines.append("  thought: unavailable (OpenAI refused reasoning summaries)")
    if call.output.text:
        lines += ["  answered:", _indented(call.output.text)]
    for call_id, name, arguments in call.output.tool_calls:
        written = arguments if isinstance(arguments, str) else json.dumps(arguments)
        lines.append(f"  answered call {name} {call_id}: {written}")
        tool = tools_run.get(call_id)
        if tool is not None:
            lines.append(
                f"    ran {tool.ended_at - tool.started_at:.1f}s, {_went(tool)}: {tool.summary}"
            )
    return lines


def _failed(call: traces.Call) -> str:
    return f"  failed ({call.error_status} {call.error_code}): {call.error_message}"


def _went(tool: traces.TracedTool) -> str:
    if tool.failed_in_its_result:
        return "failed in its result"
    return "worked" if tool.ok else "failed"


def _indented(text: str) -> str:
    return "\n".join(f"    {line}" for line in text.splitlines()) or "    (empty)"


def when(at: float) -> str:
    """A moment (Unix seconds) as UTC, to the second."""
    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%d %H:%M:%S")


def _short(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= 80 else f"{flat[:79]}…"
