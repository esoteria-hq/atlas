"""WebSocket /ws RPC handlers and view builders for Teammate Outcomes."""

from __future__ import annotations

import sqlite3
from functools import partial
from typing import TYPE_CHECKING, Any, cast

from atlas.api import chat_wakes
from atlas.api.contracts.events import MessagePostedPayload
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.teammate_outcomes import (
    OutcomeBudgetPeriod,
    OutcomeCadence,
    OutcomeDirection,
    OutcomeTaskStatus,
    TeammateOutcomeAnswerMetricParams,
    TeammateOutcomeAnswerMetricResult,
    TeammateOutcomeCardView,
    TeammateOutcomeDecidePlanParams,
    TeammateOutcomeDecidePlanResult,
    TeammateOutcomeGetParams,
    TeammateOutcomeGetResult,
    TeammateOutcomeListParams,
    TeammateOutcomeListResult,
    TeammateOutcomePendingProposalView,
    TeammateOutcomePreviousView,
    TeammateOutcomeReadingView,
    TeammateOutcomeSpendView,
    TeammateOutcomeStartParams,
    TeammateOutcomeStartResult,
    TeammateOutcomeStopParams,
    TeammateOutcomeStopResult,
    TeammateOutcomeSummary,
    TeammateOutcomeTaskView,
    TeammateOutcomeUpdateBudgetParams,
    TeammateOutcomeUpdateBudgetResult,
    TeammateOutcomeView,
)
from atlas.api.contracts.teammates import TeammateChangedPayload
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.teammate_outcome_tool import invoke as invoke
from atlas.harness import frozen_prompt
from atlas.store import tasks, teammate_outcomes, teammates
from atlas.store.db import transaction
from atlas.store.teammate_outcomes import (
    BudgetUpdateOptions,
    Outcome,
    OutcomeCard,
    OutcomePrevious,
    OutcomeSpend,
    OutcomeSummary,
    OutcomeTask,
    PendingProposal,
    PlanDecisionOptions,
)

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _task_view(task: OutcomeTask) -> TeammateOutcomeTaskView:
    return TeammateOutcomeTaskView(
        title=task.title,
        expected_effect=task.expected_effect,
        estimated_usd=task.estimated_usd,
        status=task.status,
    )


def _spend_view(spend: OutcomeSpend) -> TeammateOutcomeSpendView:
    return TeammateOutcomeSpendView(
        period=spend.period,
        limit_usd=spend.limit_usd,
        period_spent_usd=spend.period_spent_usd,
        total_spent_usd=spend.total_spent_usd,
        exceeded=spend.exceeded,
    )


def _previous_view(previous: OutcomePrevious | None) -> TeammateOutcomePreviousView | None:
    if previous is None:
        return None
    return TeammateOutcomePreviousView(
        title=previous.title,
        goal=previous.goal,
        target=previous.target,
        direction=previous.direction,
        budget_period=previous.budget_period,
        budget_usd=previous.budget_usd,
    )


def _proposal_view(proposal: PendingProposal | None) -> TeammateOutcomePendingProposalView | None:
    if proposal is None:
        return None
    return TeammateOutcomePendingProposalView(
        kind=proposal.kind,
        revision=proposal.revision,
        title=proposal.title,
        goal=proposal.goal,
        target=proposal.target,
        direction=proposal.direction,
        budget_period=proposal.budget_period,
        budget_usd=proposal.budget_usd,
        tasks=[_task_view(task) for task in proposal.tasks],
        note=proposal.note,
        previous=_previous_view(proposal.previous),
    )


def _summary_view(summary: OutcomeSummary) -> TeammateOutcomeSummary:
    outcome = summary.outcome
    return TeammateOutcomeSummary(
        id=outcome.id,
        title=outcome.title,
        metric_name=outcome.metric_name,
        unit=outcome.unit,
        direction=outcome.direction,
        status=outcome.status,
        baseline=outcome.baseline,
        latest_value=summary.latest_value,
        target=outcome.target,
        spend=_spend_view(summary.spend),
        has_pending_approval=(outcome.status == "proposed" or outcome.pending_approval is not None),
    )


def active_summaries(
    database: sqlite3.Connection, *, now: float
) -> dict[str, TeammateOutcomeSummary]:
    """Return active Outcome summaries keyed by `teammate_id` for `TeammateView`."""
    raw = teammate_outcomes.active_summary_by_teammate(database, now=now)
    return {tid: _summary_view(summary) for tid, summary in raw.items()}


