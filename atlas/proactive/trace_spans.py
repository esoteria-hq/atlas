"""A Trace as the OpenTelemetry spans Langfuse v4 reads (its `langfuse.*` attributes, mapped here
alone, since the GenAI conventions are not stable): one trace per run, named for the rep's profile
and session, a generation per model call and a tool span per tool call; a job run's model calls as
a trace of their own; a coding job's model calls as one trace, sent a few calls at a time, and
every other side call as a trace of its own.

A run's Langfuse trace id is its own id, so it can be found, marked and deleted by it. Every span
carries the rep and session, which v4 no longer copies down from the root.
"""

import hashlib
import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

from atlas.store import (
    coding_jobs,
    next_checks,
    observations,
    open_item_checks,
    rounds,
    runs,
    tasks,
    trace_texts,
    traces,
)
from atlas.store.sessions import user_message
from atlas.store.usage import Usage

type Json = dict[str, Any]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Labels:
    """What every span of a copy says about where it came from: its environment (`production`,
    `development`, `rerun`, …) and the Atlas release that ran it."""

    environment: str
    release: str

    def attributes(self) -> dict[str, str]:
        return {"langfuse.environment": self.environment, "langfuse.release": self.release}


_ERROR = 2


def run_spans(database: sqlite3.Connection, run: runs.Run, *, profile: str, labels: Labels) -> Json:
    """The run's Trace as one OTLP JSON export."""
    start = runs.start_of(database, run.id)
    asked = (
        user_message(database, run.session_id, start.message_id)
        if start and start.message_id is not None
        else None
    )
    calls = traces.calls(database, run.id)
    own = [call for call in calls if call.kind == "run"]
    shared = _shared(database, run, profile=profile, labels=labels)
    root = run.id[:16]
    failed = run.ending in ("failed", "crashed")
    spans = [
        span(
            run.id,
            root,
            None,
            f"{run.trigger} run",
            run.started_at,
            run.ended_at or run.started_at,
            shared
            | {
                "langfuse.observation.type": "agent",
                "langfuse.observation.input": json.dumps(
                    trace_texts.scrubbed(asked.content) if asked else None
                ),
                "langfuse.observation.output": json.dumps(own[-1].output.text if own else None),
            },
            error=run.detail if failed else None,
        )
    ]
    spans += [_generation(database, run.id, root, call, shared) for call in calls]
    # A card's press never goes with its run: the worker sends it alone once it is final
    # (`trace_outbox.queue_card_presses`), so a press is never sent twice.
    spans += [
        _tool(run.id, root, tool, shared)
        for tool in traces.tool_calls(database, run.id)
        if not tool.call_id.startswith(traces.CARD_PRESS)
    ]
    return export(spans)


def tool_spans(
    database: sqlite3.Connection,
    run: runs.Run,
    tool: traces.TracedTool,
    *,
    profile: str,
    labels: Labels,
) -> Json:
    """A card's press kept in the run's Trace, alone as an OTLP JSON export into the run's trace,
    under its root, carrying what every span of the run does: Langfuse files a span sent again as
    a second copy, so the run is never sent twice and the press never goes with it."""
    shared = _shared(database, run, profile=profile, labels=labels)
    return export([_tool(run.id, run.id[:16], tool, shared)])


def _shared(database: sqlite3.Connection, run: runs.Run, *, profile: str, labels: Labels) -> Json:
    """What every span of the run's trace carries: where it came from, the user and session, the
    trace's name, tags and the run's facts."""
    change = observations.started_by(database, run.task_id) if run.task_id else None
    round_of = rounds.of_task(database, run.task_id) if run.task_id else None
    check = (
        open_item_checks.of_routine(database, run.routine_id)
        if run.routine_id
        else next_checks.set_by(database, run.task_id)
        if run.task_id
        else None
    )
    set_by = rounds.of_task(database, check[1]) if check and check[1] else None
    return {
        **labels.attributes(),
        "langfuse.user.id": profile,
        "langfuse.session.id": run.session_id,
        "langfuse.trace.name": f"{run.trigger} run",
        "langfuse.trace.tags": [
            run.trigger,
            run.ending or "running",
            *([run.outcome] if run.outcome else []),
        ],
        **{
            f"langfuse.trace.metadata.{name}": value
            for name, value in {
                "run_id": run.id,
                "ending": run.ending,
                "detail": run.detail,
                "toolset": run.toolset,
                "surface": run.surface,
                "prompt_version": run.prompt_version,
                "model": run.model,
                "parent_run_id": run.parent_run_id,
                "routine_id": run.routine_id,
                "occurrence": run.occurrence,
                "outcome": run.outcome,
                "outcome_reason": run.outcome_reason,
                "source": change[0] if change else None,
                "connection_id": change[1] if change else None,
                "item": change[2] if change else None,
                "round_slot": round_of.occurrence if round_of else None,
                "open_item": check[0] if check else None,
                "set_by_round": set_by.occurrence if set_by else None,
            }.items()
            if value is not None
        },
    }


