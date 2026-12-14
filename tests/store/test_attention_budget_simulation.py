"""Deterministic 14-day Before-vs-After simulation proving Feature #4 (Strict Proactivity
Cooldown / Attention Budget) bounds unsolicited interruptions, eliminates off-hours rings and
declined-topic repeats, honors 7-day quiet cooldowns after ignored/declined offers, and preserves
100% urgent delivery."""

from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas import config, paths
from atlas.store import attention_budget, card_seen, notifications
from atlas.store.attention_budget import AttentionPolicy
from atlas.store.db import connect
from tests.api.document_records import work
from tests.fakes.clock import MovableClock

NY = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class CandidateOffer:
    day: int
    hour: int
    minute: int
    topic_key: str
    topic_label: str
    urgent: bool = False
    user_action: str = "ignore"  # "ignore" | "act" | "decline"


@dataclass(frozen=True)
class SimulationReport:
    total_candidates: int
    unsolicited_candidates: int
    urgent_candidates: int
    unsolicited_allowed: int
    unsolicited_suppressed: int
    urgent_allowed: int
    off_hours_unsolicited_allowed: int
    declined_topic_repeats_allowed: int
    cooldown_window_violations: int
    suppressed_by_reason: dict[str, int]
    allowed_days: tuple[int, ...]


def _at_ny(day_index: int, hour: int, minute: int = 0) -> datetime:
    """Day 1 = 2026-10-05 (Monday) in America/New_York."""
    return datetime(2026, 10, 4 + day_index, hour, minute, tzinfo=NY)


def _fourteen_day_timeline() -> list[CandidateOffer]:
    """Realistic 14-day stream of proactive candidates:
    - Day 1: 3 offers (10:00 ignored, 14:00, 22:30 off-hours)
    - Days 2-7: daily morning/afternoon offers + off-hours triggers during the 7-day ignored
      cooldown, plus an urgent escalation on Day 4 at 22:15 (off-hours + mid-cooldown)
    - Day 8: cooldown expires at 10:00 -> 10:15 offer is ACTED on by the user, 15:00 blocked by
      rolling 24h ceiling
    - Day 9: because Day 8 was acted on, 10:30 offer on 'Weekly CRM hygiene' is allowed -> user
      DECLINES it (permanent topic suppression + 7-day declined cooldown)
    - Days 10-14: daily offers including repeated triggers on declined 'Weekly CRM hygiene' (Days
      10, 12, 14), off-hours triggers, plus a second urgent escalation on Day 11 at 11:00
    """
    return [
        # Day 1: Offer #1 ignored, plus 2nd offer same day + off-hours offer
        CandidateOffer(
            1, 10, 0, "topic:q4-pipeline-check", "Q4 pipeline check", user_action="ignore"
        ),
        CandidateOffer(1, 14, 0, "topic:inbox-triage", "Inbox triage"),
        CandidateOffer(1, 22, 30, "topic:late-recap", "Late night recap"),
        # Day 2 (24h+ after ignored Day 1 offer -> inside 7-day unanswered cooldown)
        CandidateOffer(2, 6, 30, "topic:early-brief", "Early morning nudge"),
        CandidateOffer(2, 11, 0, "topic:stale-deals", "Stale deals check"),
        CandidateOffer(2, 15, 0, "topic:follow-up-acme", "Follow up Acme"),
        # Day 3 (mid unanswered cooldown)
        CandidateOffer(3, 10, 0, "topic:meeting-prep", "Meeting prep suggestion"),
        CandidateOffer(3, 16, 0, "topic:invoice-review", "Invoice review"),
        # Day 4 (mid unanswered cooldown + urgent off-hours item)
        CandidateOffer(4, 10, 0, "topic:crm-notes", "CRM notes cleanup"),
        CandidateOffer(4, 22, 15, "topic:contract-expiry", "Contract expires tonight", urgent=True),
        # Day 5 (mid unanswered cooldown)
        CandidateOffer(5, 9, 30, "topic:lead-enrichment", "Lead enrichment"),
        CandidateOffer(5, 21, 0, "topic:evening-summary", "Evening summary"),
        # Day 6 (mid unanswered cooldown)
        CandidateOffer(6, 11, 0, "topic:renewal-radar", "Renewal radar"),
        # Day 7 (still inside 7-day unanswered cooldown; expires Day 8 10:00)
        CandidateOffer(7, 10, 0, "topic:prospect-list", "Prospect list refresh"),
        CandidateOffer(7, 14, 0, "topic:calendar-audit", "Calendar audit"),
        # Day 8 (7-day cooldown expired at 10:00! User ACTS on 10:15 offer)
        CandidateOffer(
            8, 10, 15, "topic:acme-proposal", "Acme proposal follow-up", user_action="act"
        ),
        CandidateOffer(8, 15, 0, "topic:beta-followup", "Beta follow-up"),
        # Day 9 (no cooldown since Day 8 was acted on! User DECLINES 'Weekly CRM hygiene')
        CandidateOffer(
            9, 10, 30, "topic:weekly-crm-hygiene", "Weekly CRM hygiene", user_action="decline"
        ),
        CandidateOffer(9, 16, 0, "topic:q4-forecast", "Q4 forecast draft"),
        # Day 10 (inside 7-day declined cooldown + repeat of declined topic)
        CandidateOffer(10, 10, 0, "topic:weekly-crm-hygiene", "Weekly CRM hygiene"),
        CandidateOffer(10, 14, 0, "topic:demo-recap", "Demo recap"),
        # Day 11 (inside 7-day declined cooldown + urgent item)
        CandidateOffer(11, 11, 0, "topic:billing-failure", "Payment failed alert", urgent=True),
        CandidateOffer(11, 15, 0, "topic:upsell-idea", "Upsell idea"),
        # Day 12 (inside 7-day declined cooldown + repeat of declined topic + off-hours)
        CandidateOffer(12, 7, 0, "topic:early-check", "Early check"),
        CandidateOffer(12, 10, 0, "topic:weekly-crm-hygiene", "Weekly CRM hygiene"),
        # Day 13 (inside 7-day declined cooldown)
        CandidateOffer(13, 10, 0, "topic:account-check", "Account health check"),
        # Day 14 (inside 7-day declined cooldown + repeat of declined topic + off-hours)
        CandidateOffer(14, 10, 0, "topic:weekly-crm-hygiene", "Weekly CRM hygiene"),
        CandidateOffer(14, 22, 0, "topic:late-check", "Late night check"),
    ]


