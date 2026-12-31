"""Data shapes, validation, row mapping, and JSON codecs for Teammate Outcomes."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

type OutcomeCadence = Literal["hourly", "daily", "weekly"]
type OutcomeDirection = Literal["up", "down"]
type OutcomeStatus = Literal[
    "proposed",
    "scoping",
    "awaiting_approval",
    "running",
    "paused_budget",
    "completed",
    "stopped",
]
type OutcomeBudgetPeriod = Literal["none", "lifetime", "monthly"]
type OutcomeTaskStatus = Literal["todo", "working", "done"]
type OutcomeCardKind = Literal["metric", "plan", "change", "budget", "complete", "stop"]
type OutcomeCardState = Literal["pending", "approved", "declined", "superseded"]
type MetricAnswer = Literal["track", "dismiss"]
type MetricAnswerStatus = Literal["approved", "declined", "already_resolved"]
type PlanDecision = Literal["approve", "decline"]
type PlanDecisionStatus = Literal["approved", "declined", "superseded"]
type EndMode = Literal["complete", "stop"]

ACTIVE_STATUSES: tuple[OutcomeStatus, ...] = (
    "proposed",
    "scoping",
    "awaiting_approval",
    "running",
    "paused_budget",
)
TERMINAL_STATUSES: frozenset[OutcomeStatus] = frozenset({"completed", "stopped"})
MAX_INFO_CHARS = 100


@dataclass(frozen=True)
class OutcomeReading:
    """One timestamped measurement on an Outcome."""

    id: str
    outcome_id: str
    observed_at: float
    value: float
    note: str
    created_at: float
    deleted: bool = False


@dataclass(frozen=True)
class NewReading:
    """Input reading for appending or backfilling measurements."""

    observed_at: float
    value: float
    note: str = ""


@dataclass(frozen=True)
class OutcomeTask:
    """One ROI-ordered work area on an Outcome."""

    title: str
    expected_effect: str = ""
    estimated_usd: float | None = None
    status: OutcomeTaskStatus = "todo"


@dataclass(frozen=True)
class OutcomePrevious:
    """Snapshot of the previously approved fields before a pending revision."""

    title: str
    goal: str
    target: float | None
    direction: OutcomeDirection
    budget_period: OutcomeBudgetPeriod
    budget_usd: float | None


@dataclass(frozen=True)
class PendingProposal:
    """A pending plan, change, budget, completion, or stop proposal waiting on user approval."""

    kind: OutcomeCardKind
    revision: int
    title: str
    goal: str
    target: float | None
    direction: OutcomeDirection
    budget_period: OutcomeBudgetPeriod
    budget_usd: float | None
    tasks: tuple[OutcomeTask, ...]
    note: str
    previous: OutcomePrevious | None = None


@dataclass(frozen=True)
class OutcomeSpend:
    """Full-tree spend accrued for an Outcome and whether its budget cap is exceeded."""

    period: OutcomeBudgetPeriod
    limit_usd: float | None
    period_spent_usd: float
    total_spent_usd: float
    exceeded: bool


@dataclass(frozen=True)
class Outcome:
    """One Teammate Outcome record."""

    id: str
    teammate_id: str
    session_id: str
    title: str
    goal: str
    metric_name: str
    unit: str
    cadence: OutcomeCadence
    direction: OutcomeDirection
    baseline: float | None
    target: float | None
    info: str
    status: OutcomeStatus
    revision: int
    budget_period: OutcomeBudgetPeriod
    budget_usd: float | None
    tasks: tuple[OutcomeTask, ...]
    pending_approval: PendingProposal | None
    report_routine_id: str | None
    started_at: float | None
    completed_at: float | None
    created_at: float
    updated_at: float
    deleted: bool = False


@dataclass(frozen=True)
class OutcomeCard:
    """One versioned inline approval/decision card emitted into a Teammate session."""

    id: str
    outcome_id: str
    teammate_id: str
    session_id: str
    kind: OutcomeCardKind
    revision: int
    state: OutcomeCardState
    snapshot: dict[str, Any]
    created_at: float
    resolved_at: float | None = None


@dataclass(frozen=True)
class OutcomeSummary:
    """Compact summary of a Teammate's active Outcome for roster views."""

    outcome: Outcome
    latest_value: float | None
    spend: OutcomeSpend


