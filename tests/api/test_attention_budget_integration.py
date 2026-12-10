"""Integration tests for attention budget across notifications, card attention, approvals,
Rounds, Coordinator, and CLI."""

from __future__ import annotations

import json
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from atlas import attention_command, config, paths
from atlas.api import coordinator
from atlas.approvals import approvals
from atlas.proactive import round_messages
from atlas.store import (
    action_reviews,
    attention_budget,
    coordinator_reports,
    notifications,
    sessions,
    tasks,
)
from atlas.store import (
    approvals as stored_approvals,
)
from atlas.store.db import connect, transaction
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock

NY = ZoneInfo("America/New_York")


def _at_ny(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=NY)


def _unasked_card(
    at: datetime,
    title: str,
    *,
    waiting_question: str | None = None,
    with_approval: bool = False,
) -> tuple[str, str | None]:
    now = at.timestamp()
    approval_id: str | None = None
    with closing(connect()) as database, transaction(database):
        session = uuid.uuid4().hex
        sessions.create_session(database, session, source="event", model="gpt", now=now)
        message = sessions.add_message(database, session, sessions.Message("user", "Look"), now=now)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction=f"Investigate {title}",
            trigger="event",
            toolset="proactive",
            owner="atlas",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,communication,shown_at) VALUES(?,NULL,?,?,'event','obs',1,?,?)",
            (task.id, title, now, f"Found update for {title}.", now),
        )
        if waiting_question is not None:
            call_id = uuid.uuid4().hex
            arguments = json.dumps(
                {"questions": [{"question": waiting_question, "options": ["Yes", "No"]}]}
            )
            database.execute(
                "INSERT INTO task_steps VALUES(?,?,'AskUserQuestion',?,'completed','{}')",
                (task.id, call_id, arguments),
            )
            database.execute(
                "UPDATE tasks SET status='waiting',wait_reason='answer' WHERE id=?", (task.id,)
            )
        else:
            tasks.finish(database, task, "completed", now=now, result=f"Summary for {title}.")
        if with_approval:
            card = stored_approvals.create_card(
                database,
                session_id=session,
                tool_call_id=uuid.uuid4().hex,
                connection_id=None,
                account="sam@example.com",
                kind="email.send",
                payload={"to": ["sam@example.com"], "subject": title, "body": "Hi"},
                summary=f"Send email: {title}",
                now=now,
            )
            approval_id = card.id
            action_reviews.bind(database, card.id, task)
    return task.id, approval_id


def test_strict_attention_budget_gates_notifications_and_urgent_bypasses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(notifications, "SETTLE", 0.0)
    paths.config_file().write_text(
        "timezone: America/New_York\n"
        "proactivity:\n"
        "  daily_notifications: 10\n"
        "  attention:\n"
        "    strict: true\n"
        "    max_unsolicited_per_24h: 1\n"
        "    unanswered_cooldown_days: 7\n"
        "    declined_cooldown_days: 7\n"
        "    unanswered_after_hours: 24\n"
        "    respect_working_hours: true\n"
    )
    clock = MovableClock(_at_ny(5, 22, 0).astimezone(UTC))

    # Outside working hours (10pm NY): blocked.
    late_id, _ = _unasked_card(clock.now, "Late evening offer", waiting_question="Send late?")
    with closing(connect()) as database:
        notifications.tell(database, late_id, "question", clock().timestamp())
        assert notifications.claim(database, "mac", None, clock().timestamp()) == []

    # Next morning inside working hours (10am NY): first unsolicited offer rings.
    clock.now = _at_ny(6, 10, 0).astimezone(UTC)
    first_id, _ = _unasked_card(clock.now, "Morning offer", waiting_question="Send morning?")
    with closing(connect()) as database:
        notifications.tell(database, first_id, "question", clock().timestamp())
        claimed = notifications.claim(database, "mac", None, clock().timestamp())
        assert [str(n["task_id"]) for n in claimed] == [first_id]
        notifications.acknowledge(database, "mac", [str(n["id"]) for n in claimed])

    # Two hours later: rolling 24h ceiling blocks second unsolicited offer.
    clock.now = _at_ny(6, 12, 0).astimezone(UTC)
    second_id, _ = _unasked_card(clock.now, "Second offer", waiting_question="Send second?")
    with closing(connect()) as database:
        notifications.tell(database, second_id, "question", clock().timestamp())
        assert notifications.claim(database, "mac", None, clock().timestamp()) == []

    # Urgent card bypasses both ceiling and cooldown.
    urgent_id, _ = _unasked_card(clock.now, "Urgent renewal", waiting_question="Sign today?")
    with closing(connect()) as database:
        notifications.urgent(database, urgent_id, "Contract expires at 5pm.", clock().timestamp())
        notifications.tell(database, urgent_id, "question", clock().timestamp())
        claimed = notifications.claim(database, "mac", None, clock().timestamp())
        assert [str(n["task_id"]) for n in claimed] == [urgent_id]
        notifications.acknowledge(database, "mac", [str(n["id"]) for n in claimed])

    # Day 2 (25h later) while first offer is still unanswered: 7-day cooldown blocks.
    clock.now = _at_ny(7, 11, 0).astimezone(UTC)
    day2_id, _ = _unasked_card(clock.now, "Day 2 nudge", waiting_question="Check again?")
    with closing(connect()) as database:
        notifications.tell(database, day2_id, "question", clock().timestamp())
        assert notifications.claim(database, "mac", None, clock().timestamp()) == []