def _configure_simulation(*, enable_attention_budget: bool) -> None:
    if enable_attention_budget:
        paths.config_file().write_text(
            "timezone: America/New_York\n"
            "proactivity:\n"
            "  daily_notifications: 10\n"
            "  rounds:\n"
            "    day_start_hour: 8\n"
            "    day_end_hour: 20\n"
            "  attention:\n"
            "    enabled: true\n"
            "    strict: true\n"
            "    max_unsolicited_per_24h: 1\n"
            "    unanswered_cooldown_days: 7\n"
            "    declined_cooldown_days: 7\n"
            "    unanswered_after_hours: 24\n"
            "    respect_working_hours: true\n"
        )
    else:
        paths.config_file().write_text(
            "timezone: America/New_York\n"
            "proactivity:\n"
            "  daily_notifications: 10\n"
            "  rounds:\n"
            "    day_start_hour: 8\n"
            "    day_end_hour: 20\n"
            "  attention:\n"
            "    enabled: false\n"
        )


def _record_ring(
    database: object,
    idx: int,
    task_id: str,
    candidate: CandidateOffer,
    now: float,
) -> None:
    import sqlite3

    assert isinstance(database, sqlite3.Connection)
    session = database.execute("SELECT session_id FROM tasks WHERE id=?", (task_id,)).fetchone()[0]
    database.execute(
        "INSERT INTO task_notifications(id,task_id,session_id,kind,heading,created_at,"
        "unasked,writes_first,device_id,delivered) "
        "VALUES(?,?,?,'question',?,?,1,1,'mac',1)",
        (f"sim-{idx}", task_id, session, candidate.topic_label, now),
    )
    if not candidate.urgent:
        attention_budget.record_offer(
            database,
            task_id,
            topic_key=candidate.topic_key,
            topic_label=candidate.topic_label,
            now=now,
        )
    database.commit()