def job_spans(
    database: sqlite3.Connection, job: traces.JobWithCalls, *, profile: str, labels: Labels
) -> Json:
    """A job run's model calls as one OTLP JSON export, a trace of their own."""
    trace_id = traces.job_trace_id(profile, job.job_run_id)
    root = trace_id[:16]
    calls = traces.job_calls(database, job.job_run_id)
    shared = {
        **labels.attributes(),
        "langfuse.user.id": profile,
        "langfuse.trace.name": f"job {job.job_id}",
        "langfuse.trace.tags": ["job", job.job_id],
        "langfuse.trace.metadata.job_run_id": str(job.job_run_id),
    }
    ended = max((call.ended_at or call.started_at for call in calls), default=job.started_at)
    spans = [
        span(
            trace_id,
            root,
            None,
            f"job {job.job_id}",
            job.started_at,
            ended,
            shared | {"langfuse.observation.type": "span"},
        )
    ]
    spans += [_generation(database, trace_id, root, call, shared) for call in calls]
    return export(spans)


def side_trace_id(profile: str, call_id: str) -> str:
    """The Langfuse trace a side call outside any run, job or coding job is copied as."""
    return hashlib.sha256(f"side:{profile}:{call_id}".encode()).hexdigest()[:32]


def coding_job_spans(
    database: sqlite3.Connection,
    coding_job_id: str,
    calls: list[traces.Call],
    *,
    with_root: bool,
    profile: str,
    labels: Labels,
) -> Json:
    """`calls`, of a coding job, as one OTLP JSON export into the coding job's trace, with its
    root span when `with_root` (the first export only: Langfuse files a span sent again as a
    second copy, never replacing it). The trace is named for the coding job, its user the
    profile, its session the launching chat's, its metadata the job and the task and run that
    launched it."""
    trace_id = traces.coding_job_trace_id(profile, coding_job_id)
    root = trace_id[:16]
    job = coding_jobs.find(database, coding_job_id)
    task = tasks.find(database, job.task_id) if job else None
    launched_by = (
        _launching_run(database, task.session_id, job.tool_call_id) if job and task else None
    )
    name = f"coding job: {trace_texts.scrubbed(job.title)}" if job else "coding job"
    shared = {
        **labels.attributes(),
        "langfuse.user.id": profile,
        **({"langfuse.session.id": task.session_id} if task else {}),
        "langfuse.trace.name": name,
        "langfuse.trace.tags": ["coding_job", *([job.agent] if job else [])],
        **{
            f"langfuse.trace.metadata.{key}": value
            for key, value in {
                "coding_job_id": coding_job_id,
                "task_id": job.task_id if job else None,
                "launched_by_run_id": launched_by,
                "agent": job.agent if job else None,
                "repo": job.repo if job else None,
            }.items()
            if value is not None
        },
    }
    spans = [_generation(database, trace_id, root, call, shared) for call in calls]
    if with_root and calls:
        # The root span goes once, with the first export, so its end is that export's last call:
        # a later batch's calls end after it. Sending it again to stretch it would file it twice.
        ended = max(call.ended_at or call.started_at for call in calls)
        opened = shared | {"langfuse.observation.type": "span"}
        spans.insert(0, span(trace_id, root, None, name, calls[0].started_at, ended, opened))
    return export(spans)


def side_spans(
    database: sqlite3.Connection, call: traces.Call, *, profile: str, labels: Labels
) -> Json:
    """A side call outside any run, job or coding job as one OTLP JSON export, a trace of its
    own named for its kind (what its caller recorded its usage as)."""
    trace_id = side_trace_id(profile, call.id)
    root = trace_id[:16]
    name = call.kind or "side call"
    shared = {
        **labels.attributes(),
        "langfuse.user.id": profile,
        "langfuse.trace.name": name,
        "langfuse.trace.tags": ["side", name],
        "langfuse.trace.metadata.call_id": call.id,
    }
    opened = shared | {"langfuse.observation.type": "span"}
    ended = call.ended_at or call.started_at
    return export(
        [
            span(trace_id, root, None, name, call.started_at, ended, opened),
            _generation(database, trace_id, root, call, shared),
        ]
    )


def _launching_run(database: sqlite3.Connection, session_id: str, tool_call_id: str) -> str | None:
    """The run of the chat whose tool call launched the coding job."""
    row = database.execute(
        "SELECT trace_tool_calls.run_id FROM trace_tool_calls JOIN runs"
        " ON runs.id = trace_tool_calls.run_id WHERE runs.session_id = ?"
        " AND trace_tool_calls.call_id = ? LIMIT 1",
        (session_id, tool_call_id),
    ).fetchone()
    return row[0] if row else None


