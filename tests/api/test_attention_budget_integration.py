"""Integration tests for attention budget across notifications, card attention, approvals,
Rounds, Coordinator, and CLI."""

from __future__ import annotations

import json
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from atlas import config, paths
from atlas.api import coordinator
from atlas.approvals import approvals
from atlas.proactive import round_messages
from atlas.store import (
    action_reviews,
    attention_budget,
    card_seen,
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
    origin_kind: str = "event",
) -> tuple[str, str | None]:
    now = at.timestamp()
    approval_id: str | None = None
    with closing(connect()) as database, transaction(database):
        session = uuid.uuid4().hex
        session_source = "event" if origin_kind == "event" else "round"
        sessions.create_session(database, session, source=session_source, model="gpt", now=now)
        message = sessions.add_message(database, session, sessions.Message("user", "Look"), now=now)
        task = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction=f"Investigate {title}",
            trigger=session_source,
            toolset="proactive",
            owner="atlas",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,communication,shown_at) VALUES(?,NULL,?,?,?,?,1,?,?)",
            (
                task.id,
                title,
                now,
                origin_kind,
                "obs" if origin_kind == "event" else "",
                f"Found update for {title}.",
                now,
            ),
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
        card_seen.mark(database, [(first_id, "atlas")], now=clock().timestamp() + 60)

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


