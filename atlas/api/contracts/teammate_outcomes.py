"""Teammate Outcomes over the WebSocket: measurable goals, readings, ROI tasks, versioned
approval cards, spend tracking, and budget caps."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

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
type OutcomeMetricAnswer = Literal["track", "dismiss"]
type OutcomeMetricAnswerResult = Literal["approved", "declined", "already_resolved"]
type OutcomePlanDecision = Literal["approve", "decline"]
type OutcomePlanDecisionResult = Literal["approved", "declined", "superseded"]
type OutcomeEndMode = Literal["complete", "stop"]


class TeammateOutcomeReadingView(BaseModel):
    """One dated measurement point on a Teammate Outcome."""

    model_config = ConfigDict(extra="forbid")

    id: str
    observed_at: float
    value: float
    note: str = ""


class TeammateOutcomeTaskView(BaseModel):
    """One ROI-ordered work area on a Teammate Outcome."""

    model_config = ConfigDict(extra="forbid")

    title: str
    expected_effect: str = ""
    estimated_usd: float | None = None
    status: OutcomeTaskStatus = "todo"


class TeammateOutcomeSpendView(BaseModel):
    """Full-tree USD spend accrued for a Teammate Outcome and its budget status."""

    model_config = ConfigDict(extra="forbid")

    period: OutcomeBudgetPeriod
    limit_usd: float | None = None
    period_spent_usd: float
    total_spent_usd: float
    exceeded: bool = False


class TeammateOutcomePreviousView(BaseModel):
    """Previously approved Outcome fields shown as a diff on change or budget cards."""

    model_config = ConfigDict(extra="forbid")

    title: str
    goal: str
    target: float | None = None
    direction: OutcomeDirection
    budget_period: OutcomeBudgetPeriod
    budget_usd: float | None = None


class TeammateOutcomePendingProposalView(BaseModel):
    """Versioned proposal currently waiting for user approval on an Outcome."""

    model_config = ConfigDict(extra="forbid")

    kind: OutcomeCardKind
    revision: int
    title: str
    goal: str
    target: float | None = None
    direction: OutcomeDirection
    budget_period: OutcomeBudgetPeriod
    budget_usd: float | None = None
    tasks: list[TeammateOutcomeTaskView] = Field(default_factory=list[TeammateOutcomeTaskView])
    note: str = ""
    previous: TeammateOutcomePreviousView | None = None


class TeammateOutcomeSummary(BaseModel):
    """Compact active Outcome summary attached to a Teammate roster entry."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    metric_name: str
    unit: str
    direction: OutcomeDirection
    status: OutcomeStatus
    baseline: float | None = None
    latest_value: float | None = None
    target: float | None = None
    spend: TeammateOutcomeSpendView
    has_pending_approval: bool = False


class TeammateOutcomeCardView(BaseModel):
    """One versioned inline Outcome decision card rendered in a Teammate chat."""

    model_config = ConfigDict(extra="forbid")

    id: str
    outcome_id: str
    teammate_id: str
    session_id: str
    kind: OutcomeCardKind
    revision: int
    state: OutcomeCardState
    title: str
    goal: str
    metric_name: str
    unit: str
    cadence: OutcomeCadence
    direction: OutcomeDirection
    baseline: float | None = None
    target: float | None = None
    budget_period: OutcomeBudgetPeriod
    budget_usd: float | None = None
    tasks: list[TeammateOutcomeTaskView] = Field(default_factory=list[TeammateOutcomeTaskView])
    note: str = ""
    previous: TeammateOutcomePreviousView | None = None
    created_at: float
    resolved_at: float | None = None