@dataclass(frozen=True)
class MetricProposalOptions:
    """Parameters for proposing a new Outcome metric."""

    metric_name: str
    title: str = ""
    goal: str = ""
    unit: str = ""
    cadence: OutcomeCadence = "daily"
    direction: OutcomeDirection = "up"
    baseline: float | None = None


@dataclass(frozen=True)
class ReadingEditOptions:
    """Parameters for editing or soft-deleting an existing reading."""

    reading_id: str | None = None
    observed_at: float | None = None
    value: float | None = None
    note: str | None = None
    delete: bool = False


@dataclass(frozen=True)
class PlanProposalOptions:
    """Parameters for proposing an Outcome plan or change for user approval."""

    title: str | None = None
    goal: str | None = None
    target: float | None = None
    direction: OutcomeDirection | None = None
    budget_period: OutcomeBudgetPeriod | None = None
    budget_usd: float | None = None
    tasks: Sequence[OutcomeTask] | None = None
    kind: OutcomeCardKind | None = None
    note: str = ""


@dataclass(frozen=True)
class PlanDecisionOptions:
    """Parameters for approving or declining a versioned Outcome proposal."""

    revision: int
    decision: PlanDecision
    budget_period: OutcomeBudgetPeriod | None = None
    budget_usd: float | None = None


@dataclass(frozen=True)
class BudgetUpdateOptions:
    """Parameters for directly updating an Outcome's budget cap."""

    budget_period: OutcomeBudgetPeriod
    budget_usd: float | None = None


@dataclass(frozen=True)
class MetricAnswerOutcome:
    """Result of answering a metric-tracking proposal card."""

    status: MetricAnswerStatus
    outcome: Outcome


@dataclass(frozen=True)
class PlanDecisionOutcome:
    """Result of deciding a versioned plan, change, budget, complete, or stop card."""

    status: PlanDecisionStatus
    outcome: Outcome


@dataclass(frozen=True)
class StopProposalOutcome:
    """Result of proposing to stop an Outcome (immediate when not started, else card)."""

    outcome: Outcome
    immediate: bool
    card: OutcomeCard | None = None


@dataclass(frozen=True)
class BudgetUpdateOutcome:
    """Result of directly updating an Outcome's budget cap."""

    outcome: Outcome
    resumed: bool


def clean_text(value: str) -> str:
    return " ".join(value.split())


def check_finite(value: float | None, label: str, *, allow_negative: bool = True) -> float | None:
    if value is None:
        return None
    if not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number.")
    if not allow_negative and value < 0:
        raise ValueError(f"{label} must be non-negative.")
    return float(value)


def normalize_budget(
    period: OutcomeBudgetPeriod, budget_usd: float | None
) -> tuple[OutcomeBudgetPeriod, float | None]:
    if period == "none":
        return "none", None
    checked = check_finite(budget_usd, "budget_usd", allow_negative=False)
    if checked is None or checked <= 0:
        raise ValueError(f"budget_usd must be positive when budget_period is {period!r}.")
    return period, round(checked, 4)


def normalize_tasks(items: Sequence[OutcomeTask]) -> tuple[OutcomeTask, ...]:
    cleaned: list[OutcomeTask] = []
    for item in items:
        title = clean_text(item.title)
        if not title:
            raise ValueError("Each Outcome task needs a non-empty title.")
        est = check_finite(item.estimated_usd, "estimated_usd", allow_negative=False)
        cleaned.append(
            OutcomeTask(
                title=title,
                expected_effect=item.expected_effect.strip(),
                estimated_usd=round(est, 4) if est is not None else None,
                status=item.status,
            )
        )
    return tuple(cleaned)


