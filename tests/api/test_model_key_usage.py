"""The composer's usage ring (`model_key.usage`): what the model calls of the last day, week and
session used and cost, and the live windows of the user's ChatGPT (Codex) or Claude (Claude Code)
plan, as each program reports them, with a used-up window or a held limit said plainly."""

from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from claude_agent_sdk.types import RateLimitInfo

from atlas import config
from atlas.harness import claude_turns, codex_turns, plan_limit
from atlas.store import model_holds, subscription_limits, usage
from atlas.store.db import connect
from atlas.store.subscription_limits import LimitWindow
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_claude import FakeClaude
from tests.fakes.fake_codex import FakeCodex

type Json = dict[str, Any]

NOW = 1_800_000_000.0


def _codex_limits(primary: Json | None, secondary: Json | None) -> Json:
    return {"primary": primary, "secondary": secondary, "planType": "plus"}


def test_codex_reports_both_windows_with_how_much_is_used_and_when_each_resets() -> None:
    windows = plan_limit.codex_windows(
        _codex_limits(
            {"usedPercent": 42, "windowDurationMins": 300, "resetsAt": int(NOW + 3600)},
            {"usedPercent": 85.5, "windowDurationMins": 10080, "resetsAt": int(NOW + 86400)},
        )
    )

    assert windows == [
        LimitWindow("primary", "5-hour window", 42.0, NOW + 3600, "ok", 300),
        LimitWindow("secondary", "7-day window", 85.5, NOW + 86400, "warning", 10080),
    ]


def test_codex_windows_used_up_unusual_or_missing_are_named_plainly() -> None:
    windows = plan_limit.codex_windows(
        _codex_limits(
            {"usedPercent": 120, "windowDurationMins": 120, "resetsAt": int(NOW + 60)},
            {"usedPercent": 10},
        )
    )
    nothing = plan_limit.codex_windows(_codex_limits(None, {"usedPercent": "lots"}))

    assert windows == [
        LimitWindow("primary", "2-hour window", 100.0, NOW + 60, "reached", 120),
        LimitWindow("secondary", "Secondary", 10.0, None, "ok", None),
    ]
    assert nothing == []


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        (
            RateLimitInfo("allowed", int(NOW + 3600), "five_hour", utilization=0.234),
            LimitWindow("five_hour", "5-hour window", 23.4, NOW + 3600, "ok", 300),
        ),
        (
            RateLimitInfo("allowed_warning", int(NOW + 86400), "seven_day", utilization=0.91),
            LimitWindow("seven_day", "7-day window", 91.0, NOW + 86400, "warning", 10080),
        ),
        (
            RateLimitInfo("allowed_warning", None, "seven_day_sonnet"),
            LimitWindow("seven_day_sonnet", "7-day Sonnet", 80.0, None, "warning", 10080),
        ),
        (
            RateLimitInfo("rejected", int(NOW + 600), "seven_day_opus"),
            LimitWindow("seven_day_opus", "7-day Opus", 100.0, NOW + 600, "reached", 10080),
        ),
        (
            RateLimitInfo("allowed", None, None, utilization=1.7),
            LimitWindow("plan", "Plan window", 100.0, None, "ok", None),
        ),
    ],
)
def test_claude_reports_each_window_with_its_status_and_utilization(
    info: RateLimitInfo, expected: LimitWindow
) -> None:
    assert plan_limit.claude_window(info) == expected


def test_windows_kept_are_the_latest_of_each_and_read_shortest_first() -> None:
    with closing(connect()) as database:
        subscription_limits.record_windows(
            database,
            "claude",
            [LimitWindow("seven_day", "7-day window", 30.0, NOW + 86400, "ok", 10080)],
            now=NOW,
        )
        subscription_limits.record_windows(
            database,
            "claude",
            [LimitWindow("five_hour", "5-hour window", 50.0, NOW + 3600, "ok", 300)],
            now=NOW + 1,
        )
        subscription_limits.record_windows(
            database,
            "claude",
            [LimitWindow("five_hour", "5-hour window", 92.0, NOW + 3600, "warning", 300)],
            now=NOW + 2,
        )

        read = subscription_limits.read_windows(database, "claude", now=NOW + 3)
        other = subscription_limits.read_windows(database, "chatgpt", now=NOW + 3)

    assert read == [
        LimitWindow("five_hour", "5-hour window", 92.0, NOW + 3600, "warning", 300, NOW + 2),
        LimitWindow("seven_day", "7-day window", 30.0, NOW + 86400, "ok", 10080, NOW),
    ]
    assert other == []


