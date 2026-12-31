"""Persistent Teammate Outcomes: state transitions, readings, versioned approval cards,
full-tree USD spend tracking, and budget-cap enforcement."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, cast

from atlas.store.db import transaction
from atlas.store.teammate_outcome_models import (
    ACTIVE_STATUSES,
    MAX_INFO_CHARS,
    TERMINAL_STATUSES,
    BudgetUpdateOptions,
    BudgetUpdateOutcome,
    EndMode,
    MetricAnswer,
    MetricAnswerOutcome,
    MetricAnswerStatus,
    MetricProposalOptions,
    NewReading,
    Outcome,
    OutcomeBudgetPeriod,
    OutcomeCadence,
    OutcomeCard,
    OutcomeCardKind,
    OutcomeCardState,
    OutcomeDirection,
    OutcomePrevious,
    OutcomeReading,
    OutcomeSpend,
    OutcomeStatus,
    OutcomeSummary,
    OutcomeTask,
    OutcomeTaskStatus,
    PendingProposal,
    PlanDecision,
    PlanDecisionOptions,
    PlanDecisionOutcome,
    PlanDecisionStatus,
    PlanProposalOptions,
    ReadingEditOptions,
    StopProposalOutcome,
    card_from_row,
    card_snapshot,
    check_finite,
    clean_text,
    normalize_budget,
    normalize_tasks,
    proposal_to_json,
    reading_from_row,
    task_to_dict,
)
from atlas.store.teammate_outcome_spend import (
    active_summary_by_teammate,
    check_budget_pause,
    get_active,
    get_outcome,
    latest_reading_value,
    list_cards,
    list_outcomes,
    list_readings,
    spend_for_outcome,
)

__all__ = [
    "ACTIVE_STATUSES",
    "MAX_INFO_CHARS",
    "TERMINAL_STATUSES",
    "BudgetUpdateOptions",
    "BudgetUpdateOutcome",
    "EndMode",
    "MetricAnswer",
    "MetricAnswerOutcome",
    "MetricAnswerStatus",
    "MetricProposalOptions",
    "NewReading",
    "Outcome",
    "OutcomeBudgetPeriod",
    "OutcomeCadence",
    "OutcomeCard",
    "OutcomeCardKind",
    "OutcomeCardState",
    "OutcomeDirection",
    "OutcomePrevious",
    "OutcomeReading",
    "OutcomeSpend",
    "OutcomeStatus",
    "OutcomeSummary",
    "OutcomeTask",
    "OutcomeTaskStatus",
    "PendingProposal",
    "PlanDecision",
    "PlanDecisionOptions",
    "PlanDecisionOutcome",
    "PlanDecisionStatus",
    "PlanProposalOptions",
    "ReadingEditOptions",
    "StopProposalOutcome",
    "active_summary_by_teammate",
    "answer_metric",
    "check_budget_pause",
    "decide_plan",
    "direct_end",
    "edit_reading",
    "get_active",
    "get_outcome",
    "latest_reading_value",
    "list_cards",
    "list_outcomes",
    "list_readings",
    "propose_complete",
    "propose_metric",
    "propose_plan",
    "propose_stop",
    "record_readings",
    "set_info",
    "set_tasks",
    "spend_for_outcome",
    "update_budget",
]

_CARD_COLUMNS = (
    "id, outcome_id, teammate_id, session_id, kind, revision, state, snapshot_json, "
    "created_at, resolved_at"
)
_READING_COLUMNS = "id, outcome_id, observed_at, value, note, created_at, deleted"


def _insert_card(
    database: sqlite3.Connection,
    outcome: Outcome,
    proposal: PendingProposal | None,
    *,
    kind: OutcomeCardKind,
    now: float,
) -> OutcomeCard:
    card_id = f"oc_{uuid.uuid4().hex[:12]}"
    revision = proposal.revision if proposal is not None else outcome.revision
    snapshot = card_snapshot(outcome, proposal)
    database.execute(
        "INSERT INTO teammate_outcome_cards ("
        "id, outcome_id, teammate_id, session_id, kind, revision, state, snapshot_json, created_at"
        ") VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
        (
            card_id,
            outcome.id,
            outcome.teammate_id,
            outcome.session_id,
            kind,
            revision,
            json.dumps(snapshot, ensure_ascii=False),
            now,
        ),
    )
    row = database.execute(
        f"SELECT {_CARD_COLUMNS} FROM teammate_outcome_cards WHERE id = ?", (card_id,)
    ).fetchone()
    assert row is not None
    return card_from_row(row)


def _require_outcome(database: sqlite3.Connection, outcome_id: str) -> Outcome:
    found = get_outcome(database, outcome_id)
    if found is None:
        raise LookupError(f"No Outcome {outcome_id!r}.")
    return found


def propose_metric(
    database: sqlite3.Connection,
    teammate_id: str,
    session_id: str,
    options: MetricProposalOptions,
    *,
    now: float,
) -> tuple[Outcome, OutcomeCard]:
    """Propose a new metric to track for `teammate_id`, creating a `proposed` Outcome and its
    metric confirmation card. Refuses when `teammate_id` already has an active Outcome."""
    metric_name = clean_text(options.metric_name)
    if not metric_name:
        raise ValueError("metric_name cannot be empty.")
    title = clean_text(options.title) or metric_name
    baseline = check_finite(options.baseline, "baseline")
    if get_active(database, teammate_id) is not None:
        raise ValueError("This teammate already has an active Outcome; close or stop it first.")

    outcome_id = f"out_{uuid.uuid4().hex[:12]}"
    with transaction(database):
        if get_active(database, teammate_id) is not None:
            raise ValueError("This teammate already has an active Outcome; close or stop it first.")
        database.execute(
            "INSERT INTO teammate_outcomes ("
            "id, teammate_id, session_id, title, goal, metric_name, unit, cadence, direction, "
            "baseline, target, info, status, revision, budget_period, budget_usd, tasks_json, "
            "pending_approval_json, report_routine_id, started_at, completed_at, created_at, "
            "updated_at, deleted"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, '', 'proposed', 1, 'none', NULL, "
            "'[]', NULL, NULL, NULL, NULL, ?, ?, 0)",
            (
                outcome_id,
                teammate_id,
                session_id,
                title,
                options.goal.strip(),
                metric_name,
                options.unit.strip(),
                options.cadence,
                options.direction,
                baseline,
                now,
                now,
            ),
        )
        created = _require_outcome(database, outcome_id)
        card = _insert_card(database, created, None, kind="metric", now=now)
    return created, card


def answer_metric(
    database: sqlite3.Connection,
    outcome_id: str,
    answer: MetricAnswer,
    *,
    now: float,
) -> MetricAnswerOutcome:
    """Resolve a proposed metric card: `track` enters `scoping`, `dismiss` moves to `stopped`."""
    current = _require_outcome(database, outcome_id)
    if current.status != "proposed":
        return MetricAnswerOutcome(status="already_resolved", outcome=current)

    next_status: OutcomeStatus = "scoping" if answer == "track" else "stopped"
    card_state: OutcomeCardState = "approved" if answer == "track" else "declined"
    completed_at = now if answer == "dismiss" else None
    with transaction(database):
        updated_rows = database.execute(
            "UPDATE teammate_outcomes SET status = ?, completed_at = COALESCE(completed_at, ?), "
            "updated_at = ? WHERE id = ? AND deleted = 0 AND status = 'proposed'",
            (next_status, completed_at, now, outcome_id),
        ).rowcount
        if updated_rows == 0:
            return MetricAnswerOutcome(
                status="already_resolved", outcome=_require_outcome(database, outcome_id)
            )
        database.execute(
            "UPDATE teammate_outcome_cards SET state = ?, resolved_at = ? "
            "WHERE outcome_id = ? AND kind = 'metric' AND state = 'pending'",
            (card_state, now, outcome_id),
        )
    return MetricAnswerOutcome(status=card_state, outcome=_require_outcome(database, outcome_id))


def record_readings(
    database: sqlite3.Connection,
    outcome_id: str,
    readings: Sequence[NewReading],
    *,
    now: float,
) -> tuple[Outcome, list[OutcomeReading]]:
    """Append or backfill timestamped readings and auto-fill `baseline` from earliest reading."""
    current = _require_outcome(database, outcome_id)
    if current.status in TERMINAL_STATUSES:
        raise ValueError("Cannot record readings on a closed Outcome.")
    if not readings:
        raise ValueError("Provide at least one reading.")

    prepared: list[tuple[str, float, float, str]] = []
    for item in readings:
        obs = check_finite(item.observed_at, "observed_at")
        val = check_finite(item.value, "value")
        assert obs is not None and val is not None
        prepared.append((f"or_{uuid.uuid4().hex[:12]}", obs, val, item.note.strip()))

    inserted: list[OutcomeReading] = []
    with transaction(database):
        for reading_id, obs, val, note in prepared:
            database.execute(
                "INSERT INTO teammate_outcome_readings ("
                "id, outcome_id, observed_at, value, note, created_at, deleted"
                ") VALUES (?, ?, ?, ?, ?, ?, 0)",
                (reading_id, outcome_id, obs, val, note, now),
            )
            inserted.append(OutcomeReading(reading_id, outcome_id, obs, val, note, now))
        baseline = current.baseline
        if baseline is None:
            earliest = database.execute(
                "SELECT value FROM teammate_outcome_readings "
                "WHERE outcome_id = ? AND deleted = 0 "
                "ORDER BY observed_at ASC, created_at ASC, rowid ASC LIMIT 1",
                (outcome_id,),
            ).fetchone()
            if earliest is not None:
                baseline = float(earliest[0])
        database.execute(
            "UPDATE teammate_outcomes SET baseline = ?, updated_at = ? WHERE id = ?",
            (baseline, now, outcome_id),
        )
    return _require_outcome(database, outcome_id), inserted


def edit_reading(
    database: sqlite3.Connection,
    outcome_id: str,
    edit: ReadingEditOptions,
    *,
    now: float,
) -> Outcome:
    """Update or soft-delete an existing reading by `reading_id` or `observed_at`."""
    current = _require_outcome(database, outcome_id)
    if current.status in TERMINAL_STATUSES:
        raise ValueError("Cannot edit readings on a closed Outcome.")

    if edit.reading_id:
        row = database.execute(
            f"SELECT {_READING_COLUMNS} FROM teammate_outcome_readings "
            "WHERE id = ? AND outcome_id = ? AND deleted = 0",
            (edit.reading_id, outcome_id),
        ).fetchone()
    elif edit.observed_at is not None:
        obs = check_finite(edit.observed_at, "observed_at")
        row = database.execute(
            f"SELECT {_READING_COLUMNS} FROM teammate_outcome_readings "
            "WHERE outcome_id = ? AND observed_at = ? AND deleted = 0 "
            "ORDER BY created_at DESC LIMIT 1",
            (outcome_id, obs),
        ).fetchone()
    else:
        raise ValueError("Provide reading_id or observed_at to select the reading.")
    if row is None:
        raise LookupError("No matching active reading found for this Outcome.")
    existing = reading_from_row(row)

    with transaction(database):
        if edit.delete:
            database.execute(
                "UPDATE teammate_outcome_readings SET deleted = 1 WHERE id = ?",
                (existing.id,),
            )
        else:
            next_obs = (
                check_finite(edit.observed_at, "observed_at")
                if edit.observed_at is not None and edit.reading_id is not None
                else existing.observed_at
            )
            next_val = (
                check_finite(edit.value, "value") if edit.value is not None else existing.value
            )
            next_note = edit.note.strip() if edit.note is not None else existing.note
            database.execute(
                "UPDATE teammate_outcome_readings SET observed_at = ?, value = ?, note = ? "
                "WHERE id = ?",
                (next_obs, next_val, next_note, existing.id),
            )
        database.execute(
            "UPDATE teammate_outcomes SET updated_at = ? WHERE id = ?",
            (now, outcome_id),
        )
    return _require_outcome(database, outcome_id)


def set_tasks(
    database: sqlite3.Connection,
    outcome_id: str,
    tasks: Sequence[OutcomeTask],
    *,
    now: float,
) -> Outcome:
    """Update ROI-ordered tasks without modifying the approved goal, target, or budget."""
    current = _require_outcome(database, outcome_id)
    if current.status in TERMINAL_STATUSES:
        raise ValueError("Cannot update tasks on a closed Outcome.")
    normalized = normalize_tasks(tasks)
    encoded = json.dumps([task_to_dict(task) for task in normalized], ensure_ascii=False)
    with transaction(database):
        database.execute(
            "UPDATE teammate_outcomes SET tasks_json = ?, updated_at = ? WHERE id = ?",
            (encoded, now, outcome_id),
        )
    return _require_outcome(database, outcome_id)


def set_info(database: sqlite3.Connection, outcome_id: str, info: str, *, now: float) -> Outcome:
    """Update the short tooltip note on an Outcome (trimmed to `MAX_INFO_CHARS`)."""
    _require_outcome(database, outcome_id)
    trimmed = clean_text(info)[:MAX_INFO_CHARS]
    with transaction(database):
        database.execute(
            "UPDATE teammate_outcomes SET info = ?, updated_at = ? WHERE id = ?",
            (trimmed, now, outcome_id),
        )
    return _require_outcome(database, outcome_id)


def _infer_proposal_kind(current: Outcome, proposal: PendingProposal) -> OutcomeCardKind:
    if current.status in ("scoping", "awaiting_approval") and current.started_at is None:
        return "plan"
    core_changed = (
        proposal.title != current.title
        or proposal.goal != current.goal
        or proposal.target != current.target
        or proposal.direction != current.direction
    )
    budget_changed = (
        proposal.budget_period != current.budget_period or proposal.budget_usd != current.budget_usd
    )
    if budget_changed and not core_changed:
        return "budget"
    return "change"


def _store_pending_proposal(
    database: sqlite3.Connection,
    current: Outcome,
    proposal: PendingProposal,
    *,
    next_status: OutcomeStatus,
    now: float,
) -> tuple[Outcome, OutcomeCard]:
    with transaction(database):
        database.execute(
            "UPDATE teammate_outcome_cards SET state = 'superseded', resolved_at = ? "
            "WHERE outcome_id = ? AND kind != 'metric' AND state = 'pending'",
            (now, current.id),
        )
        database.execute(
            "UPDATE teammate_outcomes SET status = ?, revision = ?, pending_approval_json = ?, "
            "updated_at = ? WHERE id = ?",
            (next_status, proposal.revision, proposal_to_json(proposal), now, current.id),
        )
        updated = _require_outcome(database, current.id)
        card = _insert_card(database, updated, proposal, kind=proposal.kind, now=now)
    return updated, card


def propose_plan(
    database: sqlite3.Connection,
    outcome_id: str,
    options: PlanProposalOptions,
    *,
    now: float,
) -> tuple[Outcome, OutcomeCard]:
    """Propose an initial plan, goal/target change, or budget change for user approval."""
    current = _require_outcome(database, outcome_id)
    if current.status == "proposed":
        raise ValueError("Confirm tracking the metric before proposing a plan.")
    if current.status in TERMINAL_STATUSES:
        raise ValueError("Cannot propose a plan on a closed Outcome.")

    title = clean_text(options.title) if options.title is not None else current.title
    if not title:
        raise ValueError("title cannot be empty.")
    goal = options.goal.strip() if options.goal is not None else current.goal
    target = (
        check_finite(options.target, "target") if options.target is not None else current.target
    )
    direction = options.direction or current.direction
    next_period = (
        options.budget_period if options.budget_period is not None else current.budget_period
    )
    raw_budget = (
        options.budget_usd
        if options.budget_usd is not None
        else (None if options.budget_period == "none" else current.budget_usd)
    )
    budget_period, budget_usd = normalize_budget(next_period, raw_budget)
    tasks = normalize_tasks(options.tasks) if options.tasks is not None else current.tasks

    draft = PendingProposal(
        kind="plan",
        revision=current.revision + 1,
        title=title,
        goal=goal,
        target=target,
        direction=direction,
        budget_period=budget_period,
        budget_usd=budget_usd,
        tasks=tasks,
        note=options.note.strip(),
        previous=None,
    )
    resolved_kind = options.kind or _infer_proposal_kind(current, draft)
    previous = (
        OutcomePrevious(
            title=current.title,
            goal=current.goal,
            target=current.target,
            direction=current.direction,
            budget_period=current.budget_period,
            budget_usd=current.budget_usd,
        )
        if resolved_kind in ("change", "budget") or current.started_at is not None
        else None
    )
    proposal = replace(draft, kind=resolved_kind, previous=previous)
    next_status: OutcomeStatus = (
        "awaiting_approval" if current.status == "scoping" else current.status
    )
    return _store_pending_proposal(database, current, proposal, next_status=next_status, now=now)


def propose_complete(
    database: sqlite3.Connection, outcome_id: str, *, note: str = "", now: float
) -> tuple[Outcome, OutcomeCard]:
    """Emit a versioned confirmation card proposing to mark the Outcome completed."""
    current = _require_outcome(database, outcome_id)
    if current.status == "proposed" or current.status in TERMINAL_STATUSES:
        raise ValueError("Only an active scoped or running Outcome can be proposed for completion.")
    proposal = PendingProposal(
        kind="complete",
        revision=current.revision + 1,
        title=current.title,
        goal=current.goal,
        target=current.target,
        direction=current.direction,
        budget_period=current.budget_period,
        budget_usd=current.budget_usd,
        tasks=current.tasks,
        note=note.strip(),
    )
    return _store_pending_proposal(database, current, proposal, next_status=current.status, now=now)


def propose_stop(
    database: sqlite3.Connection, outcome_id: str, *, note: str = "", now: float
) -> StopProposalOutcome:
    """Stop an unstarted Outcome immediately, or emit a confirmation card for a started Outcome."""
    current = _require_outcome(database, outcome_id)
    if current.status in TERMINAL_STATUSES:
        raise ValueError("This Outcome is already closed.")

    if current.status in ("proposed", "scoping") and current.started_at is None:
        stopped = direct_end(database, outcome_id, mode="stop", now=now)
        return StopProposalOutcome(outcome=stopped, immediate=True)

    proposal = PendingProposal(
        kind="stop",
        revision=current.revision + 1,
        title=current.title,
        goal=current.goal,
        target=current.target,
        direction=current.direction,
        budget_period=current.budget_period,
        budget_usd=current.budget_usd,
        tasks=current.tasks,
        note=note.strip(),
    )
    updated, card = _store_pending_proposal(
        database, current, proposal, next_status=current.status, now=now
    )
    return StopProposalOutcome(outcome=updated, immediate=False, card=card)


def _apply_approved_proposal(
    database: sqlite3.Connection,
    current: Outcome,
    pending: PendingProposal,
    options: PlanDecisionOptions,
    *,
    now: float,
) -> Outcome:
    if pending.kind in ("complete", "stop"):
        next_status: OutcomeStatus = "completed" if pending.kind == "complete" else "stopped"
        with transaction(database):
            database.execute(
                "UPDATE teammate_outcomes SET status = ?, completed_at = ?, "
                "pending_approval_json = NULL, updated_at = ? WHERE id = ?",
                (next_status, now, now, current.id),
            )
            database.execute(
                "UPDATE teammate_outcome_cards SET state = 'approved', resolved_at = ? "
                "WHERE outcome_id = ? AND revision = ? AND state = 'pending'",
                (now, current.id, pending.revision),
            )
        return _require_outcome(database, current.id)

    period = options.budget_period if options.budget_period is not None else pending.budget_period
    raw_budget = (
        options.budget_usd
        if options.budget_usd is not None
        else (None if options.budget_period == "none" else pending.budget_usd)
    )
    budget_period, budget_usd = normalize_budget(period, raw_budget)
    started_at = current.started_at if current.started_at is not None else now
    candidate = replace(
        current,
        title=pending.title,
        goal=pending.goal,
        target=pending.target,
        direction=pending.direction,
        status="running",
        budget_period=budget_period,
        budget_usd=budget_usd,
        tasks=pending.tasks,
        pending_approval=None,
        started_at=started_at,
        completed_at=None,
        updated_at=now,
    )
    spend = spend_for_outcome(database, candidate, now=now)
    next_status = "paused_budget" if spend.exceeded else "running"
    tasks_json = json.dumps([task_to_dict(task) for task in pending.tasks], ensure_ascii=False)
    with transaction(database):
        database.execute(
            "UPDATE teammate_outcomes SET title = ?, goal = ?, target = ?, direction = ?, "
            "budget_period = ?, budget_usd = ?, tasks_json = ?, status = ?, "
            "started_at = ?, pending_approval_json = NULL, updated_at = ? WHERE id = ?",
            (
                pending.title,
                pending.goal,
                pending.target,
                pending.direction,
                budget_period,
                budget_usd,
                tasks_json,
                next_status,
                started_at,
                now,
                current.id,
            ),
        )
        pending_cards = database.execute(
            "SELECT id, snapshot_json FROM teammate_outcome_cards "
            "WHERE outcome_id = ? AND revision = ? AND state = 'pending'",
            (current.id, pending.revision),
        ).fetchall()
        for card_id, raw_snapshot in pending_cards:
            try:
                parsed_snap = json.loads(str(raw_snapshot))
            except json.JSONDecodeError:
                parsed_snap = {}
            snap: dict[str, Any] = (
                cast(dict[str, Any], parsed_snap) if isinstance(parsed_snap, dict) else {}
            )
            snap["budget_period"] = budget_period
            snap["budget_usd"] = budget_usd
            database.execute(
                "UPDATE teammate_outcome_cards "
                "SET state = 'approved', resolved_at = ?, snapshot_json = ? WHERE id = ?",
                (now, json.dumps(snap, ensure_ascii=False), card_id),
            )
    return _require_outcome(database, current.id)


def decide_plan(
    database: sqlite3.Connection,
    outcome_id: str,
    options: PlanDecisionOptions,
    *,
    now: float,
) -> PlanDecisionOutcome:
    """Approve or decline a versioned Outcome proposal with optimistic revision concurrency."""
    current = _require_outcome(database, outcome_id)
    pending = current.pending_approval
    if (
        pending is None
        or pending.revision != options.revision
        or current.status in TERMINAL_STATUSES
    ):
        with transaction(database):
            database.execute(
                "UPDATE teammate_outcome_cards SET state = 'superseded', resolved_at = ? "
                "WHERE outcome_id = ? AND revision = ? AND state = 'pending'",
                (now, outcome_id, options.revision),
            )
        return PlanDecisionOutcome(status="superseded", outcome=current)

    if options.decision == "decline":
        next_status: OutcomeStatus = (
            "scoping"
            if current.status == "awaiting_approval" and current.started_at is None
            else current.status
        )
        with transaction(database):
            database.execute(
                "UPDATE teammate_outcomes SET status = ?, pending_approval_json = NULL, "
                "updated_at = ? WHERE id = ?",
                (next_status, now, outcome_id),
            )
            database.execute(
                "UPDATE teammate_outcome_cards SET state = 'declined', resolved_at = ? "
                "WHERE outcome_id = ? AND revision = ? AND state = 'pending'",
                (now, outcome_id, pending.revision),
            )
        return PlanDecisionOutcome(
            status="declined", outcome=_require_outcome(database, outcome_id)
        )

    updated = _apply_approved_proposal(database, current, pending, options, now=now)
    return PlanDecisionOutcome(status="approved", outcome=updated)


def update_budget(
    database: sqlite3.Connection,
    outcome_id: str,
    options: BudgetUpdateOptions,
    *,
    now: float,
) -> BudgetUpdateOutcome:
    """Directly update an Outcome's budget cap, resuming `paused_budget` when under the new cap."""
    current = _require_outcome(database, outcome_id)
    if current.status in TERMINAL_STATUSES:
        raise ValueError("Cannot update budget on a closed Outcome.")
    budget_period, budget_usd = normalize_budget(options.budget_period, options.budget_usd)

    candidate = replace(
        current,
        budget_period=budget_period,
        budget_usd=budget_usd,
        updated_at=now,
    )
    spend = spend_for_outcome(database, candidate, now=now)
    next_status = current.status
    resumed = False
    if current.status == "paused_budget" and not spend.exceeded:
        next_status = "running"
        resumed = True
    elif current.status == "running" and spend.exceeded:
        next_status = "paused_budget"

    with transaction(database):
        database.execute(
            "UPDATE teammate_outcomes SET budget_period = ?, budget_usd = ?, status = ?, "
            "updated_at = ? WHERE id = ?",
            (budget_period, budget_usd, next_status, now, outcome_id),
        )
    return BudgetUpdateOutcome(outcome=_require_outcome(database, outcome_id), resumed=resumed)


def direct_end(
    database: sqlite3.Connection, outcome_id: str, *, mode: EndMode, now: float
) -> Outcome:
    """Directly mark an active Outcome completed or stopped and supersede any pending cards."""
    current = _require_outcome(database, outcome_id)
    if current.status in TERMINAL_STATUSES:
        raise ValueError("This Outcome is already closed.")
    next_status: OutcomeStatus = "completed" if mode == "complete" else "stopped"
    with transaction(database):
        database.execute(
            "UPDATE teammate_outcome_cards SET state = 'superseded', resolved_at = ? "
            "WHERE outcome_id = ? AND state = 'pending'",
            (now, outcome_id),
        )
        database.execute(
            "UPDATE teammate_outcomes SET status = ?, completed_at = ?, "
            "pending_approval_json = NULL, updated_at = ? WHERE id = ?",
            (next_status, now, now, outcome_id),
        )
    return _require_outcome(database, outcome_id)