def test_already_handled_dismiss_reason_clears_cooldown_and_reopens_topic(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    clock.now = _at_ny(5, 10, 0).astimezone(UTC)

    card_id, _ = _unasked_card(clock.now, "DeepSeek top-up is unconfirmed", with_approval=True)
    assert rpc.call("execution.attention", {"task_id": card_id, "action": "dismiss"})["accepted"]

    with closing(connect()) as database:
        same_cat = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing-topic",
            category="billing",
            now=(clock.now + timedelta(hours=1)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert not same_cat.allow and same_cat.reason == "category_cooldown"

        # Unrelated categories are never frozen by a billing dismissal.
        other_cat = attention_budget.check_offer(
            database,
            topic_key="topic:aws-server-silent",
            category="ops_infra",
            now=(clock.now + timedelta(hours=1)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert other_cat.allow and other_cat.reason == "allowed"

    assert rpc.call(
        "trail.dismiss_reason",
        {"card": "atlas", "ids": [card_id], "reason": "already_handled"},
    )["accepted"]

    with closing(connect()) as database:
        after = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing-topic",
            category="billing",
            now=(clock.now + timedelta(hours=1)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert after.allow and after.reason == "allowed"
        assert attention_budget.suppressed_topics(database) == ()
        opening = round_messages.opening(
            database,
            None,
            (clock.now + timedelta(hours=1)).timestamp(),
            now=(clock.now + timedelta(hours=1)).timestamp(),
        )
        assert "Throttled categories" not in opening.text

    assert rpc.call(
        "trail.dismiss_reason",
        {"card": "atlas", "ids": [card_id], "reason": "not_useful"},
    )["accepted"]

    with closing(connect()) as database:
        re_declined = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing-topic",
            category="billing",
            now=(clock.now + timedelta(hours=2)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert not re_declined.allow and re_declined.reason == "category_cooldown"
        assert [t.topic_key for t in attention_budget.suppressed_topics(database)] == [
            "topic:deepseek-top-up-is-unconfirmed"
        ]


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
) -> None:
    import time

    from atlas import cli

    paths.config_file().write_text(
        "timezone: America/New_York\nproactivity:\n  attention:\n    strict: true\n"
    )
    now = time.time()
    with closing(connect()) as database:
        attention_budget.mark_declined(
            database,
            "task-cli",
            now=now - 3600,
            suppress_topic=True,
            topic_key="topic:newsletter-summary",
            topic_label="Newsletter summary",
        )

    cli.main(["attention", "status"])
    out = capsys.readouterr().out
    assert "enabled: yes" in out
    assert "topic:newsletter-summary" in out
    assert "Newsletter summary" in out

    cli.main(["attention", "reopen", "topic:newsletter-summary"])
    assert "Reopened topic" in capsys.readouterr().out

    cli.main(["attention", "clear-cooldown"])
    assert "Cleared cooldown on 1 offer(s)." in capsys.readouterr().out

    cli.main(["attention", "status"])
    after = capsys.readouterr().out
    assert "enabled: yes" in after
    assert "suppressed_topics: none" in after


def test_wrong_time_dismiss_reason_clears_cooldown_and_reopens_topic(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    clock.now = _at_ny(5, 10, 0).astimezone(UTC)

    card_id, _ = _unasked_card(clock.now, "AWS invoice payment declined", with_approval=True)
    assert rpc.call("execution.attention", {"task_id": card_id, "action": "dismiss"})["accepted"]

    with closing(connect()) as database:
        blocked = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing",
            category="billing",
            now=(clock.now + timedelta(hours=1)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert not blocked.allow and blocked.reason == "category_cooldown"
        assert [t.topic_key for t in attention_budget.suppressed_topics(database)] == [
            "topic:aws-invoice-payment-declined"
        ]

    assert rpc.call(
        "trail.dismiss_reason",
        {"card": "atlas", "ids": [card_id], "reason": "wrong_time"},
    )["accepted"]

    with closing(connect()) as database:
        assert attention_budget.suppressed_topics(database) == ()
        after = attention_budget.check_offer(
            database,
            topic_key="topic:aws-invoice-payment-declined",
            category="billing",
            now=(clock.now + timedelta(hours=1)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert after.allow and after.reason == "allowed"
        # Even 48h later, wrong_time never triggers an unanswered cooldown.
        later = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing",
            category="billing",
            now=(clock.now + timedelta(days=2)).timestamp(),
            zone=NY,
            policy=attention_budget.AttentionPolicy(),
        )
        assert later.allow and later.reason == "allowed"


def test_bring_back_approval_card_records_real_reopen_timestamp_and_pending_outcome(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    clock.now = _at_ny(5, 10, 0).astimezone(UTC)

    task_id, approval_id = _unasked_card(
        clock.now, "Acme contract follow-up", with_approval=True, origin_kind="check"
    )
    assert approval_id is not None

    rpc.call("approval.decide", {"approval_id": approval_id, "decision": "dismiss"})
    with closing(connect()) as database:
        assert [t.topic_key for t in attention_budget.suppressed_topics(database)] == [
            "topic:acme-contract-follow-up"
        ]

    clock.now = _at_ny(5, 11, 30).astimezone(UTC)
    expected_reopen = clock.now.timestamp()
    assert rpc.call("trail.bring_back", {"card": "approval", "id": approval_id})["accepted"]

    with closing(connect()) as database:
        row = database.execute(
            "SELECT outcome, resolved_at, cooldown_cleared_at FROM attention_offers "
            "WHERE task_id=?",
            (task_id,),
        ).fetchone()
        assert row == ("unanswered", None, None)
        reopened_at = database.execute(
            "SELECT reopened_at FROM attention_suppressed_topics WHERE source_task_id=?",
            (task_id,),
        ).fetchone()[0]
        assert reopened_at == expected_reopen
        assert reopened_at > 0.0


def test_dismissing_actionless_fyi_card_suppresses_topic_without_category_cooldown(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("America/New_York")
    clock.now = _at_ny(5, 10, 0).astimezone(UTC)

    card_id, _ = _unasked_card(clock.now, "Claude billing renewal failed")
    assert rpc.call("execution.attention", {"task_id": card_id, "action": "dismiss"})["accepted"]

    with closing(connect()) as database:
        assert [t.topic_key for t in attention_budget.suppressed_topics(database)] == [
            "topic:claude-billing-renewal-failed"
        ]
        other_billing = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing-topic",
            category="billing",
            now=(clock.now + timedelta(hours=1)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert other_billing.allow and other_billing.reason == "allowed"

    assert rpc.call(
        "trail.dismiss_reason",
        {"card": "atlas", "ids": [card_id], "reason": "not_useful"},
    )["accepted"]

    with closing(connect()) as database:
        throttled = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing-topic",
            category="billing",
            now=(clock.now + timedelta(hours=1)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert not throttled.allow and throttled.reason == "category_cooldown"


def test_eager_bringing_relaxes_default_category_cooldowns_while_keeping_topic_suppression(
    rpc: Rpc, clock: MovableClock
) -> None:
    paths.config_file().write_text('timezone: America/New_York\nbringing: "eager"\n')
    clock.now = _at_ny(5, 10, 0).astimezone(UTC)

    card_id, _ = _unasked_card(clock.now, "DeepSeek top-up is unconfirmed", with_approval=True)
    assert rpc.call("execution.attention", {"task_id": card_id, "action": "dismiss"})["accepted"]

    with closing(connect()) as database:
        same_topic = attention_budget.check_offer(
            database,
            topic_key="topic:deepseek-top-up-is-unconfirmed",
            category="billing",
            now=(clock.now + timedelta(hours=1)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert not same_topic.allow and same_topic.reason == "topic_declined"

        other_billing = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing-topic",
            category="billing",
            now=(clock.now + timedelta(hours=1)).timestamp(),
            zone=NY,
            policy=attention_budget.policy_from_config(),
        )
        assert other_billing.allow and other_billing.reason == "allowed"
        opening = round_messages.opening(
            database,
            None,
            (clock.now + timedelta(hours=1)).timestamp(),
            now=(clock.now + timedelta(hours=1)).timestamp(),
        )
        assert "Throttled categories" not in opening.text


def test_balanced_default_config_throttles_declined_and_unanswered_categories_for_two_days(
    rpc: Rpc, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(notifications, "SETTLE", 0.0)
    paths.config_file().write_text("timezone: America/New_York\n")
    clock.now = _at_ny(5, 10, 0).astimezone(UTC)

    declined_id, _ = _unasked_card(clock.now, "DeepSeek top-up is unconfirmed", with_approval=True)
    assert rpc.call("execution.attention", {"task_id": declined_id, "action": "dismiss"})[
        "accepted"
    ]

    with closing(connect()) as database:
        policy = attention_budget.policy_from_config()
        assert policy.unanswered_cooldown_days == 2
        assert policy.declined_cooldown_days == 2

        day_one = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing-topic",
            category="billing",
            now=(clock.now + timedelta(days=1, hours=1)).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not day_one.allow and day_one.reason == "category_cooldown"

        after_two_days = attention_budget.check_offer(
            database,
            topic_key="topic:other-billing-topic",
            category="billing",
            now=(clock.now + timedelta(days=2, hours=1)).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert after_two_days.allow and after_two_days.reason == "allowed"

        same_topic = attention_budget.check_offer(
            database,
            topic_key="topic:deepseek-top-up-is-unconfirmed",
            category="billing",
            now=(clock.now + timedelta(days=5)).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not same_topic.allow and same_topic.reason == "topic_declined"

    ci_id, _ = _unasked_card(
        clock.now,
        "GitHub CI lint failure on PR #500",
        waiting_question="Fix lint?",
    )
    with closing(connect()) as database:
        notifications.tell(database, ci_id, "question", clock().timestamp())
        claimed = notifications.claim(database, "mac", None, clock().timestamp())
        assert [str(n["task_id"]) for n in claimed] == [ci_id]
        card_seen.mark(database, [(ci_id, "atlas")], now=clock().timestamp() + 60)

        policy = attention_budget.policy_from_config()
        throttled = attention_budget.check_offer(
            database,
            topic_key="topic:pr-501-lint",
            category="ci_notifications",
            now=(clock.now + timedelta(hours=25)).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not throttled.allow and throttled.reason == "category_cooldown"

        cleared = attention_budget.check_offer(
            database,
            topic_key="topic:pr-501-lint",
            category="ci_notifications",
            now=(clock.now + timedelta(hours=48)).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert cleared.allow and cleared.reason == "allowed"


def test_strict_mode_without_explicit_cooldown_overrides_keeps_seven_day_brake() -> None:
    paths.config_file().write_text(
        "timezone: America/New_York\nproactivity:\n  attention:\n    strict: true\n"
    )
    policy = attention_budget.policy_from_config()
    assert policy.cooldown_scope == "global"
    assert policy.unanswered_cooldown_days == 7
    assert policy.declined_cooldown_days == 7

    declined_at = _at_ny(5, 10, 0).timestamp()
    with closing(connect()) as database:
        attention_budget.mark_declined(
            database,
            "task-strict-default",
            now=declined_at,
            suppress_topic=True,
            topic_key="topic:strict-check",
            topic_label="Strict check",
        )
        day_three = attention_budget.check_offer(
            database,
            topic_key="topic:unrelated-check",
            now=_at_ny(8, 11, 0).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not day_three.allow and day_three.reason == "declined_cooldown"
        assert day_three.next_allowed_at == declined_at + 7 * 86400.0

        day_seven = attention_budget.check_offer(
            database,
            topic_key="topic:unrelated-check",
            now=_at_ny(12, 10, 0).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert day_seven.allow and day_seven.reason == "allowed"
