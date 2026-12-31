"""End-to-end WebSocket RPC, prompt freshness, and routine loop tests for Teammate Outcomes."""

from __future__ import annotations

from contextlib import closing

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.harness.teammate_prompt import teammate_block, teammate_context_now
from atlas.store import db, routines, sessions, tasks, teammate_outcomes
from atlas.store.teammate_outcomes import (
    MetricProposalOptions,
    NewReading,
    OutcomeTask,
    PlanProposalOptions,
)
from tests.api.loop_passes import engine_acted
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

T0 = 1_798_000_000.0


def _reply_text(fake_openai: FakeOpenAI, text: str, call_id: str) -> None:
    fake_openai.reply(
        ToolCall("SendToUser", {"type": "text", "content": text, "end_turn": True}, call_id=call_id)
    )


def _seed_plan_proposal(outcome_id: str) -> int:
    with closing(db.connect()) as database:
        teammate_outcomes.record_readings(
            database,
            outcome_id,
            [NewReading(observed_at=T0 - 604800, value=10.0, note="Last week")],
            now=T0 + 5,
        )
        _, plan_card = teammate_outcomes.propose_plan(
            database,
            outcome_id,
            PlanProposalOptions(
                target=20.0,
                budget_period="lifetime",
                budget_usd=15.0,
                tasks=[
                    OutcomeTask(
                        title="Refresh outbound sequence",
                        expected_effect="+6 demos",
                        estimated_usd=4.0,
                    )
                ],
            ),
            now=T0 + 10,
        )
    return plan_card.revision


def _seed_spend(session_id: str, cost_usd: float, created_at: float) -> None:
    with closing(db.connect()) as database:
        database.execute(
            "INSERT INTO usage (session_id, task, model, input_tokens, cached_tokens, "
            "cache_write_tokens, output_tokens, reasoning_tokens, cost_usd, created_at) "
            "VALUES (?, 'run', 'gpt-5', 100, 0, 0, 50, 0, ?, ?)",
            (session_id, cost_usd, created_at),
        )
        database.commit()


def _seed_completed_routine_run(routine_id: str, session_id: str, result: str, at: float) -> None:
    with closing(db.connect()) as database:
        sessions.create_session(database, session_id, source="job", model="gpt-5", now=at)
        msg_id = sessions.add_message(
            database, session_id, sessions.Message(role="user", content="Count bugs"), now=at
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=msg_id,
            instruction="Count bugs",
            trigger="routine",
            toolset="routine",
            owner="test",
            now=at,
        )
        tasks.finish(database, task, "completed", now=at + 1, result=result)
        database.execute(
            "INSERT INTO execution_cards (task_id, routine_id, title, scheduled_at, origin_kind) "
            "VALUES (?, ?, 'Daily bug count', ?, 'routine')",
            (task.id, routine_id, at),
        )
        database.commit()