def test_dismiss_suppresses_topic_and_bring_back_reopens_and_approve_clears_unanswered(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    clock.now = _at_ny(5, 10, 0).astimezone(UTC)

    # Dismissing an unsolicited card suppresses its topic and blocks a repeat card on that topic.
    first_id, _ = _unasked_card(clock.now, "Weekly CRM hygiene")
    assert rpc.call("execution.attention", {"task_id": first_id, "action": "dismiss"})["accepted"]
    with closing(connect()) as database:
        topics = attention_budget.suppressed_topics(database)
        assert [t.topic_key for t in topics] == ["topic:weekly-crm-hygiene"]
        repeat_id, _ = _unasked_card(clock.now + timedelta(days=10), "Weekly CRM hygiene")
        assert not notifications.may_ring(
            database, repeat_id, (clock.now + timedelta(days=10)).timestamp()
        )

    # Bringing the dismissed card back reopens its suppressed topic.
    assert rpc.call("trail.bring_back", {"card": "atlas", "id": first_id})["accepted"]
    with closing(connect()) as database:
        assert attention_budget.suppressed_topics(database) == ()

    # Acting on an approval card clears the unanswered state so next day is not in cooldown.
    acted_id, approval_id = _unasked_card(
        clock.now + timedelta(hours=1), "Acme quote draft", with_approval=True
    )
    assert approval_id is not None
    with closing(connect()) as database:
        attention_budget.record_offer(
            database,
            acted_id,
            topic_key="topic:acme-quote-draft",
            topic_label="Acme quote draft",
            now=(clock.now + timedelta(hours=1)).timestamp(),
        )
        approvals.approve(
            database,
            approval_id,
            {},
            now=(clock.now + timedelta(hours=2)).timestamp(),
            by="pressed",
        )
        next_day = (clock.now + timedelta(days=1, hours=2)).timestamp()
        decision = attention_budget.check_offer(
            database,
            topic_key="topic:fresh-item",
            now=next_day,
            zone=NY,
            policy=attention_budget.AttentionPolicy(),
        )
        assert decision.allow and decision.reason == "allowed"


def test_rounds_and_coordinator_prompts_include_attention_budget_status() -> None:
    paths.config_file().write_text(
        "timezone: America/New_York\n"
        "proactivity:\n"
        "  attention:\n"
        "    strict: true\n"
        "    max_unsolicited_per_24h: 1\n"
    )
    now = _at_ny(6, 10, 0).timestamp()
    task_id, _ = _unasked_card(_at_ny(5, 10, 0), "Cold outreach recap")
    with closing(connect()) as database:
        attention_budget.mark_declined(
            database,
            task_id,
            now=_at_ny(5, 10, 30).timestamp(),
            suppress_topic=True,
            reason="dismissed",
        )
        opening = round_messages.opening(database, None, now, now=now)
        assert "Attention budget for unsolicited offers" in opening.text
        assert "declined_cooldown" in opening.text
        assert "Cold outreach recap" in opening.text

        coordinator_reports.report(database, task_id, "done", now)
        reports = coordinator_reports.waiting_reports(database)
        coord_opening = coordinator.opening(database, reports, now=now)
        assert "Attention budget for unsolicited offers" in coord_opening
        assert "declined_cooldown" in coord_opening
        assert "Cold outreach recap" in coord_opening


def test_cli_attention_status_reopen_and_clear_cooldown(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas import cli

    paths.config_file().write_text(
        "timezone: America/New_York\nproactivity:\n  attention:\n    strict: true\n"
    )
    now = _at_ny(6, 10, 0).timestamp()
    with closing(connect()) as database:
        attention_budget.mark_declined(
            database,
            "task-cli",
            now=_at_ny(5, 10, 0).timestamp(),
            suppress_topic=True,
            topic_key="topic:newsletter-summary",
            topic_label="Newsletter summary",
        )

    parser = cli._parser()
    args = parser.parse_args(["attention", "status"])
    attention_command.run_command(args, parser, now=now)
    out = capsys.readouterr().out
    assert "block_reason: declined_cooldown" in out
    assert "topic:newsletter-summary" in out

    args = parser.parse_args(["attention", "reopen", "topic:newsletter-summary"])
    attention_command.run_command(args, parser, now=now)
    assert "Reopened topic" in capsys.readouterr().out

    args = parser.parse_args(["attention", "clear-cooldown"])
    attention_command.run_command(args, parser, now=now)
    assert "Cleared cooldown on 1 offer(s)." in capsys.readouterr().out

    monkeypatch.setattr("sys.argv", ["atlas", "attention", "status"])
    cli.main()
    assert "enabled: yes" in capsys.readouterr().out