def _run_simulation(*, enable_attention_budget: bool) -> SimulationReport:
    """Run the 14-day timeline under baseline `may_ring` (Before) vs strict `attention_budget`
    (After)."""
    _configure_simulation(enable_attention_budget=enable_attention_budget)
    timeline = _fourteen_day_timeline()
    clock = MovableClock(_at_ny(1, 8, 0).astimezone(UTC))
    policy = attention_budget.policy_from_config()
    suppressed_by_reason: Counter[str] = Counter()
    declined_topics_seen: set[str] = set()
    cooldown_windows: list[tuple[float, float]] = []
    unsolicited_allowed = 0
    unsolicited_suppressed = 0
    urgent_allowed = 0
    off_hours_allowed = 0
    declined_repeats = 0
    cooldown_violations = 0
    allowed_days: list[int] = []

    with closing(connect()) as database:
        database.execute("DELETE FROM task_notifications")
        database.execute("DELETE FROM attention_offers")
        database.execute("DELETE FROM attention_suppressed_topics")
        database.commit()

        for idx, candidate in enumerate(timeline):
            clock.now = _at_ny(candidate.day, candidate.hour, candidate.minute).astimezone(UTC)
            now = clock().timestamp()
            task = work("event", candidate.topic_label, clock.now)
            database.execute(
                "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
                "origin_id,visible) VALUES(?,NULL,?,?,'event','obs',1)",
                (task.id, candidate.topic_label, now),
            )
            if candidate.urgent:
                notifications.urgent(database, task.id, "Deadline tonight.", now)
            database.commit()

            decision = attention_budget.check_offer(
                database,
                topic_key=candidate.topic_key,
                now=now,
                zone=config.rep_timezone(),
                policy=policy,
                urgent=candidate.urgent,
            )
            if not notifications.may_ring(database, task.id, now):
                unsolicited_suppressed += 1
                suppressed_by_reason[decision.reason] += 1
                continue

            _record_ring(database, idx, task.id, candidate, now)
            if candidate.urgent:
                urgent_allowed += 1
                continue

            unsolicited_allowed += 1
            allowed_days.append(candidate.day)
            if not (8 <= candidate.hour < 20):
                off_hours_allowed += 1
            if candidate.topic_key in declined_topics_seen:
                declined_repeats += 1
            if any(start <= now < end for start, end in cooldown_windows):
                cooldown_violations += 1

            if candidate.user_action == "act":
                attention_budget.mark_acted(database, task.id, now=now + 600)
            elif candidate.user_action == "decline":
                declined_topics_seen.add(candidate.topic_key)
                cooldown_windows.append((now + 600, now + 600 + 7 * 86400.0))
                attention_budget.mark_declined(
                    database,
                    task.id,
                    now=now + 600,
                    suppress_topic=True,
                    topic_key=candidate.topic_key,
                    topic_label=candidate.topic_label,
                    reason="dismissed",
                )
            elif candidate.user_action == "ignore" and candidate.day == 1:
                card_seen.mark(database, [(task.id, "atlas")], now=now + 60)
                cooldown_windows.append((now + 86400.0, now + 7 * 86400.0))

    return SimulationReport(
        total_candidates=len(timeline),
        unsolicited_candidates=sum(1 for c in timeline if not c.urgent),
        urgent_candidates=sum(1 for c in timeline if c.urgent),
        unsolicited_allowed=unsolicited_allowed,
        unsolicited_suppressed=unsolicited_suppressed,
        urgent_allowed=urgent_allowed,
        off_hours_unsolicited_allowed=off_hours_allowed,
        declined_topic_repeats_allowed=declined_repeats,
        cooldown_window_violations=cooldown_violations,
        suppressed_by_reason=dict(sorted(suppressed_by_reason.items())),
        allowed_days=tuple(allowed_days),
    )


def test_fourteen_day_before_vs_after_simulation_proves_strict_attention_budget() -> None:
    before = _run_simulation(enable_attention_budget=False)
    after = _run_simulation(enable_attention_budget=True)

    # Before (baseline daily_notifications=10, no cooldown/topic-suppression/working-hours gate):
    assert before.total_candidates == 28
    assert before.unsolicited_candidates == 26
    assert before.urgent_candidates == 2
    assert before.unsolicited_allowed == 26
    assert before.unsolicited_suppressed == 0
    assert before.urgent_allowed == 2
    assert before.off_hours_unsolicited_allowed == 5
    assert before.declined_topic_repeats_allowed == 3
    assert before.cooldown_window_violations == 21

    # After (strict attention budget enabled):
    assert after.total_candidates == 28
    assert after.unsolicited_candidates == 26
    assert after.urgent_candidates == 2
    # Only Day 1 (ignored -> 7d cooldown), Day 8 (acted -> no cooldown), Day 9 (declined -> 7d
    # cooldown + permanent topic suppression) are allowed!
    assert after.unsolicited_allowed == 3
    assert after.allowed_days == (1, 8, 9)
    assert after.unsolicited_suppressed == 23
    # 100% urgent delivery preserved even during cooldown and off-hours.
    assert after.urgent_allowed == 2
    # Zero off-hours rings, zero declined-topic repeats, zero cooldown violations.
    assert after.off_hours_unsolicited_allowed == 0
    assert after.declined_topic_repeats_allowed == 0
    assert after.cooldown_window_violations == 0
    # Exact deterministic suppression reasons account for every blocked candidate.
    assert sum(after.suppressed_by_reason.values()) == after.unsolicited_suppressed
    assert after.suppressed_by_reason == {
        "daily_ceiling": 2,
        "declined_cooldown": 4,
        "outside_working_hours": 5,
        "topic_declined": 3,
        "unanswered_cooldown": 9,
    }
    # Verify AttentionPolicy default strictness matches the simulation policy.
    assert AttentionPolicy().max_unsolicited_per_24h == 1