def outcome_view(
    database: sqlite3.Connection, outcome: Outcome, *, now: float
) -> TeammateOutcomeView:
    """Build the full wire view for one Outcome including readings and full-tree spend."""
    readings = teammate_outcomes.list_readings(database, outcome.id)
    spend = teammate_outcomes.spend_for_outcome(database, outcome, now=now)
    latest_value = readings[-1].value if readings else None
    return TeammateOutcomeView(
        id=outcome.id,
        teammate_id=outcome.teammate_id,
        session_id=outcome.session_id,
        title=outcome.title,
        goal=outcome.goal,
        metric_name=outcome.metric_name,
        unit=outcome.unit,
        cadence=outcome.cadence,
        direction=outcome.direction,
        baseline=outcome.baseline,
        latest_value=latest_value,
        target=outcome.target,
        info=outcome.info,
        status=outcome.status,
        revision=outcome.revision,
        budget_period=outcome.budget_period,
        budget_usd=outcome.budget_usd,
        tasks=[_task_view(task) for task in outcome.tasks],
        readings=[
            TeammateOutcomeReadingView(
                id=item.id,
                observed_at=item.observed_at,
                value=item.value,
                note=item.note,
            )
            for item in readings
        ],
        spend=_spend_view(spend),
        pending_approval=_proposal_view(outcome.pending_approval),
        report_routine_id=outcome.report_routine_id,
        started_at=outcome.started_at,
        completed_at=outcome.completed_at,
        created_at=outcome.created_at,
        updated_at=outcome.updated_at,
    )


def _snapshot_tasks(raw: Any) -> list[TeammateOutcomeTaskView]:
    if not isinstance(raw, list):
        return []
    out: list[TeammateOutcomeTaskView] = []
    for item in cast(list[Any], raw):
        if not isinstance(item, dict):
            continue
        entry = cast(dict[str, Any], item)
        status_raw = str(entry.get("status") or "todo")
        status: OutcomeTaskStatus = (
            status_raw if status_raw in ("todo", "working", "done") else "todo"
        )
        est_raw = entry.get("estimated_usd")
        out.append(
            TeammateOutcomeTaskView(
                title=str(entry.get("title") or ""),
                expected_effect=str(entry.get("expected_effect") or ""),
                estimated_usd=float(est_raw) if isinstance(est_raw, int | float) else None,
                status=status,
            )
        )
    return out


def _snapshot_previous(raw: Any) -> TeammateOutcomePreviousView | None:
    if not isinstance(raw, dict):
        return None
    entry = cast(dict[str, Any], raw)
    target_raw = entry.get("target")
    budget_raw = entry.get("budget_usd")
    return TeammateOutcomePreviousView(
        title=str(entry.get("title") or ""),
        goal=str(entry.get("goal") or ""),
        target=float(target_raw) if isinstance(target_raw, int | float) else None,
        direction=cast(OutcomeDirection, str(entry.get("direction") or "up")),
        budget_period=cast(OutcomeBudgetPeriod, str(entry.get("budget_period") or "none")),
        budget_usd=float(budget_raw) if isinstance(budget_raw, int | float) else None,
    )


def card_view(card: OutcomeCard) -> TeammateOutcomeCardView:
    """Build the wire view for one inline Outcome card."""
    snap = card.snapshot
    baseline_raw = snap.get("baseline")
    target_raw = snap.get("target")
    budget_raw = snap.get("budget_usd")
    return TeammateOutcomeCardView(
        id=card.id,
        outcome_id=card.outcome_id,
        teammate_id=card.teammate_id,
        session_id=card.session_id,
        kind=card.kind,
        revision=card.revision,
        state=card.state,
        title=str(snap.get("title") or ""),
        goal=str(snap.get("goal") or ""),
        metric_name=str(snap.get("metric_name") or ""),
        unit=str(snap.get("unit") or ""),
        cadence=cast(OutcomeCadence, str(snap.get("cadence") or "daily")),
        direction=cast(OutcomeDirection, str(snap.get("direction") or "up")),
        baseline=float(baseline_raw) if isinstance(baseline_raw, int | float) else None,
        target=float(target_raw) if isinstance(target_raw, int | float) else None,
        budget_period=cast(OutcomeBudgetPeriod, str(snap.get("budget_period") or "none")),
        budget_usd=float(budget_raw) if isinstance(budget_raw, int | float) else None,
        tasks=_snapshot_tasks(snap.get("tasks")),
        note=str(snap.get("note") or ""),
        previous=_snapshot_previous(snap.get("previous")),
        created_at=card.created_at,
        resolved_at=card.resolved_at,
    )


def _broadcast_changed(connection: RpcConnection, teammate_id: str) -> None:
    after_the_answer(
        partial(
            connection.sessions.tell_every_client,
            TeammateChangedPayload(teammate_id=teammate_id),
        )
    )