def task_to_dict(task: OutcomeTask) -> dict[str, Any]:
    return {
        "title": task.title,
        "expected_effect": task.expected_effect,
        "estimated_usd": task.estimated_usd,
        "status": task.status,
    }


def _task_from_dict(raw: dict[str, Any]) -> OutcomeTask:
    status_raw = str(raw.get("status") or "todo")
    status: OutcomeTaskStatus = status_raw if status_raw in ("todo", "working", "done") else "todo"
    est_raw = raw.get("estimated_usd")
    return OutcomeTask(
        title=str(raw.get("title") or ""),
        expected_effect=str(raw.get("expected_effect") or ""),
        estimated_usd=float(est_raw) if isinstance(est_raw, int | float) else None,
        status=status,
    )


def _previous_to_dict(previous: OutcomePrevious) -> dict[str, Any]:
    return {
        "title": previous.title,
        "goal": previous.goal,
        "target": previous.target,
        "direction": previous.direction,
        "budget_period": previous.budget_period,
        "budget_usd": previous.budget_usd,
    }


def _previous_from_dict(raw: Any) -> OutcomePrevious | None:
    if not isinstance(raw, dict):
        return None
    entry = cast(dict[str, Any], raw)
    target_raw = entry.get("target")
    budget_raw = entry.get("budget_usd")
    return OutcomePrevious(
        title=str(entry.get("title") or ""),
        goal=str(entry.get("goal") or ""),
        target=float(target_raw) if isinstance(target_raw, int | float) else None,
        direction=cast(OutcomeDirection, str(entry.get("direction") or "up")),
        budget_period=cast(OutcomeBudgetPeriod, str(entry.get("budget_period") or "none")),
        budget_usd=float(budget_raw) if isinstance(budget_raw, int | float) else None,
    )


def proposal_to_json(proposal: PendingProposal) -> str:
    payload: dict[str, Any] = {
        "kind": proposal.kind,
        "revision": proposal.revision,
        "title": proposal.title,
        "goal": proposal.goal,
        "target": proposal.target,
        "direction": proposal.direction,
        "budget_period": proposal.budget_period,
        "budget_usd": proposal.budget_usd,
        "tasks": [task_to_dict(task) for task in proposal.tasks],
        "note": proposal.note,
        "previous": _previous_to_dict(proposal.previous) if proposal.previous else None,
    }
    return json.dumps(payload, ensure_ascii=False)


def _proposal_from_json(raw: str | None) -> PendingProposal | None:
    if not raw:
        return None
    try:
        parsed_any = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed_any, dict):
        return None
    parsed = cast(dict[str, Any], parsed_any)
    tasks_raw = parsed.get("tasks")
    parsed_tasks = (
        tuple(
            _task_from_dict(cast(dict[str, Any], item))
            for item in cast(list[Any], tasks_raw)
            if isinstance(item, dict)
        )
        if isinstance(tasks_raw, list)
        else ()
    )
    target_raw = parsed.get("target")
    budget_raw = parsed.get("budget_usd")
    return PendingProposal(
        kind=cast(OutcomeCardKind, str(parsed.get("kind") or "plan")),
        revision=int(parsed.get("revision") or 1),
        title=str(parsed.get("title") or ""),
        goal=str(parsed.get("goal") or ""),
        target=float(target_raw) if isinstance(target_raw, int | float) else None,
        direction=cast(OutcomeDirection, str(parsed.get("direction") or "up")),
        budget_period=cast(OutcomeBudgetPeriod, str(parsed.get("budget_period") or "none")),
        budget_usd=float(budget_raw) if isinstance(budget_raw, int | float) else None,
        tasks=parsed_tasks,
        note=str(parsed.get("note") or ""),
        previous=_previous_from_dict(parsed.get("previous")),
    )


