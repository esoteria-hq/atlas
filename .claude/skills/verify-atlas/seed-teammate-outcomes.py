"""Seed a verify-atlas run with deterministic Teammate Outcome states so every Outcome UI view
(proposed metric card, pending plan card, running chart + spend, paused_budget cap, and superseded
stale proposal diff) can be driven without a live model key.

Usage, from the repo root (then `$V reload` and open the Teammate in the rail):

    ATLAS_HOME=.verify/<run>/home uv run python \
        .claude/skills/verify-atlas/seed-teammate-outcomes.py --mode running [--teammate-id <id>]

Modes:
    proposed  Pending metric proposal card in chat (`status="proposed"`).
    plan      Approved metric + 4 readings + pending plan approval card (`awaiting_approval`).
    running   Approved plan (`running`) + 6 readings + spend + 1 past completed Outcome.
    paused    Running Outcome whose full-tree spend exceeded its lifetime cap (`paused_budget`).
    stale     Superseded rev-2 plan card plus pending rev-3 change card showing previous diff.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

from atlas import config
from atlas.store import db, sessions, tasks, teammate_outcomes, teammates
from atlas.store.teammate_outcomes import (
    MetricProposalOptions,
    NewReading,
    OutcomeTask,
    PlanDecisionOptions,
    PlanProposalOptions,
)

# Never write test seed data into the developer's live ~/.atlas profile.
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

DAY = 86_400


def _clear_outcomes(database: sqlite3.Connection, teammate_id: str) -> None:
    database.execute("DELETE FROM teammate_outcome_cards WHERE teammate_id = ?", (teammate_id,))
    database.execute(
        "DELETE FROM teammate_outcome_readings WHERE outcome_id IN "
        "(SELECT id FROM teammate_outcomes WHERE teammate_id = ?)",
        (teammate_id,),
    )
    database.execute("DELETE FROM teammate_outcomes WHERE teammate_id = ?", (teammate_id,))


def _insert_chat_turn(
    database: sqlite3.Connection,
    session_id: str,
    user_text: str,
    reply_text: str,
    *,
    now: float,
) -> None:
    asked = sessions.add_message(database, session_id, sessions.Message("user", user_text), now=now)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=asked,
        instruction=user_text,
        trigger="chat",
        toolset="chat",
        owner="seed",
        now=now,
    )
    call_id = f"seed-out-{uuid.uuid4().hex[:8]}"
    arguments = json.dumps({"content": reply_text, "end_turn": True})
    result = json.dumps({"sent": True, "turn": "ended"})
    sessions.add_message(
        database,
        session_id,
        sessions.Message(
            "assistant",
            "",
            tool_calls=[sessions.ToolCall(call_id, "SendToUser", arguments)],
            display_metadata=sessions.DisplayMetadata(private=True),
        ),
        now=now + 0.5,
        task_id=task.id,
    )
    tasks.start_step(database, task, call_id, "SendToUser", arguments)
    tasks.complete_step(database, task, call_id, result)
    sessions.add_message(
        database,
        session_id,
        sessions.Message(
            "tool",
            result,
            tool_call_id=call_id,
            tool_name="SendToUser",
            display_metadata=sessions.DisplayMetadata(ok=True),
        ),
        now=now + 0.5,
        task_id=task.id,
    )
    tasks.finish(database, task, "completed", now=now + 1.0)


def _insert_usage(
    database: sqlite3.Connection, session_id: str, cost_usd: float, *, created_at: float
) -> None:
    database.execute(
        "INSERT INTO usage (session_id, task, model, input_tokens, cached_tokens, "
        "cache_write_tokens, output_tokens, reasoning_tokens, cost_usd, created_at) "
        "VALUES (?, 'run', ?, 1200, 0, 0, 600, 0, ?, ?)",
        (session_id, config.language_model().model, cost_usd, created_at),
    )


def _seed_past_completed(
    database: sqlite3.Connection, member: teammates.Teammate, *, now: float
) -> None:
    past, _ = teammate_outcomes.propose_metric(
        database,
        member.id,
        member.session_id,
        MetricProposalOptions(
            metric_name="Unanswered inbound leads",
            title="Clear unanswered inbound leads",
            goal="Keep unanswered inbound leads under 3 per day",
            unit="leads",
            cadence="daily",
            direction="down",
            baseline=14,
        ),
        now=now - 14 * DAY,
    )
    teammate_outcomes.answer_metric(database, past.id, "track", now=now - 14 * DAY + 60)
    teammate_outcomes.propose_plan(
        database,
        past.id,
        PlanProposalOptions(target=2, budget_period="lifetime", budget_usd=10.0),
        now=now - 14 * DAY + 120,
    )
    teammate_outcomes.decide_plan(
        database,
        past.id,
        PlanDecisionOptions(revision=2, decision="approve"),
        now=now - 14 * DAY + 180,
    )
    teammate_outcomes.record_readings(
        database,
        past.id,
        [
            NewReading(observed_at=now - 14 * DAY, value=14, note="Baseline"),
            NewReading(observed_at=now - 10 * DAY, value=5, note="Auto-triage active"),
            NewReading(observed_at=now - 7 * DAY, value=2, note="Target met"),
        ],
        now=now - 7 * DAY,
    )
    teammate_outcomes.direct_end(database, past.id, mode="complete", now=now - 7 * DAY + 60)
    database.execute("DELETE FROM teammate_outcome_cards WHERE outcome_id = ?", (past.id,))


def _default_tasks(mode: str) -> list[OutcomeTask]:
    active = mode in ("running", "paused")
    return [
        OutcomeTask(
            title="Follow up warm inbound replies",
            expected_effect="+5 first meetings from recent demo requests",
            estimated_usd=3.5,
            status="done" if active else "todo",
        ),
        OutcomeTask(
            title="Re-engage stalled Q4 prospects",
            expected_effect="+4 first meetings from 30-day quiet threads",
            estimated_usd=4.5,
            status="working" if active else "todo",
        ),
        OutcomeTask(
            title="Send tailored calendar links to webinar signups",
            expected_effect="+3 first meetings from high-intent attendees",
            estimated_usd=3.0,
            status="todo",
        ),
    ]


def _seed_plan_proposal(
    database: sqlite3.Connection,
    outcome_id: str,
    mode: str,
    tasks_plan: list[OutcomeTask],
    *,
    now: float,
) -> teammate_outcomes.Outcome:
    teammate_outcomes.answer_metric(database, outcome_id, "track", now=now - 28)
    teammate_outcomes.record_readings(
        database,
        outcome_id,
        [
            NewReading(observed_at=now - 6 * DAY, value=2.0, note="4 weeks ago"),
            NewReading(observed_at=now - 5 * DAY, value=3.0, note="3 weeks ago"),
            NewReading(observed_at=now - 4 * DAY, value=4.0, note="Baseline"),
            NewReading(observed_at=now - 3 * DAY, value=5.0, note="Last week"),
        ],
        now=now - 27,
    )
    teammate_outcomes.set_info(
        database, outcome_id, "Measured from confirmed intro calendar invites", now=now - 26
    )
    outcome, _ = teammate_outcomes.propose_plan(
        database,
        outcome_id,
        PlanProposalOptions(
            title="Book 15 first meetings this month",
            goal="Book 15 qualified first meetings this month",
            target=15.0,
            budget_period="lifetime" if mode == "paused" else "monthly",
            budget_usd=5.0 if mode == "paused" else 20.0,
            tasks=tasks_plan,
            note="Prioritized by fastest reply-to-meeting conversion.",
        ),
        now=now - 25,
    )
    return outcome


def _seed_stale_revisions(
    database: sqlite3.Connection,
    outcome_id: str,
    tasks_plan: list[OutcomeTask],
    *,
    now: float,
) -> teammate_outcomes.Outcome:
    teammate_outcomes.decide_plan(
        database,
        outcome_id,
        PlanDecisionOptions(revision=2, decision="approve"),
        now=now - 24.5,
    )
    teammate_outcomes.propose_plan(
        database,
        outcome_id,
        PlanProposalOptions(
            title="Book 18 first meetings this month",
            goal="Book 18 qualified first meetings this month",
            target=18.0,
            budget_period="monthly",
            budget_usd=30.0,
            tasks=tasks_plan,
            kind="change",
            note="Initial raise before inbound review.",
        ),
        now=now - 24,
    )
    outcome, _ = teammate_outcomes.propose_plan(
        database,
        outcome_id,
        PlanProposalOptions(
            title="Book 20 first meetings this month",
            goal="Book 20 qualified first meetings this month across inbound and outbound",
            target=20.0,
            budget_period="monthly",
            budget_usd=35.0,
            tasks=tasks_plan,
            kind="change",
            note="Updated target and monthly cap after reviewing inbound volume.",
        ),
        now=now - 23,
    )
    return outcome


def _seed_running_or_paused(
    database: sqlite3.Connection,
    member: teammates.Teammate,
    outcome_id: str,
    mode: str,
    *,
    now: float,
) -> teammate_outcomes.Outcome:
    decided = teammate_outcomes.decide_plan(
        database,
        outcome_id,
        PlanDecisionOptions(revision=2, decision="approve"),
        now=now - 20,
    )
    outcome = decided.outcome
    teammate_outcomes.record_readings(
        database,
        outcome.id,
        [
            NewReading(observed_at=now - 2 * DAY, value=8.0, note="Inbound follow-ups"),
            NewReading(observed_at=now - 1 * DAY, value=11.0, note="Stalled leads"),
        ],
        now=now - 18,
    )
    spend_cost = 5.40 if mode == "paused" else 4.25
    _insert_usage(database, member.session_id, spend_cost, created_at=now - 10)
    if mode == "paused":
        paused = teammate_outcomes.check_budget_pause(database, member.id, now=now - 5)
        if paused is not None:
            outcome = paused
    return outcome


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Teammate Outcome states for verify-atlas.")
    parser.add_argument(
        "--mode",
        choices=("proposed", "plan", "running", "paused", "stale"),
        default="running",
    )
    parser.add_argument("--teammate-id", default=None)
    args = parser.parse_args()

    now = time.time()
    tasks_plan = _default_tasks(args.mode)

    with closing(db.connect()) as database, db.transaction(database):
        member = (
            teammates.get_teammate(database, args.teammate_id)
            if args.teammate_id
            else teammates.ensure_primary(database, now=now)
        )
        if member is None:
            sys.exit(f"No teammate {args.teammate_id!r}.")
        _clear_outcomes(database, member.id)
        database.execute("DELETE FROM usage WHERE session_id = ?", (member.session_id,))

        if args.mode == "running":
            _seed_past_completed(database, member, now=now)

        _insert_chat_turn(
            database,
            member.session_id,
            "I want to work toward a new Outcome: Book 15 first meetings this month",
            "I measured your recent booking pace and prepared the next step below.",
            now=now - 30,
        )

        outcome, _ = teammate_outcomes.propose_metric(
            database,
            member.id,
            member.session_id,
            MetricProposalOptions(
                metric_name="Qualified first meetings",
                title="Book 15 first meetings this month",
                goal="Book 15 qualified first meetings this month",
                unit="meetings",
                cadence="weekly",
                direction="up",
                baseline=4.0,
            ),
            now=now - 29.5,
        )

        if args.mode in ("plan", "running", "paused", "stale"):
            outcome = _seed_plan_proposal(database, outcome.id, args.mode, tasks_plan, now=now)
        if args.mode == "stale":
            outcome = _seed_stale_revisions(database, outcome.id, tasks_plan, now=now)
        if args.mode in ("running", "paused"):
            outcome = _seed_running_or_paused(database, member, outcome.id, args.mode, now=now)

        cards = teammate_outcomes.list_cards(database, member.id, session_id=member.session_id)

    print(
        json.dumps(
            {
                "mode": args.mode,
                "teammate_id": member.id,
                "session_id": member.session_id,
                "outcome_id": outcome.id,
                "status": outcome.status,
                "card_ids": [c.id for c in cards],
            }
        )
    )


if __name__ == "__main__":
    main()