def _wake_teammate(connection: RpcConnection, teammate_id: str, note: str, *, now: float) -> None:
    member = teammates.get_teammate(connection.database, teammate_id)
    if member is None:
        return
    with transaction(connection.database):
        chat_wakes.own_turn(connection.agent, connection.database, member.session_id, note, now=now)


async def _outcome_get(
    connection: RpcConnection, params: TeammateOutcomeGetParams
) -> TeammateOutcomeGetResult:
    member = teammates.get_teammate(connection.database, params.teammate_id)
    if member is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.teammate_id!r}.")
    now = connection.now()
    teammate_outcomes.check_budget_pause(connection.database, member.id, now=now)
    active = teammate_outcomes.get_active(connection.database, member.id)
    all_outcomes = teammate_outcomes.list_outcomes(
        connection.database, teammate_id=member.id, include_closed=True
    )
    recent = [
        outcome_view(connection.database, item, now=now)
        for item in all_outcomes
        if active is None or item.id != active.id
    ][:10]
    cards = [
        card_view(card)
        for card in teammate_outcomes.list_cards(
            connection.database, member.id, session_id=member.session_id
        )
    ]
    return TeammateOutcomeGetResult(
        outcome=outcome_view(connection.database, active, now=now) if active is not None else None,
        recent=recent,
        cards=cards,
    )


async def _outcome_list(
    connection: RpcConnection, params: TeammateOutcomeListParams
) -> TeammateOutcomeListResult:
    now = connection.now()
    if params.teammate_id is not None:
        member = teammates.get_teammate(connection.database, params.teammate_id)
        if member is None:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.teammate_id!r}.")
        teammate_outcomes.check_budget_pause(connection.database, member.id, now=now)
    items = teammate_outcomes.list_outcomes(
        connection.database,
        teammate_id=params.teammate_id,
        include_closed=params.include_closed,
    )
    return TeammateOutcomeListResult(
        outcomes=[outcome_view(connection.database, item, now=now) for item in items]
    )


async def _outcome_start(
    connection: RpcConnection, params: TeammateOutcomeStartParams
) -> TeammateOutcomeStartResult:
    member = teammates.get_teammate(connection.database, params.teammate_id)
    if member is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"No teammate {params.teammate_id!r}.")
    if teammate_outcomes.get_active(connection.database, member.id) is not None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "This teammate already has an active Outcome; complete or stop it first.",
        )
    now = connection.now()
    prompt = f"I want to work toward a new Outcome: {params.goal.strip()}"
    with transaction(connection.database):
        queued = connection.agent.admit(
            member.session_id,
            prompt,
            trigger="chat",
            toolset="chat",
            hidden=False,
        )
        tasks.requeue(connection.database, queued, now=now)
    after_the_answer(
        partial(
            connection.sessions.publish,
            member.session_id,
            MessagePostedPayload(message_id=queued.message_id),
        )
    )
    after_the_answer(partial(connection.sessions.invalidate_pages, "chats"))
    _broadcast_changed(connection, member.id)
    return TeammateOutcomeStartResult(started=True, task_id=queued.id)


