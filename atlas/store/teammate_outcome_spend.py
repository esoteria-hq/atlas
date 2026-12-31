"""Full-tree USD spend calculation and budget-cap checks for Teammate Outcomes."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

from atlas.store.db import transaction
from atlas.store.teammate_outcome_models import (
    TERMINAL_STATUSES,
    Outcome,
    OutcomeCard,
    OutcomeReading,
    OutcomeSpend,
    OutcomeSummary,
    card_from_row,
    outcome_from_row,
    reading_from_row,
)

_OUTCOME_COLUMNS = (
    "id, teammate_id, session_id, title, goal, metric_name, unit, cadence, direction, "
    "baseline, target, info, status, revision, budget_period, budget_usd, tasks_json, "
    "pending_approval_json, report_routine_id, started_at, completed_at, created_at, "
    "updated_at, deleted"
)
_CARD_COLUMNS = (
    "id, outcome_id, teammate_id, session_id, kind, revision, state, snapshot_json, "
    "created_at, resolved_at"
)
_READING_COLUMNS = "id, outcome_id, observed_at, value, note, created_at, deleted"


def get_outcome(database: sqlite3.Connection, outcome_id: str) -> Outcome | None:
    """Return a non-deleted Outcome by id, or None."""
    row = database.execute(
        f"SELECT {_OUTCOME_COLUMNS} FROM teammate_outcomes WHERE id = ? AND deleted = 0",
        (outcome_id,),
    ).fetchone()
    return outcome_from_row(row) if row is not None else None


def get_active(database: sqlite3.Connection, teammate_id: str) -> Outcome | None:
    """Return the single active Outcome for `teammate_id`, or None."""
    row = database.execute(
        f"SELECT {_OUTCOME_COLUMNS} FROM teammate_outcomes "
        "WHERE teammate_id = ? AND deleted = 0 AND status NOT IN ('completed', 'stopped') "
        "ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (teammate_id,),
    ).fetchone()
    return outcome_from_row(row) if row is not None else None


def list_outcomes(
    database: sqlite3.Connection,
    *,
    teammate_id: str | None = None,
    include_closed: bool = False,
) -> list[Outcome]:
    """List non-deleted Outcomes, newest updated first."""
    clauses = ["deleted = 0"]
    params: list[Any] = []
    if teammate_id is not None:
        clauses.append("teammate_id = ?")
        params.append(teammate_id)
    if not include_closed:
        clauses.append("status NOT IN ('completed', 'stopped')")
    where = " AND ".join(clauses)
    rows = database.execute(
        f"SELECT {_OUTCOME_COLUMNS} FROM teammate_outcomes WHERE {where} "
        "ORDER BY updated_at DESC, created_at DESC, rowid DESC",
        params,
    ).fetchall()
    return [outcome_from_row(row) for row in rows]


def list_readings(database: sqlite3.Connection, outcome_id: str) -> list[OutcomeReading]:
    """List active readings for `outcome_id`, oldest observation first."""
    rows = database.execute(
        f"SELECT {_READING_COLUMNS} FROM teammate_outcome_readings "
        "WHERE outcome_id = ? AND deleted = 0 ORDER BY observed_at ASC, created_at ASC, rowid ASC",
        (outcome_id,),
    ).fetchall()
    return [reading_from_row(row) for row in rows]


def list_cards(
    database: sqlite3.Connection,
    teammate_id: str,
    *,
    session_id: str | None = None,
) -> list[OutcomeCard]:
    """List Outcome decision cards for `teammate_id`, oldest first."""
    if session_id is not None:
        rows = database.execute(
            f"SELECT {_CARD_COLUMNS} FROM teammate_outcome_cards "
            "WHERE teammate_id = ? AND session_id = ? ORDER BY created_at ASC, rowid ASC",
            (teammate_id, session_id),
        ).fetchall()
    else:
        rows = database.execute(
            f"SELECT {_CARD_COLUMNS} FROM teammate_outcome_cards "
            "WHERE teammate_id = ? ORDER BY created_at ASC, rowid ASC",
            (teammate_id,),
        ).fetchall()
    return [card_from_row(row) for row in rows]


def _month_start_utc(now: float) -> float:
    moment = datetime.fromtimestamp(now, tz=UTC)
    return datetime(moment.year, moment.month, 1, tzinfo=UTC).timestamp()


def _tree_spend_since(
    database: sqlite3.Connection,
    outcome: Outcome,
    *,
    since: float,
    until: float | None = None,
) -> float:
    """Sum `usage.cost_usd` plus unsettled or non-model `call_allowances` across the full
    Teammate work tree (chat session, delegated Atlas Code sessions, routines, and subagents)."""
    params: dict[str, Any] = {
        "tid": outcome.teammate_id,
        "outcome_session": outcome.session_id,
        "since": since,
    }
    upper_clause = ""
    if until is not None:
        upper_clause = " AND created_at <= :until"
        params["until"] = until
    row = database.execute(
        "WITH RECURSIVE "
        "seed_sessions(session_id) AS ("
        "  SELECT :outcome_session "
        "  UNION SELECT session_id FROM teammates WHERE id = :tid "
        "  UNION SELECT code_session_id FROM teammate_code_runs WHERE teammate_id = :tid "
        "  UNION SELECT session_id FROM code_sessions WHERE teammate_id = :tid"
        "), "
        "seed_tasks(id, session_id) AS ("
        "  SELECT id, session_id FROM tasks "
        "  WHERE session_id IN (SELECT session_id FROM seed_sessions) "
        "  UNION "
        "  SELECT t.id, t.session_id FROM tasks t "
        "  JOIN teammate_code_runs cr ON cr.code_task_id = t.id WHERE cr.teammate_id = :tid "
        "  UNION "
        "  SELECT t.id, t.session_id FROM tasks t "
        "  JOIN execution_cards ec ON ec.task_id = t.id "
        "  JOIN routines r ON r.id = ec.routine_id WHERE r.teammate_id = :tid "
        "  UNION "
        "  SELECT t.id, t.session_id FROM tasks t "
        "  JOIN routine_runs rr ON rr.task_id = t.id "
        "  JOIN routines r ON r.id = rr.routine_id WHERE r.teammate_id = :tid"
        "), "
        "tree_tasks(id, session_id) AS ("
        "  SELECT id, session_id FROM seed_tasks "
        "  UNION "
        "  SELECT t.id, t.session_id FROM tasks t JOIN tree_tasks tt ON t.parent_id = tt.id"
        "), "
        "tree_sessions(session_id) AS ("
        "  SELECT session_id FROM seed_sessions "
        "  UNION "
        "  SELECT session_id FROM tree_tasks"
        ") "
        "SELECT "
        "  (SELECT COALESCE(SUM(cost_usd), 0.0) FROM usage "
        "   WHERE session_id IN (SELECT session_id FROM tree_sessions) "
        f"   AND created_at >= :since{upper_clause}) "
        "  + (SELECT COALESCE(SUM(COALESCE(actual_usd, amount)), 0.0) FROM call_allowances "
        f"   WHERE task_id IN (SELECT id FROM tree_tasks) AND created_at >= :since{upper_clause} "
        "   AND (status IN ('reserved', 'uncertain') OR (status = 'billed' AND kind != 'model')))",
        params,
    ).fetchone()
    return round(float(row[0]) if row is not None and row[0] is not None else 0.0, 6)


def spend_for_outcome(
    database: sqlite3.Connection, outcome: Outcome, *, now: float
) -> OutcomeSpend:
    """Compute lifetime and current-period full-tree USD spend for `outcome`."""
    origin = outcome.started_at if outcome.started_at is not None else outcome.created_at
    until: float | None = (
        (outcome.completed_at if outcome.completed_at is not None else outcome.updated_at)
        if outcome.status in TERMINAL_STATUSES
        else None
    )
    total_spent = _tree_spend_since(database, outcome, since=origin, until=until)
    if outcome.budget_period == "monthly":
        anchor = until if until is not None else now
        period_start = max(origin, _month_start_utc(anchor))
        period_spent = _tree_spend_since(database, outcome, since=period_start, until=until)
    else:
        period_spent = total_spent
    limit_usd = outcome.budget_usd if outcome.budget_period != "none" else None
    exceeded = limit_usd is not None and limit_usd > 0 and period_spent >= limit_usd
    return OutcomeSpend(
        period=outcome.budget_period,
        limit_usd=limit_usd,
        period_spent_usd=period_spent,
        total_spent_usd=total_spent,
        exceeded=exceeded,
    )


def latest_reading_value(database: sqlite3.Connection, outcome_id: str) -> float | None:
    """Return the latest non-deleted reading value for `outcome_id`, or None."""
    row = database.execute(
        "SELECT value FROM teammate_outcome_readings "
        "WHERE outcome_id = ? AND deleted = 0 "
        "ORDER BY observed_at DESC, created_at DESC, rowid DESC LIMIT 1",
        (outcome_id,),
    ).fetchone()
    return float(row[0]) if row is not None else None


def check_budget_pause(
    database: sqlite3.Connection, teammate_id: str, *, now: float
) -> Outcome | None:
    """Transition a running Outcome to `paused_budget` if its full-tree spend reached the cap."""
    row = database.execute(
        f"SELECT {_OUTCOME_COLUMNS} FROM teammate_outcomes "
        "WHERE teammate_id = ? AND deleted = 0 AND status = 'running' "
        "ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (teammate_id,),
    ).fetchone()
    if row is None:
        return None
    active = outcome_from_row(row)
    spend = spend_for_outcome(database, active, now=now)
    if not spend.exceeded:
        return None
    with transaction(database):
        changed = database.execute(
            "UPDATE teammate_outcomes SET status = 'paused_budget', updated_at = ? "
            "WHERE id = ? AND status = 'running'",
            (now, active.id),
        ).rowcount
    if changed == 0:
        return None
    refreshed = database.execute(
        f"SELECT {_OUTCOME_COLUMNS} FROM teammate_outcomes WHERE id = ? AND deleted = 0",
        (active.id,),
    ).fetchone()
    return outcome_from_row(refreshed) if refreshed is not None else None


def active_summary_by_teammate(
    database: sqlite3.Connection, *, now: float
) -> dict[str, OutcomeSummary]:
    """Return active Outcome summaries keyed by `teammate_id` for roster rendering."""
    rows = database.execute(
        f"SELECT {_OUTCOME_COLUMNS} FROM teammate_outcomes "
        "WHERE deleted = 0 AND status NOT IN ('completed', 'stopped') "
        "ORDER BY updated_at DESC, created_at DESC, rowid DESC"
    ).fetchall()
    summaries: dict[str, OutcomeSummary] = {}
    for row in rows:
        outcome = outcome_from_row(row)
        if outcome.teammate_id in summaries:
            continue
        summaries[outcome.teammate_id] = OutcomeSummary(
            outcome=outcome,
            latest_value=latest_reading_value(database, outcome.id),
            spend=spend_for_outcome(database, outcome, now=now),
        )
    return summaries