def test_a_window_whose_reset_has_gone_by_reads_as_fresh_never_still_used_up() -> None:
    with closing(connect()) as database:
        subscription_limits.record_windows(
            database,
            "chatgpt",
            [
                LimitWindow("primary", "5-hour window", 100.0, NOW + 60, "reached", 300),
                LimitWindow("secondary", "7-day window", 40.0, None, "ok", 10080),
            ],
            now=NOW,
        )

        before = subscription_limits.read_windows(database, "chatgpt", now=NOW + 59)
        after = subscription_limits.read_windows(database, "chatgpt", now=NOW + 61)
        week_on = subscription_limits.read_windows(database, "chatgpt", now=NOW + 7 * 86400)

    assert [(each.used_percent, each.status) for each in before] == [
        (100.0, "reached"),
        (40.0, "ok"),
    ]
    assert [(each.used_percent, each.status, each.resets_at) for each in after] == [
        (0.0, "ok", None),
        (40.0, "ok", None),
    ]
    assert [(each.used_percent, each.status) for each in week_on] == [(0.0, "ok"), (0.0, "ok")]


def _record(session_id: str | None, at: float, tokens: int, cost: float) -> None:
    with closing(connect()) as database:
        usage.record_usage(
            database,
            session_id,
            task="run",
            model="gpt-6-luna",
            usage=usage.Usage(
                input_tokens=tokens,
                cached_tokens=tokens // 2,
                cache_write_tokens=tokens // 4,
                output_tokens=tokens // 10,
                cost_usd=cost,
            ),
            now=at,
            call_id=None,
        )


def test_atlass_own_model_shows_its_name_and_the_days_weeks_and_sessions_real_totals(
    rpc: Rpc, clock: MovableClock
) -> None:
    now = clock.now.timestamp()
    session = rpc.call("session.create")["session_id"]
    _record(session, now - 3600, 1000, 0.5)
    _record(None, now - 3 * 86400, 2000, 1.25)
    _record(session, now - 10 * 86400, 4000, 2.0)

    shown = rpc.call("model_key.usage", {"session_id": session})
    without = rpc.call("model_key.usage", {})

    assert shown["use"] == "atlas-key"
    assert shown["source"]["model"] == config.language_model().model
    assert shown["source"]["subscription_plan"] is None and shown["windows"] == []
    assert shown["today"] == {
        "input_tokens": 1000,
        "cached_tokens": 750,
        "output_tokens": 100,
        "cost_usd": 0.5,
        "calls": 1,
    }
    assert shown["week"] == {
        "input_tokens": 3000,
        "cached_tokens": 2250,
        "output_tokens": 300,
        "cost_usd": 1.75,
        "calls": 2,
    }
    assert shown["session"] == {
        "input_tokens": 5000,
        "cached_tokens": 3750,
        "output_tokens": 500,
        "cost_usd": 2.5,
        "calls": 2,
    }
    assert shown["limit"] is None
    assert without["session"] is None


def test_a_held_spend_or_allowance_limit_shows_as_reached_until_it_resets(
    rpc: Rpc, clock: MovableClock
) -> None:
    resets = clock.now + timedelta(hours=2)
    with closing(connect()) as database:
        model_holds.noted(
            database,
            "Your spend limit is reached.",
            cause="spend",
            now=clock.now.timestamp(),
            raises=True,
            kind="spend_limit",
            resets_at=resets.timestamp(),
        )

    held = rpc.call("model_key.usage", {})
    clock.now = resets + timedelta(seconds=1)
    after = rpc.call("model_key.usage", {})

    assert held["limit"] == {
        "resets_at": resets.timestamp(),
        "message": "Your spend limit is reached.",
    }
    assert after["limit"] is None