async def _outcome_answer_metric(
    connection: RpcConnection, params: TeammateOutcomeAnswerMetricParams
) -> TeammateOutcomeAnswerMetricResult:
    now = connection.now()
    try:
        answered = teammate_outcomes.answer_metric(
            connection.database, params.outcome_id, params.answer, now=now
        )
    except (LookupError, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error

    outcome = answered.outcome
    frozen_prompt.refresh_if_frozen(connection.database, outcome.session_id)
    if answered.status == "approved":
        note = (
            f"[OutcomeUpdate] The user confirmed tracking metric “{outcome.metric_name}” "
            f"for Outcome “{outcome.title}”. Continue scoping now: backfill historical readings "
            "with TeammateOutcome (action='record_readings'), rank high-ROI work areas with USD "
            "estimates, and propose the Outcome plan with TeammateOutcome (action='propose_plan')."
        )
        _wake_teammate(connection, outcome.teammate_id, note, now=now)
    _broadcast_changed(connection, outcome.teammate_id)
    return TeammateOutcomeAnswerMetricResult(
        result=answered.status,
        outcome=outcome_view(connection.database, outcome, now=now),
    )


def _plan_wake_note(outcome: Outcome, decision: str) -> str:
    if decision == "declined":
        return (
            f"[OutcomeUpdate] The user declined your latest proposal for Outcome "
            f"“{outcome.title}”. Ask what they would like adjusted or revise the plan with "
            "TeammateOutcome (action='propose_plan')."
        )
    if outcome.status == "paused_budget":
        return (
            f"[OutcomeUpdate] The user approved your Outcome plan for “{outcome.title}”, "
            "but current spend already reached the approved budget cap, so the Outcome is "
            "paused_budget. Inform the user concisely via SendToUser (end_turn: true)."
        )
    if outcome.status == "running":
        return (
            f"[OutcomeUpdate] The user approved your Outcome plan for “{outcome.title}” "
            f"(metric: {outcome.metric_name}, target: {outcome.target}). Start working the "
            "highest-ROI task now, record readings as you measure progress, and set up a recurring "
            "daily progress check routine with UpdateRoutine if not already created."
        )
    return ""


async def _outcome_decide_plan(
    connection: RpcConnection, params: TeammateOutcomeDecidePlanParams
) -> TeammateOutcomeDecidePlanResult:
    now = connection.now()
    try:
        decided = teammate_outcomes.decide_plan(
            connection.database,
            params.outcome_id,
            PlanDecisionOptions(
                revision=params.revision,
                decision=params.decision,
                budget_period=params.budget_period,
                budget_usd=params.budget_usd,
            ),
            now=now,
        )
    except (LookupError, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error

    outcome = decided.outcome
    frozen_prompt.refresh_if_frozen(connection.database, outcome.session_id)
    if decided.status in ("approved", "declined"):
        note = _plan_wake_note(outcome, decided.status)
        if note:
            _wake_teammate(connection, outcome.teammate_id, note, now=now)
    _broadcast_changed(connection, outcome.teammate_id)
    return TeammateOutcomeDecidePlanResult(
        result=decided.status,
        outcome=outcome_view(connection.database, outcome, now=now),
    )


async def _outcome_update_budget(
    connection: RpcConnection, params: TeammateOutcomeUpdateBudgetParams
) -> TeammateOutcomeUpdateBudgetResult:
    now = connection.now()
    try:
        updated = teammate_outcomes.update_budget(
            connection.database,
            params.outcome_id,
            BudgetUpdateOptions(
                budget_period=params.budget_period,
                budget_usd=params.budget_usd,
            ),
            now=now,
        )
    except (LookupError, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error

    outcome = updated.outcome
    frozen_prompt.refresh_if_frozen(connection.database, outcome.session_id)
    if updated.resumed:
        cap_text = (
            f"${outcome.budget_usd:.2f} USD ({outcome.budget_period})"
            if outcome.budget_usd is not None
            else "no cap"
        )
        note = (
            f"[OutcomeUpdate] The user updated the budget for Outcome “{outcome.title}” to "
            f"{cap_text} and resumed work. Continue executing the next highest-ROI task and "
            "recording fresh readings."
        )
        _wake_teammate(connection, outcome.teammate_id, note, now=now)
    _broadcast_changed(connection, outcome.teammate_id)
    return TeammateOutcomeUpdateBudgetResult(
        outcome=outcome_view(connection.database, outcome, now=now),
        resumed=updated.resumed,
    )


async def _outcome_stop(
    connection: RpcConnection, params: TeammateOutcomeStopParams
) -> TeammateOutcomeStopResult:
    now = connection.now()
    try:
        ended = teammate_outcomes.direct_end(
            connection.database, params.outcome_id, mode=params.mode, now=now
        )
    except (LookupError, ValueError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error

    frozen_prompt.refresh_if_frozen(connection.database, ended.session_id)
    _broadcast_changed(connection, ended.teammate_id)
    return TeammateOutcomeStopResult(outcome=outcome_view(connection.database, ended, now=now))


TEAMMATE_OUTCOME_ANSWERS = (
    rpc(
        "teammate.outcome_get",
        _outcome_get,
        "Fetch a Teammate's active Outcome, recent closed Outcomes, and inline decision cards.",
    ),
    rpc(
        "teammate.outcome_list",
        _outcome_list,
        "List Teammate Outcomes across one or all Teammates.",
    ),
    rpc(
        "teammate.outcome_start",
        _outcome_start,
        "Start a new Outcome scoping conversation on a Teammate's chat session.",
    ),
    rpc(
        "teammate.outcome_answer_metric",
        _outcome_answer_metric,
        "Track or dismiss a proposed Outcome metric card.",
    ),
    rpc(
        "teammate.outcome_decide_plan",
        _outcome_decide_plan,
        "Approve or decline a versioned Outcome plan, change, budget, completion, or stop card.",
    ),
    rpc(
        "teammate.outcome_update_budget",
        _outcome_update_budget,
        "Update an active Outcome's USD budget cap and resume it if previously paused by budget.",
    ),
    rpc(
        "teammate.outcome_stop",
        _outcome_stop,
        "Directly mark an active Outcome completed or stopped.",
    ),
)
