"""Engine tool handler for `TeammateOutcome`."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from atlas.api.contracts.teammates import TeammateChangedPayload
from atlas.api.live_sessions import LiveSessions
from atlas.harness import frozen_prompt
from atlas.store import teammate_outcomes, teammates
from atlas.store.teammate_outcomes import (
    MetricProposalOptions,
    NewReading,
    Outcome,
    OutcomeTask,
    PlanProposalOptions,
    ReadingEditOptions,
)
from atlas.store.teammates import Teammate
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.teammates import OutcomeTaskInput, TeammateOutcomeParams


@dataclass(frozen=True)
class _ToolCall:
    caller: Teammate
    params: TeammateOutcomeParams
    context: ToolContext
    live_sessions: LiveSessions | None
    now: float


def _resolve_caller(context: ToolContext) -> Teammate | None:
    direct = teammates.find_by_session(context.database, context.session_id)
    if direct is not None:
        return direct
    task = context.run_state.task
    if task is None:
        return None
    row = context.database.execute(
        "SELECT r.teammate_id FROM routine_runs rr "
        "JOIN routines r ON r.id = rr.routine_id "
        "WHERE rr.task_id = ? AND r.deleted = 0 AND r.teammate_id IS NOT NULL LIMIT 1",
        (task.id,),
    ).fetchone()
    if row is None:
        return None
    return teammates.get_teammate(context.database, str(row[0]))


def _parse_timestamp(raw: str | float | None, *, default: float) -> float:
    if raw is None:
        return default
    if isinstance(raw, int | float):
        if not math.isfinite(raw):
            raise ValueError("observed_at must be a finite timestamp.")
        return float(raw)
    cleaned = raw.strip()
    if not cleaned:
        return default
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(
            f"Invalid observed_at timestamp {raw!r}; use ISO-8601 date/datetime or epoch seconds."
        ) from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


def _to_store_tasks(items: list[OutcomeTaskInput]) -> list[OutcomeTask]:
    return [
        OutcomeTask(
            title=item.title,
            expected_effect=item.expected_effect,
            estimated_usd=item.estimated_usd,
            status=item.status,
        )
        for item in items
    ]


def _notify(call: _ToolCall, outcome: Outcome) -> None:
    frozen_prompt.refresh_if_frozen(call.context.database, outcome.session_id)
    if call.live_sessions is not None:
        call.live_sessions.tell_every_client(TeammateChangedPayload(teammate_id=call.caller.id))


def _serialize_outcome(call: _ToolCall, outcome: Outcome) -> dict[str, Any]:
    readings = teammate_outcomes.list_readings(call.context.database, outcome.id)
    spend = teammate_outcomes.spend_for_outcome(call.context.database, outcome, now=call.now)
    return {
        "id": outcome.id,
        "title": outcome.title,
        "goal": outcome.goal,
        "metric_name": outcome.metric_name,
        "unit": outcome.unit,
        "cadence": outcome.cadence,
        "direction": outcome.direction,
        "baseline": outcome.baseline,
        "latest_value": readings[-1].value if readings else None,
        "target": outcome.target,
        "info": outcome.info,
        "status": outcome.status,
        "revision": outcome.revision,
        "budget_period": outcome.budget_period,
        "budget_usd": outcome.budget_usd,
        "spend": {
            "period": spend.period,
            "limit_usd": spend.limit_usd,
            "period_spent_usd": spend.period_spent_usd,
            "total_spent_usd": spend.total_spent_usd,
            "exceeded": spend.exceeded,
        },
        "tasks": [
            {
                "title": task.title,
                "expected_effect": task.expected_effect,
                "estimated_usd": task.estimated_usd,
                "status": task.status,
            }
            for task in outcome.tasks
        ],
        "readings_count": len(readings),
        "readings": [
            {"id": r.id, "observed_at": r.observed_at, "value": r.value, "note": r.note}
            for r in readings[-25:]
        ],
        "pending_approval": (
            {
                "kind": outcome.pending_approval.kind,
                "revision": outcome.pending_approval.revision,
                "target": outcome.pending_approval.target,
                "budget_period": outcome.pending_approval.budget_period,
                "budget_usd": outcome.pending_approval.budget_usd,
            }
            if outcome.pending_approval is not None
            else None
        ),
    }


def _require_active(call: _ToolCall) -> Outcome | str:
    active = teammate_outcomes.get_active(call.context.database, call.caller.id)
    if active is None:
        return tool_error(
            "No active Outcome for this Teammate. Call TeammateOutcome with action='track_metric' "
            "first to propose a metric."
        )
    return active


def _handle_track_metric(call: _ToolCall) -> str:
    metric_name = (call.params.metric_name or "").strip()
    if not metric_name:
        return tool_error("Provide `metric_name` when calling action='track_metric'.")
    created, card = teammate_outcomes.propose_metric(
        call.context.database,
        call.caller.id,
        call.caller.session_id,
        MetricProposalOptions(
            metric_name=metric_name,
            title=call.params.title or "",
            goal=call.params.goal or "",
            unit=call.params.unit or "",
            cadence=call.params.cadence or "daily",
            direction=call.params.direction or "up",
            baseline=call.params.baseline,
        ),
        now=call.now,
    )
    _notify(call, created)
    return json.dumps(
        {
            "outcome": _serialize_outcome(call, created),
            "card_id": card.id,
            "card_kind": card.kind,
            "revision": card.revision,
            "message": (
                "Metric confirmation card emitted. Tell the user concisely via SendToUser "
                "(end_turn: true) and wait for them to click Track before proposing a plan."
            ),
        },
        ensure_ascii=False,
    )


def _handle_propose_plan(call: _ToolCall) -> str:
    active = _require_active(call)
    if isinstance(active, str):
        return active
    store_tasks = _to_store_tasks(call.params.tasks) if call.params.tasks is not None else None
    updated, card = teammate_outcomes.propose_plan(
        call.context.database,
        active.id,
        PlanProposalOptions(
            title=call.params.title,
            goal=call.params.goal,
            target=call.params.target,
            direction=call.params.direction,
            budget_period=call.params.budget_period,
            budget_usd=call.params.budget_usd,
            tasks=store_tasks,
            note=call.params.note or "",
        ),
        now=call.now,
    )
    _notify(call, updated)
    return json.dumps(
        {
            "outcome": _serialize_outcome(call, updated),
            "card_id": card.id,
            "card_kind": card.kind,
            "revision": card.revision,
            "message": (
                f"Emitted {card.kind} approval card (revision {card.revision}). Summarize the "
                "plan, ROI tasks, and estimated USD budget via SendToUser (end_turn: true) and "
                "wait for user approval."
            ),
        },
        ensure_ascii=False,
    )


def _handle_record_readings(call: _ToolCall) -> str:
    active = _require_active(call)
    if isinstance(active, str):
        return active
    if not call.params.readings:
        return tool_error("Provide at least one item in `readings` for action='record_readings'.")
    items = [
        NewReading(
            observed_at=_parse_timestamp(item.observed_at, default=call.now),
            value=item.value,
            note=item.note,
        )
        for item in call.params.readings
    ]
    updated, inserted = teammate_outcomes.record_readings(
        call.context.database, active.id, items, now=call.now
    )
    _notify(call, updated)
    return json.dumps(
        {
            "recorded_count": len(inserted),
            "outcome": _serialize_outcome(call, updated),
            "message": f"Recorded {len(inserted)} reading(s) for “{updated.metric_name}”.",
        },
        ensure_ascii=False,
    )


def _handle_edit_reading(call: _ToolCall) -> str:
    active = _require_active(call)
    if isinstance(active, str):
        return active
    obs = (
        _parse_timestamp(call.params.observed_at, default=call.now)
        if call.params.observed_at is not None
        else None
    )
    updated = teammate_outcomes.edit_reading(
        call.context.database,
        active.id,
        ReadingEditOptions(
            reading_id=call.params.reading_id,
            observed_at=obs,
            value=call.params.value,
            note=call.params.note,
            delete=call.params.delete,
        ),
        now=call.now,
    )
    _notify(call, updated)
    verb = "Deleted" if call.params.delete else "Updated"
    return json.dumps(
        {
            "outcome": _serialize_outcome(call, updated),
            "message": f"{verb} reading on Outcome “{updated.title}”.",
        },
        ensure_ascii=False,
    )


def _handle_set_tasks(call: _ToolCall) -> str:
    active = _require_active(call)
    if isinstance(active, str):
        return active
    if call.params.tasks is None:
        return tool_error("Provide `tasks` when calling action='set_tasks'.")
    updated = teammate_outcomes.set_tasks(
        call.context.database, active.id, _to_store_tasks(call.params.tasks), now=call.now
    )
    _notify(call, updated)
    return json.dumps(
        {
            "outcome": _serialize_outcome(call, updated),
            "message": f"Updated {len(updated.tasks)} ROI task(s) on Outcome “{updated.title}”.",
        },
        ensure_ascii=False,
    )


def _handle_get(call: _ToolCall) -> str:
    teammate_outcomes.check_budget_pause(call.context.database, call.caller.id, now=call.now)
    active = teammate_outcomes.get_active(call.context.database, call.caller.id)
    closed = [
        item
        for item in teammate_outcomes.list_outcomes(
            call.context.database, teammate_id=call.caller.id, include_closed=True
        )
        if active is None or item.id != active.id
    ]
    return json.dumps(
        {
            "outcome": _serialize_outcome(call, active) if active is not None else None,
            "recent_closed_count": len(closed),
        },
        ensure_ascii=False,
    )


def _handle_propose_complete(call: _ToolCall) -> str:
    active = _require_active(call)
    if isinstance(active, str):
        return active
    updated, card = teammate_outcomes.propose_complete(
        call.context.database, active.id, note=call.params.note or "", now=call.now
    )
    _notify(call, updated)
    return json.dumps(
        {
            "outcome": _serialize_outcome(call, updated),
            "card_id": card.id,
            "card_kind": card.kind,
            "revision": card.revision,
            "message": (
                "Emitted completion confirmation card. Report the final metric result and spend "
                "via SendToUser (end_turn: true) for the user to confirm completion."
            ),
        },
        ensure_ascii=False,
    )


def _handle_stop(call: _ToolCall) -> str:
    active = _require_active(call)
    if isinstance(active, str):
        return active
    result = teammate_outcomes.propose_stop(
        call.context.database, active.id, note=call.params.note or "", now=call.now
    )
    _notify(call, result.outcome)
    payload: dict[str, Any] = {
        "outcome": _serialize_outcome(call, result.outcome),
        "immediate": result.immediate,
    }
    if result.card is not None:
        payload["card_id"] = result.card.id
        payload["card_kind"] = result.card.kind
        payload["revision"] = result.card.revision
        payload["message"] = (
            "Emitted stop confirmation card. Inform the user via SendToUser (end_turn: true) "
            "so they can confirm stopping this Outcome."
        )
    else:
        payload["message"] = f"Stopped Outcome “{result.outcome.title}”."
    return json.dumps(payload, ensure_ascii=False)


def _handle_set_info(call: _ToolCall) -> str:
    active = _require_active(call)
    if isinstance(active, str):
        return active
    if call.params.info is None:
        return tool_error("Provide `info` when calling action='set_info'.")
    updated = teammate_outcomes.set_info(
        call.context.database, active.id, call.params.info, now=call.now
    )
    _notify(call, updated)
    return json.dumps(
        {
            "outcome": _serialize_outcome(call, updated),
            "message": f"Updated tooltip note on Outcome “{updated.title}”.",
        },
        ensure_ascii=False,
    )


_HANDLERS: dict[str, Callable[[_ToolCall], str]] = {
    "track_metric": _handle_track_metric,
    "propose_plan": _handle_propose_plan,
    "record_readings": _handle_record_readings,
    "edit_reading": _handle_edit_reading,
    "set_tasks": _handle_set_tasks,
    "get": _handle_get,
    "propose_complete": _handle_propose_complete,
    "stop": _handle_stop,
    "set_info": _handle_set_info,
}


def invoke(
    args: JsonObject,
    context: ToolContext,
    *,
    live_sessions: LiveSessions | None = None,
) -> str:
    """Dispatch one `TeammateOutcome` tool action from `teammate_tools`."""
    caller = _resolve_caller(context)
    if caller is None:
        return tool_error(
            "TeammateOutcome can only be called from a Teammate session or a Teammate's routine."
        )
    try:
        params = TeammateOutcomeParams.model_validate(args)
    except ValidationError as error:
        return tool_error(str(error))

    handler = _HANDLERS.get(params.action)
    if handler is None:
        return tool_error(f"Unsupported TeammateOutcome action: {params.action!r}.")
    call = _ToolCall(
        caller=caller,
        params=params,
        context=context,
        live_sessions=live_sessions,
        now=context.clock().timestamp(),
    )
    try:
        return handler(call)
    except (LookupError, ValueError) as error:
        return tool_error(str(error))