def test_chatgpts_live_windows_come_from_codex_and_its_limit_shows_as_reached(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    resets = clock.now + timedelta(minutes=40)
    fake_codex.at_its_limit(resets.timestamp())
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Research Acme")
    shown = rpc.call("model_key.usage", {"session_id": session})

    assert shown["use"] == "chatgpt-subscription"
    assert shown["source"]["subscription_plan"] == "ChatGPT"
    assert shown["source"]["model"]
    [window] = shown["windows"]
    assert {key: window[key] for key in window if key != "updated_at"} == {
        "key": "primary",
        "label": "5-hour window",
        "used_percent": 100.0,
        "resets_at": resets.timestamp(),
        "status": "reached",
        "window_minutes": 300,
    }
    assert shown["limit"] == {
        "resets_at": resets.timestamp(),
        "message": codex_turns.AT_ITS_LIMIT,
    }


def test_claudes_live_windows_come_from_claude_code_and_its_limit_shows_as_reached(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    resets = clock.now + timedelta(minutes=40)
    fake_claude.at_its_limit(resets.timestamp())
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Research Acme")
    shown = rpc.call("model_key.usage", {})

    assert shown["use"] == "claude-subscription"
    assert shown["source"]["subscription_plan"] == "Claude"
    [window] = shown["windows"]
    assert (window["key"], window["label"], window["used_percent"], window["status"]) == (
        "five_hour",
        "5-hour window",
        100.0,
        "reached",
    )
    assert window["resets_at"] == resets.timestamp()
    assert shown["limit"] is not None
    assert shown["limit"]["message"] == claude_turns.AT_ITS_LIMIT


def test_a_used_up_window_with_no_hold_still_says_the_plans_limit_is_reached(
    rpc: Rpc, fake_claude: FakeClaude, clock: MovableClock
) -> None:
    now = clock.now.timestamp()
    with closing(connect()) as database:
        subscription_limits.record_windows(
            database,
            "claude",
            [
                plan_limit.claude_window(
                    RateLimitInfo("allowed_warning", int(now + 86400), "seven_day", utilization=0.8)
                ),
                plan_limit.claude_window(RateLimitInfo("rejected", int(now + 600), "five_hour")),
            ],
            now=now,
        )

    shown = rpc.call("model_key.usage", {})
    clock.now += timedelta(minutes=11)
    reset = rpc.call("model_key.usage", {})

    assert [(each["key"], each["status"]) for each in shown["windows"]] == [
        ("five_hour", "reached"),
        ("seven_day", "warning"),
    ]
    assert shown["limit"] == {
        "resets_at": now + 600,
        "message": "Your Claude plan's 5-hour window is used up.",
    }
    assert [(each["key"], each["status"]) for each in reset["windows"]] == [
        ("five_hour", "ok"),
        ("seven_day", "warning"),
    ]
    assert reset["limit"] is None


def test_codex_rate_limits_read_populates_chatgpt_windows_immediately(
    rpc: Rpc, fake_codex: FakeCodex, clock: MovableClock
) -> None:
    resets = int((clock.now + timedelta(days=4)).timestamp())
    fake_codex.rate_limits = {
        "limitId": "codex",
        "primary": {"usedPercent": 21, "windowDurationMins": 10080, "resetsAt": resets},
        "secondary": None,
        "planType": "pro",
    }

    rpc.call("model_key.use_subscription", {"name": "chatgpt", "request_key": "rl-read-1"})
    shown = rpc.call("model_key.usage", {})

    assert shown["use"] == "chatgpt-subscription"
    assert shown["windows"] == [
        {
            "key": "primary",
            "label": "7-day window",
            "used_percent": 21.0,
            "resets_at": float(resets),
            "status": "ok",
            "window_minutes": 10080,
            "updated_at": clock.now.timestamp(),
        }
    ]
