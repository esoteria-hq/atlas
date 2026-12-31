"""Store-level tests for Teammate Outcomes lifecycle, concurrency, full-tree spend, and cleanup."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import date
from typing import cast

import pytest

from atlas.store import (
    code_sessions,
    db,
    routines,
    sessions,
    tasks,
    teammate_code_runs,
    teammate_outcomes,
    teammates,
)
from atlas.store.code_sessions import CodeSession
from atlas.store.forgetting import Forgetting, Stopping
from atlas.store.teammate_code_runs import NewCodeRun
from atlas.store.teammate_outcomes import (
    BudgetUpdateOptions,
    MetricProposalOptions,
    NewReading,
    OutcomeTask,
    PlanDecisionOptions,
    PlanProposalOptions,
    ReadingEditOptions,
)
from atlas.store.teammates import TeammateCreateOptions

T0 = 1_798_000_000.0  # 2026-12-23T17:46:40Z


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(db.connect()) as conn:
        yield conn


def _begin_task(
    database: sqlite3.Connection,
    session_id: str,
    instruction: str,
    *,
    trigger: str,
    toolset: str,
    now: float,
    parent_id: str | None = None,
) -> tasks.Task:
    msg_id = sessions.add_message(
        database, session_id, sessions.Message(role="user", content=instruction), now=now
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction=instruction,
        trigger=trigger,
        toolset=toolset,
        owner="test",
        parent_id=parent_id,
        now=now,
    )


def _make_teammate(database: sqlite3.Connection, name: str = "Aria") -> teammates.Teammate:
    teammates.ensure_primary(database, now=T0)
    return teammates.create_teammate(
        database,
        TeammateCreateOptions(name=name, label="Growth", description="Own retention."),
        now=T0,
    )


def _seed_readings_and_tasks(database: sqlite3.Connection, outcome_id: str) -> None:
    updated, inserted = teammate_outcomes.record_readings(
        database,
        outcome_id,
        [
            NewReading(observed_at=T0 - 86400, value=48.0, note="Yesterday"),
            NewReading(observed_at=T0 - 172800, value=42.5, note="Two days ago"),
            NewReading(observed_at=T0, value=50.0, note="Today"),
        ],
        now=T0 + 20,
    )
    assert len(inserted) == 3
    assert updated.baseline == 42.5
    readings = teammate_outcomes.list_readings(database, outcome_id)
    assert [r.value for r in readings] == [42.5, 48.0, 50.0]

    edited = teammate_outcomes.edit_reading(
        database,
        outcome_id,
        ReadingEditOptions(reading_id=readings[1].id, value=49.0, note="Corrected"),
        now=T0 + 25,
    )
    assert edited.updated_at == T0 + 25
    assert teammate_outcomes.list_readings(database, outcome_id)[1].value == 49.0

    teammate_outcomes.edit_reading(
        database,
        outcome_id,
        ReadingEditOptions(reading_id=readings[1].id, delete=True),
        now=T0 + 26,
    )
    assert [r.value for r in teammate_outcomes.list_readings(database, outcome_id)] == [42.5, 50.0]

    with_tasks = teammate_outcomes.set_tasks(
        database,
        outcome_id,
        [
            OutcomeTask(
                title="Fix signup drop-off",
                expected_effect="+10% activation",
                estimated_usd=4.5,
                status="todo",
            ),
            OutcomeTask(
                title="Add checklist nudge",
                expected_effect="+5% activation",
                estimated_usd=2.0,
                status="todo",
            ),
        ],
        now=T0 + 30,
    )
    assert len(with_tasks.tasks) == 2
    assert with_tasks.tasks[0].estimated_usd == 4.5

    long_info = "x" * 150
    with_info = teammate_outcomes.set_info(database, outcome_id, f"  {long_info}  ", now=T0 + 31)
    assert len(with_info.info) == teammate_outcomes.MAX_INFO_CHARS


def test_outcome_full_lifecycle_readings_tasks_and_single_active_guard(
    database: sqlite3.Connection,
) -> None:
    member = _make_teammate(database)

    outcome, metric_card = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(
            metric_name="Activation rate",
            title="Lift onboarding activation",
            goal="Raise 7-day activation to 65%",
            unit="%",
            cadence="daily",
            direction="up",
        ),
        now=T0,
    )
    assert outcome.status == "proposed"
    assert outcome.revision == 1
    assert outcome.baseline is None
    assert metric_card.kind == "metric"
    assert metric_card.state == "pending"

    with pytest.raises(ValueError, match="already has an active Outcome"):
        teammate_outcomes.propose_metric(
            database,
            member.id,
            member.session_id,
            MetricProposalOptions(metric_name="Duplicate KPI"),
            now=T0 + 1,
        )

    with pytest.raises(ValueError, match="Confirm tracking"):
        teammate_outcomes.propose_plan(
            database, outcome.id, PlanProposalOptions(target=65.0), now=T0 + 2
        )

    tracked = teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 10)
    assert tracked.status == "approved"
    assert tracked.outcome.status == "scoping"

    repeat = teammate_outcomes.answer_metric(database, outcome.id, "dismiss", now=T0 + 11)
    assert repeat.status == "already_resolved"
    assert repeat.outcome.status == "scoping"

    _seed_readings_and_tasks(database, outcome.id)

    planned, plan_card = teammate_outcomes.propose_plan(
        database,
        outcome.id,
        PlanProposalOptions(
            target=65.0,
            budget_period="monthly",
            budget_usd=30.0,
            note="Prioritized by impact per dollar.",
        ),
        now=T0 + 40,
    )
    assert planned.status == "awaiting_approval"
    assert planned.revision == 2
    assert planned.pending_approval is not None
    assert planned.pending_approval.previous is None
    assert plan_card.kind == "plan"
    assert plan_card.revision == 2
    assert plan_card.state == "pending"
    assert plan_card.snapshot["previous"] is None

    approved = teammate_outcomes.decide_plan(
        database,
        outcome.id,
        PlanDecisionOptions(
            revision=2,
            decision="approve",
            budget_period="lifetime",
            budget_usd=25.0,
        ),
        now=T0 + 50,
    )
    assert approved.status == "approved"
    assert approved.outcome.status == "running"
    assert approved.outcome.target == 65.0
    assert approved.outcome.budget_period == "lifetime"
    assert approved.outcome.budget_usd == 25.0
    assert approved.outcome.started_at == T0 + 50
    assert approved.outcome.pending_approval is None
    resolved_plan = next(
        card
        for card in teammate_outcomes.list_cards(database, member.id)
        if card.id == plan_card.id
    )
    assert resolved_plan.state == "approved"
    assert resolved_plan.snapshot["budget_period"] == "lifetime"
    assert resolved_plan.snapshot["budget_usd"] == 25.0


def test_versioned_cards_supersede_and_running_proposals_keep_running(
    database: sqlite3.Connection,
) -> None:
    member = _make_teammate(database, name="Milo")
    outcome, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(metric_name="P95 latency", unit="ms", direction="down", baseline=420),
        now=T0,
    )
    teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 1)

    v2, card2 = teammate_outcomes.propose_plan(
        database, outcome.id, PlanProposalOptions(target=200.0, budget_period="none"), now=T0 + 2
    )
    v3, card3 = teammate_outcomes.propose_plan(
        database,
        outcome.id,
        PlanProposalOptions(target=150.0, budget_period="lifetime", budget_usd=20.0),
        now=T0 + 3,
    )
    assert v2.revision == 2
    assert v3.revision == 3
    cards = {c.id: c for c in teammate_outcomes.list_cards(database, member.id)}
    assert cards[card2.id].state == "superseded"
    assert cards[card3.id].state == "pending"

    stale = teammate_outcomes.decide_plan(
        database, outcome.id, PlanDecisionOptions(revision=2, decision="approve"), now=T0 + 4
    )
    assert stale.status == "superseded"
    assert stale.outcome.status == "awaiting_approval"

    approved = teammate_outcomes.decide_plan(
        database, outcome.id, PlanDecisionOptions(revision=3, decision="approve"), now=T0 + 5
    )
    assert approved.status == "approved"
    assert approved.outcome.status == "running"

    budget_prop, budget_card = teammate_outcomes.propose_plan(
        database,
        outcome.id,
        PlanProposalOptions(budget_period="lifetime", budget_usd=40.0),
        now=T0 + 10,
    )
    assert budget_prop.status == "running"
    assert budget_card.kind == "budget"
    assert budget_prop.pending_approval is not None
    assert budget_prop.pending_approval.previous is not None
    assert budget_prop.pending_approval.previous.budget_usd == 20.0

    change_prop, change_card = teammate_outcomes.propose_plan(
        database,
        outcome.id,
        PlanProposalOptions(target=120.0, goal="Tighter SLA"),
        now=T0 + 11,
    )
    assert change_prop.status == "running"
    assert change_card.kind == "change"
    assert change_prop.pending_approval is not None
    assert change_prop.pending_approval.previous is not None
    assert change_prop.pending_approval.previous.target == 150.0

    declined = teammate_outcomes.decide_plan(
        database,
        outcome.id,
        PlanDecisionOptions(revision=change_card.revision, decision="decline"),
        now=T0 + 12,
    )
    assert declined.status == "declined"
    assert declined.outcome.status == "running"
    assert declined.outcome.target == 150.0

    comp_out, comp_card = teammate_outcomes.propose_complete(
        database, outcome.id, note="P95 dropped to 140ms.", now=T0 + 20
    )
    assert comp_card.kind == "complete"
    assert comp_out.status == "running"

    done = teammate_outcomes.decide_plan(
        database,
        outcome.id,
        PlanDecisionOptions(revision=comp_card.revision, decision="approve"),
        now=T0 + 21,
    )
    assert done.status == "approved"
    assert done.outcome.status == "completed"
    assert done.outcome.completed_at == T0 + 21
    assert teammate_outcomes.get_active(database, member.id) is None


def test_stop_immediate_vs_confirmation_and_dismiss_frees_slot(
    database: sqlite3.Connection,
) -> None:
    member = _make_teammate(database, name="Nora")

    o1, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(metric_name="Bounce rate"),
        now=T0,
    )
    dismissed = teammate_outcomes.answer_metric(database, o1.id, "dismiss", now=T0 + 1)
    assert dismissed.status == "declined"
    assert dismissed.outcome.status == "stopped"
    assert teammate_outcomes.get_active(database, member.id) is None

    o2, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(metric_name="Reply rate"),
        now=T0 + 2,
    )
    teammate_outcomes.answer_metric(database, o2.id, "track", now=T0 + 3)
    stopped = teammate_outcomes.propose_stop(database, o2.id, now=T0 + 4)
    assert stopped.immediate is True
    assert stopped.card is None
    assert stopped.outcome.status == "stopped"

    o3, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(metric_name="Test coverage", unit="%"),
        now=T0 + 5,
    )
    teammate_outcomes.answer_metric(database, o3.id, "track", now=T0 + 6)
    _, plan_card = teammate_outcomes.propose_plan(
        database, o3.id, PlanProposalOptions(target=90.0), now=T0 + 7
    )
    teammate_outcomes.decide_plan(
        database,
        o3.id,
        PlanDecisionOptions(revision=plan_card.revision, decision="approve"),
        now=T0 + 8,
    )

    stop_req = teammate_outcomes.propose_stop(
        database, o3.id, note="Priorities changed.", now=T0 + 9
    )
    assert stop_req.immediate is False
    assert stop_req.card is not None
    assert stop_req.card.kind == "stop"
    assert stop_req.outcome.status == "running"

    ended = teammate_outcomes.direct_end(database, o3.id, mode="stop", now=T0 + 10)
    assert ended.status == "stopped"
    with pytest.raises(ValueError, match="already closed"):
        teammate_outcomes.direct_end(database, o3.id, mode="complete", now=T0 + 11)
    reloaded = teammate_outcomes.get_outcome(database, o3.id)
    assert reloaded is not None and reloaded.status == "stopped"
    cards = teammate_outcomes.list_cards(database, member.id)
    assert any(c.id == stop_req.card.id and c.state == "superseded" for c in cards)


def _insert_usage(
    database: sqlite3.Connection, session_id: str, cost_usd: float, created_at: float
) -> None:
    database.execute(
        "INSERT INTO usage (session_id, task, model, input_tokens, cached_tokens, "
        "cache_write_tokens, output_tokens, reasoning_tokens, cost_usd, created_at) "
        "VALUES (?, 'run', 'gpt-5', 100, 0, 0, 50, 0, ?, ?)",
        (session_id, cost_usd, created_at),
    )


def _seed_tree_spend(database: sqlite3.Connection, member: teammates.Teammate) -> None:
    _insert_usage(database, member.session_id, 99.0, T0 + 5)  # pre-start: excluded
    _insert_usage(database, member.session_id, 3.0, T0 + 20)

    code_sid = "code-session-1"
    sessions.create_session(database, code_sid, source="chat", model="gpt-5", now=T0 + 20)
    code_task = _begin_task(
        database, code_sid, "Fix error spikes", trigger="chat", toolset="code", now=T0 + 20
    )
    code_sessions.upsert(
        database,
        CodeSession(
            session_id=code_sid,
            workspace_root="/tmp/repo",
            device_id=None,
            branch="main",
            repo="repo",
            approval_mode="auto",
            model_override=None,
            updated_at=T0 + 20,
            teammate_id=member.id,
        ),
    )
    teammate_code_runs.record(
        database,
        NewCodeRun(code_session_id=code_sid, code_task_id=code_task.id, teammate_id=member.id),
        now=T0 + 20,
    )
    _insert_usage(database, code_sid, 2.5, T0 + 25)

    routine = routines.save(
        database,
        routine_id=None,
        name="Daily error check",
        instruction="Check error rate.",
        schedule="0 9 * * *",
        timezone="UTC",
        enabled=True,
        next_at=T0 + 86400,
        now=T0 + 20,
    )
    routines.bind_teammate(database, routine.id, member.id, member.session_id)
    routine_sid = "routine-session-1"
    sessions.create_session(database, routine_sid, source="job", model="gpt-5", now=T0 + 30)
    routine_task = _begin_task(
        database, routine_sid, "Run routine", trigger="routine", toolset="routine", now=T0 + 30
    )
    database.execute(
        "INSERT INTO execution_cards (task_id, routine_id, title, scheduled_at, origin_kind) "
        "VALUES (?, ?, 'Daily error check', ?, 'routine')",
        (routine_task.id, routine.id, T0 + 30),
    )
    sub_sid = "subagent-session-1"
    sessions.create_session(database, sub_sid, source="job", model="gpt-5", now=T0 + 31)
    _begin_task(
        database,
        sub_sid,
        "Subagent check",
        trigger="subagent",
        toolset="child",
        parent_id=routine_task.id,
        now=T0 + 31,
    )
    _insert_usage(database, routine_sid, 2.0, T0 + 32)
    _insert_usage(database, sub_sid, 1.5, T0 + 33)
    database.execute(
        "INSERT INTO call_allowances (id, task_id, amount, status, created_at, actual_usd, kind) "
        "VALUES ('ca-img', ?, 1.0, 'billed', ?, 1.25, 'image'), "
        "('ca-model', ?, 9.99, 'billed', ?, 9.99, 'model')",
        (routine_task.id, T0 + 34, routine_task.id, T0 + 35),
    )
    database.commit()


def test_full_tree_spend_budget_pause_and_resume(database: sqlite3.Connection) -> None:
    member = _make_teammate(database, name="Sora")
    outcome, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(metric_name="Error rate", unit="%", direction="down"),
        now=T0,
    )
    teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 1)
    _, plan_card = teammate_outcomes.propose_plan(
        database,
        outcome.id,
        PlanProposalOptions(target=0.5, budget_period="lifetime", budget_usd=10.0),
        now=T0 + 2,
    )
    approved = teammate_outcomes.decide_plan(
        database,
        outcome.id,
        PlanDecisionOptions(revision=plan_card.revision, decision="approve"),
        now=T0 + 10,
    ).outcome
    assert approved.started_at == T0 + 10

    _seed_tree_spend(database, member)

    spend = teammate_outcomes.spend_for_outcome(database, approved, now=T0 + 40)
    assert spend.total_spent_usd == pytest.approx(10.25)
    assert spend.period_spent_usd == pytest.approx(10.25)
    assert spend.exceeded is True

    paused = teammate_outcomes.check_budget_pause(database, member.id, now=T0 + 41)
    assert paused is not None
    assert paused.status == "paused_budget"

    resumed = teammate_outcomes.update_budget(
        database,
        approved.id,
        BudgetUpdateOptions(budget_period="lifetime", budget_usd=25.0),
        now=T0 + 42,
    )
    assert resumed.resumed is True
    assert resumed.outcome.status == "running"

    summaries = teammate_outcomes.active_summary_by_teammate(database, now=T0 + 43)
    assert member.id in summaries
    assert summaries[member.id].spend.total_spent_usd == pytest.approx(10.25)


def test_completed_and_stopped_outcomes_bound_spend_at_completion(
    database: sqlite3.Connection,
) -> None:
    member = _make_teammate(database, name="Tessa")
    outcome, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(metric_name="First meetings", unit="meetings", direction="up"),
        now=T0,
    )
    teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 1)
    _, plan_card = teammate_outcomes.propose_plan(
        database,
        outcome.id,
        PlanProposalOptions(target=15.0, budget_period="monthly", budget_usd=20.0),
        now=T0 + 2,
    )
    running = teammate_outcomes.decide_plan(
        database,
        outcome.id,
        PlanDecisionOptions(revision=plan_card.revision, decision="approve"),
        now=T0 + 10,
    ).outcome

    task = _begin_task(
        database,
        member.session_id,
        "Run outreach",
        trigger="chat",
        toolset="chat",
        now=T0 + 15,
    )
    _insert_usage(database, member.session_id, 4.25, T0 + 20)
    database.execute(
        "INSERT INTO call_allowances (id, task_id, amount, status, created_at, actual_usd, kind) "
        "VALUES ('ca-before', ?, 1.0, 'billed', ?, 1.25, 'image')",
        (task.id, T0 + 25),
    )
    database.commit()

    completed = teammate_outcomes.direct_end(database, running.id, mode="complete", now=T0 + 30)
    assert completed.status == "completed"
    assert completed.completed_at == T0 + 30

    _insert_usage(database, member.session_id, 17.5, T0 + 31)
    _insert_usage(database, member.session_id, 8.0, T0 + 20 * 86400)
    database.execute(
        "INSERT INTO call_allowances (id, task_id, amount, status, created_at, actual_usd, kind) "
        "VALUES ('ca-after', ?, 3.0, 'billed', ?, 3.0, 'image')",
        (task.id, T0 + 40),
    )
    database.commit()

    next_month_now = T0 + 35 * 86400
    spend = teammate_outcomes.spend_for_outcome(database, completed, now=next_month_now)
    assert spend.total_spent_usd == pytest.approx(5.5)
    assert spend.period_spent_usd == pytest.approx(5.5)

    second, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(metric_name="Bounce rate", unit="%", direction="down"),
        now=T0 + 100,
    )
    teammate_outcomes.answer_metric(database, second.id, "track", now=T0 + 101)
    _, second_plan = teammate_outcomes.propose_plan(
        database,
        second.id,
        PlanProposalOptions(target=10.0, budget_period="lifetime", budget_usd=10.0),
        now=T0 + 102,
    )
    teammate_outcomes.decide_plan(
        database,
        second.id,
        PlanDecisionOptions(revision=second_plan.revision, decision="approve"),
        now=T0 + 110,
    )
    _insert_usage(database, member.session_id, 2.0, T0 + 115)
    stopped = teammate_outcomes.direct_end(database, second.id, mode="stop", now=T0 + 120)
    _insert_usage(database, member.session_id, 9.0, T0 + 125)
    database.commit()

    stopped_spend = teammate_outcomes.spend_for_outcome(database, stopped, now=T0 + 200)
    assert stopped_spend.total_spent_usd == pytest.approx(2.0)
    assert stopped_spend.period_spent_usd == pytest.approx(2.0)


def test_initial_plan_omits_previous_and_approved_card_records_budget_override(
    database: sqlite3.Connection,
) -> None:
    member = _make_teammate(database, name="Lin")
    outcome, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(metric_name="Qualified demos", unit="demos", baseline=4.0),
        now=T0,
    )
    teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 1)

    v2, card2 = teammate_outcomes.propose_plan(
        database,
        outcome.id,
        PlanProposalOptions(target=15.0, budget_period="monthly", budget_usd=20.0),
        now=T0 + 2,
    )
    assert card2.kind == "plan"
    assert v2.pending_approval is not None
    assert v2.pending_approval.previous is None
    assert card2.snapshot["previous"] is None

    v3, card3 = teammate_outcomes.propose_plan(
        database,
        outcome.id,
        PlanProposalOptions(target=18.0, budget_period="monthly", budget_usd=20.0),
        now=T0 + 3,
    )
    assert card3.kind == "plan"
    assert v3.pending_approval is not None
    assert v3.pending_approval.previous is None
    assert card3.snapshot["previous"] is None

    decided = teammate_outcomes.decide_plan(
        database,
        outcome.id,
        PlanDecisionOptions(
            revision=card3.revision,
            decision="approve",
            budget_period="lifetime",
            budget_usd=25.0,
        ),
        now=T0 + 4,
    )
    assert decided.status == "approved"
    assert decided.outcome.budget_period == "lifetime"
    assert decided.outcome.budget_usd == 25.0

    cards = {card.id: card for card in teammate_outcomes.list_cards(database, member.id)}
    assert cards[card3.id].state == "approved"
    assert cards[card3.id].snapshot["budget_period"] == "lifetime"
    assert cards[card3.id].snapshot["budget_usd"] == 25.0


def test_delete_teammate_and_forget_everything_clean_up_outcomes(
    database: sqlite3.Connection,
) -> None:
    member = _make_teammate(database, name="Kai")
    outcome, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(metric_name="CSAT"),
        now=T0,
    )
    teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 1)
    teammate_outcomes.record_readings(
        database, outcome.id, [NewReading(observed_at=T0 + 2, value=4.2)], now=T0 + 2
    )

    teammates.delete_teammate(database, member.id, now=T0 + 10)
    assert teammate_outcomes.get_outcome(database, outcome.id) is None
    assert teammate_outcomes.list_readings(database, outcome.id) == []

    other = _make_teammate(database, name="Zoe")
    teammate_outcomes.propose_metric(
        database,
        other.id,
        other.session_id,
        MetricProposalOptions(metric_name="NPS"),
        now=T0 + 20,
    )
    teammates.FORGETTING[0].run(
        Forgetting(
            database=database,
            stopping=cast(Stopping, object()),
            now=T0 + 30,
            today=date(2026, 12, 23),
            profile="test",
        )
    )
    assert database.execute("SELECT COUNT(*) FROM teammate_outcomes").fetchone()[0] == 0
    assert database.execute("SELECT COUNT(*) FROM teammate_outcome_readings").fetchone()[0] == 0
    assert database.execute("SELECT COUNT(*) FROM teammate_outcome_cards").fetchone()[0] == 0
