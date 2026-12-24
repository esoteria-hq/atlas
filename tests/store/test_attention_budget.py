"""Deterministic proactivity cooldown and attention budget store tests."""

from contextlib import closing
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from atlas import config, paths
from atlas.config_proactivity import (
    AttentionBudgetSettings,
    Hours,
    ProactivitySettings,
    WritingFirst,
)
from atlas.store import (
    action_reviews,
    approvals,
    attention_budget,
    card_seen,
    open_items,
    sessions,
    tasks,
)
from atlas.store.attention_budget import (
    AttentionPolicy,
    check_offer,
    clear_cooldown,
    drop_unrung_offer,
    format_for_prompt,
    mark_acted,
    mark_declined,
    normalize_topic_key,
    policy_from_config,
    policy_from_settings,
    recall_offer,
    record_approval_outcome,
    record_offer,
    reopen_offer,
    reopen_topic,
    status,
    suppressed_topics,
    topic_for_card,
)
from atlas.store.db import connect
from tests.api.document_records import work
from tests.fakes.clock import MovableClock

NY = ZoneInfo("America/New_York")


def _at_ny(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=NY)


def test_rolling_24h_ceiling_enforces_one_unsolicited_offer_and_opens_after_24h() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    policy = AttentionPolicy(max_unsolicited_per_24h=1)
    with closing(connect()) as database:
        first = check_offer(
            database,
            topic_key="topic:pipeline-hygiene",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert first.allow and first.reason == "allowed"
        assert record_offer(
            database,
            "task-1",
            topic_key="topic:pipeline-hygiene",
            topic_label="Pipeline hygiene",
            now=clock().timestamp(),
        )
        assert not record_offer(
            database,
            "task-1",
            topic_key="topic:pipeline-hygiene",
            topic_label="Pipeline hygiene",
            now=clock().timestamp(),
        )
        mark_acted(database, "task-1", now=clock().timestamp() + 600)

        clock.now += timedelta(hours=3)
        blocked = check_offer(
            database,
            topic_key="topic:crm-cleanup",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not blocked.allow
        assert blocked.reason == "daily_ceiling"
        assert blocked.next_allowed_at == _at_ny(6, 10, 0).timestamp()

        clock.now = _at_ny(6, 10, 0).astimezone(UTC)
        allowed = check_offer(
            database,
            topic_key="topic:crm-cleanup",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert allowed.allow and allowed.reason == "allowed"


def test_working_hours_gate_fails_closed_without_timezone_and_uses_fallback_hours() -> None:
    policy = AttentionPolicy(
        respect_working_hours=True,
        working_hours=None,
        fallback_start_hour=8,
        fallback_end_hour=20,
    )
    with closing(connect()) as database:
        no_zone = check_offer(
            database,
            topic_key="topic:a",
            now=_at_ny(5, 10, 0).timestamp(),
            zone=None,
            policy=policy,
        )
        assert not no_zone.allow and no_zone.reason == "unknown_timezone"
        assert no_zone.next_allowed_at is None

        early = check_offer(
            database,
            topic_key="topic:a",
            now=_at_ny(5, 7, 30).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not early.allow and early.reason == "outside_working_hours"
        assert early.next_allowed_at == _at_ny(5, 8, 0).timestamp()

        late = check_offer(
            database,
            topic_key="topic:a",
            now=_at_ny(5, 21, 15).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not late.allow and late.reason == "outside_working_hours"
        assert late.next_allowed_at == _at_ny(6, 8, 0).timestamp()

        inside = check_offer(
            database,
            topic_key="topic:a",
            now=_at_ny(5, 14, 0).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert inside.allow and inside.reason == "allowed"


def test_explicit_writing_first_hours_override_fallback_including_overnight_windows() -> None:
    policy = AttentionPolicy(
        respect_working_hours=True,
        working_hours=Hours(start=time(22, 0), end=time(6, 0)),
        fallback_start_hour=8,
        fallback_end_hour=20,
    )
    with closing(connect()) as database:
        afternoon = check_offer(
            database,
            topic_key="topic:a",
            now=_at_ny(5, 14, 0).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not afternoon.allow and afternoon.reason == "outside_working_hours"
        assert afternoon.next_allowed_at == _at_ny(5, 22, 0).timestamp()

        night = check_offer(
            database,
            topic_key="topic:a",
            now=_at_ny(5, 23, 0).timestamp(),
            zone=NY,
            policy=policy,
        )
        assert night.allow and night.reason == "allowed"


def test_ignored_offer_triggers_seven_day_unanswered_cooldown_with_movable_clock() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    policy = AttentionPolicy(
        max_unsolicited_per_24h=1,
        unanswered_cooldown_days=7,
        unanswered_after_hours=24.0,
    )
    with closing(connect()) as database:
        offered_at = clock().timestamp()
        record_offer(
            database,
            "task-ignored",
            topic_key="topic:quarterly-review",
            topic_label="Quarterly review",
            now=offered_at,
        )
        card_seen.mark(database, [("task-ignored", "atlas")], now=offered_at + 60)

        for day_offset in range(1, 7):
            clock.now = _at_ny(5 + day_offset, 11, 0).astimezone(UTC)
            decision = check_offer(
                database,
                topic_key=f"topic:other-{day_offset}",
                now=clock().timestamp(),
                zone=NY,
                policy=policy,
            )
            assert not decision.allow
            assert decision.reason == "unanswered_cooldown"
            assert decision.next_allowed_at == offered_at + 7 * 86400.0

        clock.now = _at_ny(12, 10, 0).astimezone(UTC)
        resumed = check_offer(
            database,
            topic_key="topic:fresh",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert resumed.allow and resumed.reason == "allowed"


def test_acting_on_offer_clears_unanswered_state_so_no_seven_day_cooldown_triggers() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    policy = AttentionPolicy(
        max_unsolicited_per_24h=1,
        unanswered_cooldown_days=7,
        unanswered_after_hours=24.0,
    )
    with closing(connect()) as database:
        record_offer(
            database,
            "task-acted",
            topic_key="topic:renewal-draft",
            topic_label="Renewal draft",
            now=clock().timestamp(),
        )
        assert mark_acted(database, "task-acted", now=clock().timestamp() + 1800)

        clock.now = _at_ny(6, 10, 30).astimezone(UTC)
        next_day = check_offer(
            database,
            topic_key="topic:next-proposal",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert next_day.allow and next_day.reason == "allowed"


def test_declined_topic_is_permanently_suppressed_until_reopened_and_triggers_cooldown() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    policy = AttentionPolicy(
        max_unsolicited_per_24h=1,
        declined_cooldown_days=7,
    )
    with closing(connect()) as database:
        record_offer(
            database,
            "task-declined",
            topic_key="topic:weekly-crm-hygiene",
            topic_label="Weekly CRM hygiene",
            now=clock().timestamp(),
        )
        declined_at = clock().timestamp() + 900
        mark_declined(
            database,
            "task-declined",
            now=declined_at,
            suppress_topic=True,
            reason="dismissed",
        )

        # Immediately blocks both the declined topic and other topics during 7-day cooldown.
        clock.now = _at_ny(7, 11, 0).astimezone(UTC)
        same_topic = check_offer(
            database,
            topic_key="Weekly CRM Hygiene!",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not same_topic.allow and same_topic.reason == "topic_declined"

        other_topic = check_offer(
            database,
            topic_key="topic:new-deal-alert",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not other_topic.allow and other_topic.reason == "declined_cooldown"
        assert other_topic.next_allowed_at == declined_at + 7 * 86400.0

        # After the 7-day cooldown expires, other topics resume while declined topic stays blocked.
        clock.now = _at_ny(13, 11, 0).astimezone(UTC)
        other_after = check_offer(
            database,
            topic_key="topic:new-deal-alert",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert other_after.allow

        still_suppressed = check_offer(
            database,
            topic_key="topic:weekly-crm-hygiene",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not still_suppressed.allow and still_suppressed.reason == "topic_declined"
        assert [t.topic_key for t in suppressed_topics(database)] == ["topic:weekly-crm-hygiene"]

        # Reopening lifts the suppression immediately.
        assert reopen_topic(database, "topic:weekly-crm-hygiene", now=clock().timestamp())
        assert not reopen_topic(database, "topic:weekly-crm-hygiene", now=clock().timestamp())
        reopened = check_offer(
            database,
            topic_key="topic:weekly-crm-hygiene",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert reopened.allow and reopened.reason == "allowed"


def test_urgent_bypasses_all_rules_and_clear_cooldown_keeps_suppressed_topics() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    policy = AttentionPolicy(max_unsolicited_per_24h=1, declined_cooldown_days=7)
    with closing(connect()) as database:
        mark_declined(
            database,
            "task-1",
            now=clock().timestamp(),
            suppress_topic=True,
            topic_key="topic:digest",
            topic_label="Daily digest",
        )

        # Urgent bypasses declined topic, off-hours, missing timezone, and cooldown.
        urgent_off_hours = check_offer(
            database,
            topic_key="topic:digest",
            now=_at_ny(5, 23, 30).timestamp(),
            zone=None,
            policy=policy,
            urgent=True,
        )
        assert urgent_off_hours.allow and urgent_off_hours.reason == "urgent_bypass"

        # Clear cooldown lifts declined_cooldown while keeping the suppressed topic blocked.
        clock.now = _at_ny(7, 10, 0).astimezone(UTC)
        assert clear_cooldown(database, now=clock().timestamp()) == 1
        assert check_offer(
            database,
            topic_key="topic:other",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        ).allow
        still_blocked = check_offer(
            database,
            topic_key="topic:digest",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not still_blocked.allow and still_blocked.reason == "topic_declined"


def test_recall_and_drop_unrung_and_status_prompt_formatting() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    policy = AttentionPolicy(max_unsolicited_per_24h=1, declined_cooldown_days=7)
    with closing(connect()) as database:
        record_offer(
            database,
            "task-temp",
            topic_key="topic:temp",
            topic_label="Temp",
            now=clock().timestamp(),
        )
        drop_unrung_offer(database, "task-temp")
        assert (
            status(database, now=clock().timestamp(), zone=NY, policy=policy).offers_last_24h == 0
        )

        mark_declined(
            database,
            "task-recalled",
            now=clock().timestamp(),
            suppress_topic=True,
            topic_key="topic:recalled",
            topic_label="Recalled topic",
        )
        snap = status(database, now=clock().timestamp() + 60, zone=NY, policy=policy)
        assert not snap.can_offer_now
        assert snap.block_reason == "declined_cooldown"
        prompt = format_for_prompt(database, now=clock().timestamp() + 60, zone=NY, policy=policy)
        assert "declined_cooldown" in prompt
        assert "Recalled topic" in prompt

        recall_offer(database, "task-recalled", now=clock().timestamp() + 120)
        assert suppressed_topics(database) == ()


def test_topic_derivation_and_config_settings_validation() -> None:
    assert normalize_topic_key("  Weekly CRM Hygiene! ") == "topic:weekly-crm-hygiene"
    assert normalize_topic_key("item:Acme_Renewal") == "item:acme-renewal"

    now = _at_ny(5, 10, 0).timestamp()
    task = work("chat", "Renewal follow-up", _at_ny(5, 10, 0).astimezone(UTC))
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "acme-renewal-q4",
                "text": "Close Acme renewal",
                "done_when": "Signed",
                "waiting_on": "them",
                "check_at": None,
            },
            evidence="Email thread.",
            task_id="",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,open_item_id) VALUES(?,NULL,'Acme Q4 Renewal',?,'event','o',?)",
            (task.id, now, item.id),
        )
        key, label = topic_for_card(database, task.id)
        assert (key, label) == ("item:acme-renewal-q4", "Acme Q4 Renewal")

    paths.config_file().write_text(
        "proactivity:\n"
        "  attention:\n"
        "    strict: true\n"
        "    max_unsolicited_per_24h: 2\n"
        "    unanswered_cooldown_days: 5\n"
        "    declined_cooldown_days: 10\n"
        "    unanswered_after_hours: 12\n"
    )
    loaded = policy_from_config()
    assert loaded.enabled is True
    assert loaded.max_unsolicited_per_24h == 2
    assert loaded.unanswered_cooldown_days == 5
    assert loaded.declined_cooldown_days == 10
    assert loaded.unanswered_after_hours == 12.0
    assert loaded.respect_working_hours is True

    default_policy = policy_from_settings(ProactivitySettings(), WritingFirst())
    assert default_policy.enabled is True
    assert default_policy.max_unsolicited_per_24h is None
    assert default_policy.cooldown_scope == "category"
    assert default_policy.unanswered_cooldown_days == 2
    assert default_policy.declined_cooldown_days == 2
    assert default_policy.respect_working_hours is False
    assert config.proactivity_settings().attention.max_unsolicited_per_24h == 2
    assert AttentionBudgetSettings().unanswered_cooldown_days == 2
    assert attention_budget.DAY_SECONDS == 86400.0


def test_category_cooldown_throttles_only_declined_category_and_allows_unrelated() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    policy = AttentionPolicy(
        max_unsolicited_per_24h=4,
        declined_cooldown_days=7,
        unanswered_cooldown_days=7,
        cooldown_scope="category",
    )
    with closing(connect()) as database:
        record_offer(
            database,
            "task-ci-1",
            topic_key="topic:pr-912-lint",
            topic_label="PR #912 CI lint",
            category="ci_notifications",
            now=clock().timestamp(),
        )
        declined_at = clock().timestamp() + 300
        mark_declined(
            database,
            "task-ci-1",
            now=declined_at,
            suppress_topic=True,
            category="ci_notifications",
            reason="not_useful",
        )

        # Another CI notification in the same category is throttled.
        clock.now = _at_ny(6, 11, 0).astimezone(UTC)
        same_cat = check_offer(
            database,
            topic_key="topic:pr-915-lint",
            category="ci_notifications",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert not same_cat.allow
        assert same_cat.reason == "category_cooldown"
        assert same_cat.next_allowed_at == declined_at + 7 * 86400.0

        # An unrelated category (e.g. billing or ops) is allowed immediately!
        other_cat = check_offer(
            database,
            topic_key="topic:aws-server-silent",
            category="ops_infra",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert other_cat.allow and other_cat.reason == "allowed"

        # Status & prompt report throttled categories without freezing unrelated offers.
        snap = status(database, now=clock().timestamp(), zone=NY, policy=policy)
        assert snap.can_offer_now is True
        assert [c.category for c in snap.throttled_categories] == ["ci_notifications"]
        prompt = format_for_prompt(database, now=clock().timestamp(), zone=NY, policy=policy)
        assert "Throttled categories" in prompt
        assert "ci_notifications" in prompt
        assert "never blocks urgent or unrelated" in prompt

        # clear_cooldown lifts the category throttle too.
        assert clear_cooldown(database, now=clock().timestamp()) == 1
        after_clear = check_offer(
            database,
            topic_key="topic:pr-915-lint",
            category="ci_notifications",
            now=clock().timestamp(),
            zone=NY,
            policy=policy,
        )
        assert after_clear.allow and after_clear.reason == "allowed"


def test_category_for_card_classifies_ci_newsletters_and_sources() -> None:
    now = _at_ny(5, 10, 0).timestamp()
    at_utc = _at_ny(5, 10, 0).astimezone(UTC)
    cases = (
        ("GitHub CI lint failure on PR #912", "ci_notifications"),
        ("Weekly newsletter digest from Substack", "newsletters"),
        ("AWS invoice payment declined", "billing"),
        ("Follow up with Akash", "general"),
    )
    tasks_made = [(work("chat", title, at_utc), title, expected) for title, expected in cases]
    with closing(connect()) as database:
        for task, title, expected in tasks_made:
            database.execute(
                "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
                "origin_id) VALUES(?,NULL,?,?,'event','obs')",
                (task.id, title, now),
            )
            assert attention_budget.category_for_card(database, task.id) == expected


def test_unseen_unanswered_offer_never_triggers_global_or_category_cooldown() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    global_policy = AttentionPolicy(
        max_unsolicited_per_24h=1,
        unanswered_cooldown_days=7,
        unanswered_after_hours=24.0,
        cooldown_scope="global",
    )
    cat_policy = AttentionPolicy(
        max_unsolicited_per_24h=4,
        unanswered_cooldown_days=7,
        unanswered_after_hours=24.0,
        cooldown_scope="category",
    )
    with closing(connect()) as database:
        offered_at = clock().timestamp()
        record_offer(
            database,
            "task-unseen",
            topic_key="topic:unseen-digest",
            topic_label="Unseen digest",
            category="newsletters",
            now=offered_at,
        )

        clock.now = _at_ny(6, 12, 0).astimezone(UTC)
        assert check_offer(
            database,
            topic_key="topic:other",
            category="newsletters",
            now=clock().timestamp(),
            zone=NY,
            policy=global_policy,
        ).allow
        assert check_offer(
            database,
            topic_key="topic:other",
            category="newsletters",
            now=clock().timestamp(),
            zone=NY,
            policy=cat_policy,
        ).allow


def test_seen_approval_card_activates_unanswered_cooldown() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    global_policy = AttentionPolicy(
        max_unsolicited_per_24h=1,
        unanswered_cooldown_days=7,
        unanswered_after_hours=24.0,
        cooldown_scope="global",
    )
    cat_policy = AttentionPolicy(
        max_unsolicited_per_24h=4,
        unanswered_cooldown_days=7,
        unanswered_after_hours=24.0,
        cooldown_scope="category",
    )
    with closing(connect()) as database:
        offered_at = clock().timestamp()
        clock.now = _at_ny(6, 12, 0).astimezone(UTC)
        sessions.create_session(
            database, "s-seen-approval", source="event", model="gpt", now=offered_at
        )
        msg = sessions.add_message(
            database, "s-seen-approval", sessions.Message("user", "Look"), now=offered_at
        )
        task = tasks.begin(
            database,
            session_id="s-seen-approval",
            message_id=msg,
            instruction="Draft reply",
            trigger="event",
            toolset="proactive",
            owner="atlas",
            now=offered_at,
        )
        card = approvals.create_card(
            database,
            session_id="s-seen-approval",
            tool_call_id="call-1",
            connection_id=None,
            account="user@example.com",
            kind="email.send",
            payload={"to": ["a@b.com"], "subject": "Hi", "body": "Hello"},
            summary="Email a@b.com",
            now=offered_at,
        )
        action_reviews.bind(database, card.id, task)
        record_offer(
            database,
            task.id,
            topic_key="topic:approval-ignored",
            topic_label="Approval ignored",
            category="ci_notifications",
            now=offered_at,
        )
        # Still unseen -> no cooldown.
        assert check_offer(
            database,
            topic_key="topic:another-ci",
            category="ci_notifications",
            now=clock().timestamp(),
            zone=NY,
            policy=cat_policy,
        ).allow

        card_seen.mark(database, [(card.id, "approval")], now=offered_at + 120)
        cat_blocked = check_offer(
            database,
            topic_key="topic:another-ci",
            category="ci_notifications",
            now=clock().timestamp(),
            zone=NY,
            policy=cat_policy,
        )
        assert not cat_blocked.allow and cat_blocked.reason == "category_cooldown"
        global_blocked = check_offer(
            database,
            topic_key="topic:other",
            category="general",
            now=clock().timestamp(),
            zone=NY,
            policy=global_policy,
        )
        assert not global_blocked.allow and global_blocked.reason == "unanswered_cooldown"


def test_reopen_offer_restores_pending_unanswered_state_without_marking_acted() -> None:
    clock = MovableClock(_at_ny(5, 10, 0).astimezone(UTC))
    policy = AttentionPolicy(max_unsolicited_per_24h=4, declined_cooldown_days=7)
    with closing(connect()) as database:
        offered_at = clock().timestamp()
        record_offer(
            database,
            "task-reopen",
            topic_key="topic:reopen-me",
            topic_label="Reopen me",
            category="billing",
            now=offered_at,
        )
        mark_declined(
            database,
            "task-reopen",
            now=offered_at + 60,
            suppress_topic=True,
            reason="dismissed",
        )
        reopen_at = offered_at + 120
        reopen_offer(database, "task-reopen", now=reopen_at)

        row = database.execute(
            "SELECT outcome, resolved_at, reason, cooldown_cleared_at FROM attention_offers "
            "WHERE task_id=?",
            ("task-reopen",),
        ).fetchone()
        assert row == ("unanswered", None, "", None)
        assert suppressed_topics(database) == ()
        reopened_at = database.execute(
            "SELECT reopened_at FROM attention_suppressed_topics WHERE topic_key=?",
            ("topic:reopen-me",),
        ).fetchone()[0]
        assert reopened_at == reopen_at
        assert check_offer(
            database,
            topic_key="topic:reopen-me",
            category="billing",
            now=offered_at + 180,
            zone=NY,
            policy=policy,
        ).allow
        assert mark_acted(database, "task-reopen", now=offered_at + 240)
        assert record_approval_outcome is not None


def test_policy_from_settings_cooldown_defaults_by_mode_and_explicit_overrides() -> None:
    defaults, pol_default = AttentionBudgetSettings(), AttentionPolicy()
    assert (defaults.unanswered_cooldown_days, defaults.declined_cooldown_days) == (2, 2)
    assert defaults.unanswered_after_hours == 24.0
    assert (pol_default.unanswered_cooldown_days, pol_default.declined_cooldown_days) == (2, 2)

    wf, base = WritingFirst(), ProactivitySettings()
    strict_cfg = ProactivitySettings(attention=AttentionBudgetSettings(strict=True))
    exp = AttentionBudgetSettings(unanswered_cooldown_days=5, declined_cooldown_days=10)
    s_exp = AttentionBudgetSettings(
        strict=True, unanswered_cooldown_days=3, declined_cooldown_days=4
    )
    explicit, strict_exp = ProactivitySettings(attention=exp), ProactivitySettings(attention=s_exp)
    cases = (
        (policy_from_settings(base, wf), ("category", 2, 2)),
        (policy_from_settings(base, wf, bringing_level="quiet"), ("category", 2, 2)),
        (policy_from_settings(base, wf, bringing_level="eager"), ("category", 0, 0)),
        (policy_from_settings(strict_cfg, wf), ("global", 7, 7)),
        (policy_from_settings(base, wf, strict_override=True), ("global", 7, 7)),
        (policy_from_settings(explicit, wf), ("category", 5, 10)),
        (policy_from_settings(explicit, wf, bringing_level="eager"), ("category", 5, 10)),
        (policy_from_settings(strict_exp, wf), ("global", 3, 4)),
    )
    for pol, expected in cases:
        got = (pol.cooldown_scope, pol.unanswered_cooldown_days, pol.declined_cooldown_days)
        assert got == expected


def test_balanced_category_cooldowns_clear_after_two_days_while_topic_stays_suppressed() -> None:
    policy = policy_from_settings(ProactivitySettings(), WritingFirst())
    t0 = _at_ny(5, 10).timestamp()
    declined_at = t0 + 300
    with closing(connect()) as database:

        def ask(topic: str, cat: str, day: int, hour: int) -> attention_budget.AttentionDecision:
            now = _at_ny(day, hour).timestamp()
            return check_offer(
                database, topic_key=topic, category=cat, now=now, zone=NY, policy=policy
            )

        record_offer(
            database, "t-ci", topic_key="topic:pr-101", category="ci_notifications", now=t0
        )
        mark_declined(
            database, "t-ci", now=declined_at, suppress_topic=True, category="ci_notifications"
        )
        day1 = ask("topic:pr-102", "ci_notifications", 6, 11)
        assert not day1.allow and day1.reason == "category_cooldown"
        assert day1.next_allowed_at == declined_at + 2 * 86400.0
        assert ask("topic:aws", "ops_infra", 6, 11).allow
        assert ask("topic:pr-102", "ci_notifications", 7, 11).allow
        same = ask("topic:pr-101", "ci_notifications", 12, 11)
        assert not same.allow and same.reason == "topic_declined"
        assert reopen_topic(database, "topic:pr-101", now=_at_ny(12, 11, 30).timestamp())
        assert ask("topic:pr-101", "ci_notifications", 12, 12).allow

        record_offer(database, "t-nl", topic_key="topic:digest-1", category="newsletters", now=t0)
        card_seen.mark(database, [("t-nl", "atlas")], now=t0 + 60)
        assert ask("topic:digest-2", "newsletters", 5, 22).allow
        unans = ask("topic:digest-2", "newsletters", 6, 11)
        assert not unans.allow and unans.reason == "category_cooldown"
        assert unans.next_allowed_at == t0 + 2 * 86400.0
        assert ask("topic:digest-2", "newsletters", 7, 10).allow