def test_outcome_ws_rpcs_start_track_and_approve(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    assert primary["active_outcome"] is None

    _reply_text(fake_openai, "Let's track weekly qualified demos.", "call-start-reply")
    started = rpc.call(
        "teammate.outcome_start",
        {
            "request_key": "out-start-1",
            "teammate_id": primary["id"],
            "goal": "Double weekly qualified demos to 20",
        },
    )
    assert started["started"] is True
    assert started["task_id"]

    with closing(db.connect()) as database:
        outcome, metric_card = teammate_outcomes.propose_metric(
            database,
            primary["id"],
            primary["session_id"],
            MetricProposalOptions(
                metric_name="Weekly qualified demos",
                title="Double qualified demos",
                goal="Reach 20 demos/week",
                unit="demos",
                cadence="weekly",
                direction="up",
            ),
            now=T0,
        )

    fetched = rpc.call("teammate.outcome_get", {"teammate_id": primary["id"]})
    assert fetched["outcome"]["id"] == outcome.id
    assert fetched["cards"][0]["id"] == metric_card.id
    assert rpc.call("teammate.get", {"id": primary["id"]})["teammate"]["active_outcome"][
        "has_pending_approval"
    ]

    _reply_text(fake_openai, "Scoping baseline and ROI tasks.", "call-track-reply")
    tracked = rpc.call(
        "teammate.outcome_answer_metric",
        {"request_key": "out-track-1", "outcome_id": outcome.id, "answer": "track"},
    )
    assert tracked["result"] == "approved"
    assert tracked["outcome"]["status"] == "scoping"

    plan_rev = _seed_plan_proposal(outcome.id)
    _reply_text(fake_openai, "Plan approved, starting top ROI task.", "call-approve-reply")
    approved = rpc.call(
        "teammate.outcome_decide_plan",
        {
            "request_key": "out-decide-1",
            "outcome_id": outcome.id,
            "revision": plan_rev,
            "decision": "approve",
            "budget_period": "lifetime",
            "budget_usd": 5.0,
        },
    )
    assert approved["result"] == "approved"
    assert approved["outcome"]["status"] == "running"
    assert approved["outcome"]["budget_usd"] == 5.0

    stale = rpc.call(
        "teammate.outcome_decide_plan",
        {
            "request_key": "out-decide-stale",
            "outcome_id": outcome.id,
            "revision": plan_rev,
            "decision": "approve",
        },
    )
    assert stale["result"] == "superseded"


def test_outcome_decide_plan_budget_override_persists_on_resolved_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    with closing(db.connect()) as database:
        outcome, _ = teammate_outcomes.propose_metric(
            database,
            primary["id"],
            primary["session_id"],
            MetricProposalOptions(
                metric_name="Qualified first meetings",
                title="Book 15 first meetings",
                unit="meetings",
                baseline=4.0,
            ),
            now=T0,
        )
        teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 1)
        _, plan_card = teammate_outcomes.propose_plan(
            database,
            outcome.id,
            PlanProposalOptions(target=15.0, budget_period="monthly", budget_usd=20.0),
            now=T0 + 2,
        )

    _reply_text(fake_openai, "Approved with $25 lifetime cap.", "call-approve-override")
    decided = rpc.call(
        "teammate.outcome_decide_plan",
        {
            "request_key": "out-override-1",
            "outcome_id": outcome.id,
            "revision": plan_card.revision,
            "decision": "approve",
            "budget_period": "lifetime",
            "budget_usd": 25.0,
        },
    )
    assert decided["result"] == "approved"

    fetched = rpc.call("teammate.outcome_get", {"teammate_id": primary["id"]})
    assert fetched["outcome"]["budget_period"] == "lifetime"
    assert fetched["outcome"]["budget_usd"] == 25.0
    resolved_card = next(card for card in fetched["cards"] if card["id"] == plan_card.id)
    assert resolved_card["state"] == "approved"
    assert resolved_card["budget_period"] == "lifetime"
    assert resolved_card["budget_usd"] == 25.0


def test_outcome_ws_rpcs_budget_resume_list_and_stop(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    with closing(db.connect()) as database:
        outcome, _ = teammate_outcomes.propose_metric(
            database,
            primary["id"],
            primary["session_id"],
            MetricProposalOptions(metric_name="Weekly demos", direction="up"),
            now=T0,
        )
        teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 1)
        _, card = teammate_outcomes.propose_plan(
            database,
            outcome.id,
            PlanProposalOptions(target=20.0, budget_period="lifetime", budget_usd=5.0),
            now=T0 + 2,
        )
        approved = teammate_outcomes.decide_plan(
            database,
            outcome.id,
            teammate_outcomes.PlanDecisionOptions(revision=card.revision, decision="approve"),
            now=T0 + 3,
        ).outcome
    assert approved.started_at is not None

    _seed_spend(primary["session_id"], 6.0, approved.started_at + 1)
    after_spend = rpc.call("teammate.outcome_get", {"teammate_id": primary["id"]})
    assert after_spend["outcome"]["status"] == "paused_budget"
    assert after_spend["outcome"]["spend"]["exceeded"] is True

    _reply_text(fake_openai, "Budget raised, resuming Outcome.", "call-resume-reply")
    resumed = rpc.call(
        "teammate.outcome_update_budget",
        {
            "request_key": "out-budget-1",
            "outcome_id": outcome.id,
            "budget_period": "lifetime",
            "budget_usd": 20.0,
        },
    )
    assert resumed["resumed"] is True
    assert resumed["outcome"]["status"] == "running"
    assert len(rpc.call("teammate.outcome_list", {"teammate_id": primary["id"]})["outcomes"]) == 1

    ended = rpc.call(
        "teammate.outcome_stop",
        {"request_key": "out-stop-1", "outcome_id": outcome.id, "mode": "complete"},
    )
    assert ended["outcome"]["status"] == "completed"
    after_end = rpc.call("teammate.outcome_get", {"teammate_id": primary["id"]})
    assert after_end["outcome"] is None
    assert after_end["recent"][0]["status"] == "completed"

    with pytest.raises(RpcError) as missing_err:
        rpc.call("teammate.outcome_get", {"teammate_id": "tm_missing"})
    assert missing_err.value.code == RpcErrorCode.INVALID_PARAMS