class TeammateOutcomeView(BaseModel):
    """Full Teammate Outcome detail view including readings, ROI tasks, and spend."""

    model_config = ConfigDict(extra="forbid")

    id: str
    teammate_id: str
    session_id: str
    title: str
    goal: str
    metric_name: str
    unit: str
    cadence: OutcomeCadence
    direction: OutcomeDirection
    baseline: float | None = None
    latest_value: float | None = None
    target: float | None = None
    info: str
    status: OutcomeStatus
    revision: int
    budget_period: OutcomeBudgetPeriod
    budget_usd: float | None = None
    tasks: list[TeammateOutcomeTaskView]
    readings: list[TeammateOutcomeReadingView]
    spend: TeammateOutcomeSpendView
    pending_approval: TeammateOutcomePendingProposalView | None = None
    report_routine_id: str | None = None
    started_at: float | None = None
    completed_at: float | None = None
    created_at: float
    updated_at: float


class TeammateOutcomeGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammate_id: str = Field(min_length=1, max_length=128)


class TeammateOutcomeGetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: TeammateOutcomeView | None = None
    recent: list[TeammateOutcomeView]
    cards: list[TeammateOutcomeCardView]


class TeammateOutcomeListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    teammate_id: str | None = Field(default=None, min_length=1, max_length=128)
    include_closed: bool = False


class TeammateOutcomeListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcomes: list[TeammateOutcomeView]


class TeammateOutcomeStartParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    teammate_id: str = Field(min_length=1, max_length=128)
    goal: str = Field(min_length=1, max_length=4000, pattern=r"\S")


class TeammateOutcomeStartResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    started: bool
    task_id: str | None = None


class TeammateOutcomeAnswerMetricParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    outcome_id: str = Field(min_length=1, max_length=128)
    answer: OutcomeMetricAnswer


class TeammateOutcomeAnswerMetricResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: OutcomeMetricAnswerResult
    outcome: TeammateOutcomeView


class TeammateOutcomeDecidePlanParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    outcome_id: str = Field(min_length=1, max_length=128)
    revision: int = Field(ge=1)
    decision: OutcomePlanDecision
    budget_period: OutcomeBudgetPeriod | None = None
    budget_usd: float | None = Field(default=None, ge=0)


class TeammateOutcomeDecidePlanResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: OutcomePlanDecisionResult
    outcome: TeammateOutcomeView


class TeammateOutcomeUpdateBudgetParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    outcome_id: str = Field(min_length=1, max_length=128)
    budget_period: OutcomeBudgetPeriod
    budget_usd: float | None = Field(default=None, ge=0)


class TeammateOutcomeUpdateBudgetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: TeammateOutcomeView
    resumed: bool


class TeammateOutcomeStopParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    outcome_id: str = Field(min_length=1, max_length=128)
    mode: OutcomeEndMode


class TeammateOutcomeStopResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: TeammateOutcomeView


__all__ = [
    "OutcomeBudgetPeriod",
    "OutcomeCadence",
    "OutcomeCardKind",
    "OutcomeCardState",
    "OutcomeDirection",
    "OutcomeEndMode",
    "OutcomeMetricAnswer",
    "OutcomeMetricAnswerResult",
    "OutcomePlanDecision",
    "OutcomePlanDecisionResult",
    "OutcomeStatus",
    "OutcomeTaskStatus",
    "TeammateOutcomeAnswerMetricParams",
    "TeammateOutcomeAnswerMetricResult",
    "TeammateOutcomeCardView",
    "TeammateOutcomeDecidePlanParams",
    "TeammateOutcomeDecidePlanResult",
    "TeammateOutcomeGetParams",
    "TeammateOutcomeGetResult",
    "TeammateOutcomeListParams",
    "TeammateOutcomeListResult",
    "TeammateOutcomePendingProposalView",
    "TeammateOutcomePreviousView",
    "TeammateOutcomeReadingView",
    "TeammateOutcomeSpendView",
    "TeammateOutcomeStartParams",
    "TeammateOutcomeStartResult",
    "TeammateOutcomeStopParams",
    "TeammateOutcomeStopResult",
    "TeammateOutcomeSummary",
    "TeammateOutcomeTaskView",
    "TeammateOutcomeUpdateBudgetParams",
    "TeammateOutcomeUpdateBudgetResult",
    "TeammateOutcomeView",
]