def outcome_from_row(row: tuple[Any, ...]) -> Outcome:
    try:
        tasks_list = json.loads(str(row[16] or "[]"))
    except json.JSONDecodeError:
        tasks_list = []
    parsed_tasks = (
        tuple(
            _task_from_dict(cast(dict[str, Any], item))
            for item in cast(list[Any], tasks_list)
            if isinstance(item, dict)
        )
        if isinstance(tasks_list, list)
        else ()
    )
    return Outcome(
        id=str(row[0]),
        teammate_id=str(row[1]),
        session_id=str(row[2]),
        title=str(row[3]),
        goal=str(row[4]),
        metric_name=str(row[5]),
        unit=str(row[6]),
        cadence=cast(OutcomeCadence, str(row[7])),
        direction=cast(OutcomeDirection, str(row[8])),
        baseline=float(row[9]) if row[9] is not None else None,
        target=float(row[10]) if row[10] is not None else None,
        info=str(row[11]),
        status=cast(OutcomeStatus, str(row[12])),
        revision=int(row[13]),
        budget_period=cast(OutcomeBudgetPeriod, str(row[14])),
        budget_usd=float(row[15]) if row[15] is not None else None,
        tasks=parsed_tasks,
        pending_approval=_proposal_from_json(str(row[17]) if row[17] is not None else None),
        report_routine_id=str(row[18]) if row[18] is not None else None,
        started_at=float(row[19]) if row[19] is not None else None,
        completed_at=float(row[20]) if row[20] is not None else None,
        created_at=float(row[21]),
        updated_at=float(row[22]),
        deleted=bool(row[23]),
    )


def reading_from_row(row: tuple[Any, ...]) -> OutcomeReading:
    return OutcomeReading(
        id=str(row[0]),
        outcome_id=str(row[1]),
        observed_at=float(row[2]),
        value=float(row[3]),
        note=str(row[4]),
        created_at=float(row[5]),
        deleted=bool(row[6]),
    )


def card_from_row(row: tuple[Any, ...]) -> OutcomeCard:
    try:
        parsed = json.loads(str(row[7]))
    except json.JSONDecodeError:
        parsed = {}
    snapshot: dict[str, Any] = cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}
    return OutcomeCard(
        id=str(row[0]),
        outcome_id=str(row[1]),
        teammate_id=str(row[2]),
        session_id=str(row[3]),
        kind=cast(OutcomeCardKind, str(row[4])),
        revision=int(row[5]),
        state=cast(OutcomeCardState, str(row[6])),
        snapshot=snapshot,
        created_at=float(row[8]),
        resolved_at=float(row[9]) if row[9] is not None else None,
    )


def card_snapshot(outcome: Outcome, proposal: PendingProposal | None) -> dict[str, Any]:
    if proposal is None:
        return {
            "title": outcome.title,
            "goal": outcome.goal,
            "metric_name": outcome.metric_name,
            "unit": outcome.unit,
            "cadence": outcome.cadence,
            "direction": outcome.direction,
            "baseline": outcome.baseline,
            "target": outcome.target,
            "budget_period": outcome.budget_period,
            "budget_usd": outcome.budget_usd,
            "tasks": [task_to_dict(task) for task in outcome.tasks],
            "note": "",
            "previous": None,
        }
    return {
        "title": proposal.title,
        "goal": proposal.goal,
        "metric_name": outcome.metric_name,
        "unit": outcome.unit,
        "cadence": outcome.cadence,
        "direction": proposal.direction,
        "baseline": outcome.baseline,
        "target": proposal.target,
        "budget_period": proposal.budget_period,
        "budget_usd": proposal.budget_usd,
        "tasks": [task_to_dict(task) for task in proposal.tasks],
        "note": proposal.note,
        "previous": _previous_to_dict(proposal.previous) if proposal.previous else None,
    }