def test_active_outcome_prompt_injection_and_freshness(rpc: Rpc) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    with closing(db.connect()) as database:
        before = teammate_block(database, primary["session_id"])
        assert "## Active Outcome" not in before
        assert "TeammateOutcome" in before
        assert "teammate-outcomes" in before

        outcome, _ = teammate_outcomes.propose_metric(
            database,
            primary["id"],
            primary["session_id"],
            MetricProposalOptions(
                metric_name="Build time",
                title="Cut CI build time",
                unit="s",
                direction="down",
                baseline=300.0,
            ),
            now=T0,
        )
        teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 1)
        teammate_outcomes.record_readings(
            database, outcome.id, [NewReading(observed_at=T0 + 2, value=260.0)], now=T0 + 2
        )
        teammate_outcomes.set_tasks(
            database,
            outcome.id,
            [OutcomeTask(title="Cache wheel builds", expected_effect="-40s", estimated_usd=3.0)],
            now=T0 + 3,
        )

        after = teammate_block(database, primary["session_id"])
        assert "## Active Outcome" in after
        assert "Cut CI build time" in after
        assert "baseline 300s | latest 260s" in after
        assert "Cache wheel builds" in after

        refresh = teammate_context_now(database, primary["session_id"], before)
        assert "## Active Outcome" in refresh
        assert teammate_context_now(database, primary["session_id"], after) == ""


def test_routine_delivery_appends_outcome_loop_and_pauses_on_budget_cap(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]

    with closing(db.connect()) as database:
        outcome, _ = teammate_outcomes.propose_metric(
            database,
            primary["id"],
            primary["session_id"],
            MetricProposalOptions(metric_name="Open bugs", direction="down"),
            now=T0,
        )
        teammate_outcomes.answer_metric(database, outcome.id, "track", now=T0 + 1)
        _, card = teammate_outcomes.propose_plan(
            database,
            outcome.id,
            PlanProposalOptions(target=5.0, budget_period="lifetime", budget_usd=10.0),
            now=T0 + 2,
        )
        teammate_outcomes.decide_plan(
            database,
            outcome.id,
            teammate_outcomes.PlanDecisionOptions(revision=card.revision, decision="approve"),
            now=T0 + 3,
        )
        routine = routines.save(
            database,
            routine_id=None,
            name="Daily bug count",
            instruction="Count open bugs.",
            schedule="0 9 * * *",
            timezone="UTC",
            enabled=True,
            next_at=T0 + 86400,
            now=T0 + 4,
        )
        routines.bind_teammate(database, routine.id, primary["id"], primary["session_id"])

    _seed_completed_routine_run(routine.id, "routine-run-1", "Found 12 open bugs.", T0 + 10)
    _reply_text(fake_openai, "Recorded 12 bugs and continuing.", "call-loop-1")
    engine_acted(fake_openai)
    with closing(db.connect()) as database:
        notes = [
            m.content
            for m in sessions.active_messages(database, primary["session_id"])
            if "[BackgroundTaskCompletion]" in m.content
        ]
        assert any("record a fresh reading with TeammateOutcome" in n for n in notes)

    _seed_spend(primary["session_id"], 12.0, T0 + 15)
    _seed_completed_routine_run(routine.id, "routine-run-2", "Found 11 open bugs.", T0 + 20)
    _reply_text(fake_openai, "Budget cap hit, pausing Outcome.", "call-loop-2")
    engine_acted(fake_openai)
    with closing(db.connect()) as database:
        updated_outcome = teammate_outcomes.get_outcome(database, outcome.id)
        assert updated_outcome is not None
        assert updated_outcome.status == "paused_budget"
        notes2 = [
            m.content
            for m in sessions.active_messages(database, primary["session_id"])
            if "[BackgroundTaskCompletion]" in m.content
        ]
        assert any("reached its budget cap" in n and "paused_budget" in n for n in notes2)