def _generation(
    database: sqlite3.Connection, trace_id: str, root: str, call: traces.Call, shared: Json
) -> Json:
    body = traces.sent(database, call.id)
    usage = call.usage
    attributes = shared | {
        "langfuse.observation.type": "generation",
        "langfuse.observation.model.name": call.model,
        "langfuse.observation.model.parameters": json.dumps(
            {
                "reasoning_effort": body.get("reasoning", {}).get("effort"),
                "max_output_tokens": body.get("max_output_tokens")
                or body.get("generationConfig", {}).get("maxOutputTokens"),
            }
        ),
        "langfuse.observation.input": json.dumps(
            {
                "instructions": body.get("instructions"),
                "input": body.get("input", []),
                "tools": [tool.get("name") for tool in cast(list[Json], body.get("tools") or [])],
            },
            ensure_ascii=False,
        ),
        "langfuse.observation.output": json.dumps(
            {
                "text": call.output.text,
                "tool_calls": [
                    {"call_id": call_id, "name": name, "arguments": arguments}
                    for call_id, name, arguments in call.output.tool_calls
                ],
                "reasoning": call.output.reasoning,
                **({"reasoning_unavailable": True} if call.output.reasoning_unavailable else {}),
            },
            ensure_ascii=False,
        ),
        "langfuse.observation.usage_details": json.dumps(_usage_buckets(usage)),
        "langfuse.observation.cost_details": json.dumps({"total": usage.cost_usd}),
        "langfuse.observation.metadata.status": call.status,
    }
    if call.first_token_at is not None:
        attributes["langfuse.observation.completion_start_time"] = _iso(call.first_token_at)
    failure = None
    if call.status == "failed":
        failure = f"{call.error_status} {call.error_code}: {call.error_message}"
    return span(
        trace_id,
        call.id[:16],
        root,
        call.kind or "model call",
        call.started_at,
        call.ended_at or call.started_at,
        attributes,
        error=failure,
    )


def _usage_buckets(usage: Usage) -> dict[str, int]:
    """Each kind of token in one bucket, as Langfuse adds them up: output without the reasoning
    tokens it holds, which get their own; a kind the call didn't use is left out. A call recorded
    with more reasoning than output broke `Usage`'s rule (a provider counting them apart): its
    answer bucket goes as zero, never negative, and a WARNING says so each time it is built."""
    answer = usage.output_tokens - usage.reasoning_tokens
    if answer < 0:
        logger.warning(
            "A call recorded %d output tokens but %d reasoning tokens among them; its answer"
            " tokens go to Langfuse as 0",
            usage.output_tokens,
            usage.reasoning_tokens,
        )
    buckets = {
        "input": usage.input_tokens,
        "input_cached_tokens": usage.cached_tokens,
        "input_cache_write_tokens": usage.cache_write_tokens,
        "output": max(answer, 0),
        "output_reasoning_tokens": usage.reasoning_tokens,
    }
    return {kind: count for kind, count in buckets.items() if count}


def _tool(trace_id: str, root: str, tool: traces.TracedTool, shared: Json) -> Json:
    span_id = hashlib.sha256(f"{trace_id}:{tool.call_id}".encode()).hexdigest()[:16]
    attributes = shared | {
        "langfuse.observation.type": "tool",
        "langfuse.observation.input": json.dumps(tool.arguments, ensure_ascii=False),
        "langfuse.observation.output": json.dumps(tool.output, ensure_ascii=False),
        "langfuse.observation.metadata.summary": tool.summary,
        "langfuse.observation.metadata.call_id": tool.call_id,
    }
    if not tool.ok or tool.failed_in_its_result:
        attributes["langfuse.observation.level"] = "WARNING"
        attributes["langfuse.observation.status_message"] = (
            "Its result says it failed" if tool.ok else tool.summary
        )
    return span(trace_id, span_id, root, tool.name, tool.started_at, tool.ended_at, attributes)


def span(
    trace_id: str,
    span_id: str,
    parent: str | None,
    name: str,
    started: float,
    ended: float,
    attributes: Json,
    *,
    error: str | None = None,
) -> Json:
    """One OTLP span (ids lowercase hex: a 32-character trace, a 16-character span), its time in
    Unix seconds; an `error` marks it failed, with Langfuse's level and message."""
    if error is not None:
        attributes = attributes | {
            "langfuse.observation.level": "ERROR",
            "langfuse.observation.status_message": error,
        }
    span: Json = {
        "traceId": trace_id,
        "spanId": span_id,
        "name": name,
        "kind": 1,
        "startTimeUnixNano": str(int(started * 1e9)),
        "endTimeUnixNano": str(int(ended * 1e9)),
        "attributes": [_attribute(key, value) for key, value in attributes.items()],
    }
    if parent is not None:
        span["parentSpanId"] = parent
    if error is not None:
        span["status"] = {"code": _ERROR, "message": error}
    return span


def _attribute(key: str, value: Any) -> Json:
    if isinstance(value, list):
        values = [{"stringValue": str(each)} for each in cast(list[Any], value)]
        return {"key": key, "value": {"arrayValue": {"values": values}}}
    return {"key": key, "value": {"stringValue": str(value)}}


def export(spans: list[Json], *, scope: str = "atlas.traces") -> Json:
    """Spans as one OTLP JSON export from Atlas."""
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [{"key": "service.name", "value": {"stringValue": "atlas"}}]
                },
                "scopeSpans": [{"scope": {"name": scope}, "spans": spans}],
            }
        ]
    }


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat()
