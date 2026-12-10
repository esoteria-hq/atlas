"""Rolling hourly and daily USD spend cap circuit breakers, model_holds auto-clearing, and
atomic concurrency enforcement."""

import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from atlas import config, paths
from atlas.api import model_health
from atlas.store import allowances, db, model_holds, sessions, spend_limits, tasks, usage
from tests.fakes.clock import MovableClock


def _set_caps(*, hourly: float | None = None, daily: float | None = None) -> None:
    lines = ["execution:"]
    if hourly is not None:
        lines.append(f"  hourly_spend_cap_usd: {hourly}")
    if daily is not None:
        lines.append(f"  daily_spend_cap_usd: {daily}")
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("\n".join(lines) + "\n")


def _record_model_call(
    database: sqlite3.Connection,
    scope: allowances.ExecutionAllowance,
    *,
    cost_usd: float,
    session_id: str,
) -> None:
    reservation = allowances.reserve(cost_usd, profile=scope)
    allowances.settle(reservation, cost_usd)
    usage.record_usage(
        database,
        session_id,
        task="run",
        model="gpt-6-luna",
        usage=usage.Usage(input_tokens=1000, output_tokens=200, cost_usd=cost_usd),
        now=scope.clock().timestamp(),
        call_id=None,
    )


def test_execution_policy_reads_spend_caps_and_still_strips_retired_keys() -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(
        "execution:\n"
        "  task_usd: 1.0\n"
        "  profile_day_usd: 10.0\n"
        "  hourly_spend_cap_usd: 2.5\n"
        "  daily_spend_cap_usd: 25.0\n"
    )
    policy = config.execution_policy()
    assert policy.hourly_spend_cap_usd == 2.5
    assert policy.daily_spend_cap_usd == 25.0

    paths.config_file().write_text("execution:\n  hourly_spend_cap_usd: 0\n")
    with pytest.raises(ValueError, match="hourly_spend_cap_usd"):
        config.execution_policy()


def test_hourly_spend_cap_trips_model_hold_and_auto_clears_after_resets_at() -> None:
    _set_caps(hourly=2.0)
    clock = MovableClock(datetime(2026, 12, 10, 0, 0, tzinfo=UTC))
    start_ts = clock().timestamp()

    with closing(db.connect()) as database:
        session_id = uuid.uuid4().hex
        sessions.create_session(
            database, session_id, source="chat", model="gpt-6-luna", now=start_ts
        )
        scope = allowances.ExecutionAllowance(database, None, clock)

        # 8 calls x $0.25 = $2.00 (10s apart). Settled model calls must not double-count.
        for _ in range(8):
            _record_model_call(database, scope, cost_usd=0.25, session_id=session_id)
            clock.now += timedelta(seconds=10)

        snap = spend_limits.snapshot(database, now=clock().timestamp())
        assert snap.hourly_spent_usd == pytest.approx(2.0)
        assert snap.hourly_cap_usd == 2.0

        # 9th call breaches the $2.00 hourly cap.
        with pytest.raises(allowances.SpendLimitExceeded) as exc_info:
            allowances.reserve(0.25, profile=scope)

        err = exc_info.value
        assert err.window == "hourly"
        assert err.spent_usd == pytest.approx(2.0)
        assert err.cap_usd == 2.0
        # First charge at start_ts ages out at start_ts + 3600, freeing $0.25.
        assert err.resets_at == pytest.approx(start_ts + 3600.0)

        # model_holds records spend_limit with exact resets_at.
        hold = model_holds.raised(database, now=clock().timestamp())
        assert hold is not None
        assert hold.kind == "spend_limit"
        assert hold.resets_at == pytest.approx(start_ts + 3600.0)

        health = model_health.reported(database, atlas_key=True, now=clock().timestamp())
        assert health.kind == "spend_limit"
        assert health.resets_at == pytest.approx(start_ts + 3600.0)

        # Even after TRY_EVERY (60s), try_again must NOT clear a spend_limit hold early.
        clock.now += timedelta(seconds=model_holds.TRY_EVERY + 5)
        model_holds.try_again(database, now=clock().timestamp())
        assert model_holds.raised(database, now=clock().timestamp()) is not None

        # Advance just before resets_at: still blocked.
        clock.now = datetime.fromtimestamp(start_ts + 3599.0, UTC)
        assert model_holds.raised(database, now=clock().timestamp()) is not None
        with pytest.raises(allowances.SpendLimitExceeded):
            allowances.reserve(0.25, profile=scope)

        # Advance to exact resets_at: oldest charge ages out, hold auto-clears, work resumes!
        clock.now = datetime.fromtimestamp(start_ts + 3600.0, UTC)
        assert model_holds.raised(database, now=clock().timestamp()) is None
        model_holds.try_again(database, now=clock().timestamp())
        assert model_holds.problem(database) is None

        resumed = allowances.reserve(0.25, profile=scope)
        assert resumed is not None
        allowances.settle(resumed, 0.25)


def test_daily_spend_cap_trips_across_hours_and_resets_after_24h() -> None:
    _set_caps(hourly=5.0, daily=3.0)
    clock = MovableClock(datetime(2026, 12, 10, 0, 0, tzinfo=UTC))
    first_ts = clock().timestamp()

    with closing(db.connect()) as database:
        session_id = uuid.uuid4().hex
        sessions.create_session(
            database, session_id, source="chat", model="gpt-6-luna", now=first_ts
        )
        scope = allowances.ExecutionAllowance(database, None, clock)

        # $1.00 per hour for 3 hours: hourly spend is well under $5.00, daily reaches $3.00.
        for _ in range(3):
            _record_model_call(database, scope, cost_usd=1.0, session_id=session_id)
            clock.now += timedelta(hours=2)

        with pytest.raises(allowances.SpendLimitExceeded) as exc_info:
            allowances.reserve(0.50, profile=scope)

        err = exc_info.value
        assert err.window == "daily"
        assert err.spent_usd == pytest.approx(3.0)
        assert err.cap_usd == 3.0
        assert err.resets_at == pytest.approx(first_ts + 86400.0)

        # Once 24 hours have passed since first_ts, $1.00 ages out and $0.50 fits.
        clock.now = datetime.fromtimestamp(first_ts + 86400.0, UTC)
        model_holds.try_again(database, now=clock().timestamp())
        assert model_holds.problem(database) is None
        res = allowances.reserve(0.50, profile=scope)
        assert res is not None
        allowances.settle(res, 0.50)


def test_unsettled_and_non_model_allowances_count_without_double_counting_billed_models() -> None:
    _set_caps(hourly=1.0)
    clock = MovableClock(datetime(2026, 12, 10, 0, 0, tzinfo=UTC))
    start_ts = clock().timestamp()

    with closing(db.connect()) as database:
        session_id = uuid.uuid4().hex
        sessions.create_session(
            database, session_id, source="chat", model="gpt-6-luna", now=start_ts
        )
        scope = allowances.ExecutionAllowance(database, None, clock)

        # 1) Settled model call ($0.30) -> in usage AND call_allowances(billed, kind='model').
        _record_model_call(database, scope, cost_usd=0.30, session_id=session_id)
        # 2) In-flight reserved model call ($0.30) -> only in call_allowances(reserved).
        in_flight = allowances.reserve(0.30, profile=scope)
        # 3) Settled non-model image call ($0.20) -> only in call_allowances(billed, kind='image').
        img = allowances.reserve(0.20, profile=scope, kind=allowances.IMAGE)
        allowances.settle(img, 0.20)
        # 4) Uncertain call ($0.10) -> in call_allowances(uncertain).
        uncertain = allowances.reserve(0.10, profile=scope)
        allowances.settle(uncertain, None)

        snap = spend_limits.snapshot(database, now=clock().timestamp())
        assert snap.hourly_spent_usd == pytest.approx(0.90)

        # $0.10 fits (total $1.00), $0.15 trips!
        with pytest.raises(allowances.SpendLimitExceeded):
            allowances.reserve(0.15, profile=scope)

        allowances.settle(in_flight, 0.30)


def test_concurrent_reservations_cannot_slip_past_cap() -> None:
    _set_caps(hourly=1.0)
    clock = MovableClock(datetime(2026, 12, 10, 0, 0, tzinfo=UTC))
    # Ensure DB is migrated before worker threads open independent connections.
    with closing(db.connect()):
        pass

    barrier = threading.Barrier(8)
    granted: list[str] = []
    rejected: list[Exception] = []
    lock = threading.Lock()

    def worker() -> None:
        conn = db.open_database()
        conn.execute("PRAGMA busy_timeout=5000")
        try:
            scope = allowances.ExecutionAllowance(conn, None, clock)
            barrier.wait()
            try:
                res = allowances.reserve(0.25, profile=scope)
                assert res is not None
                with lock:
                    granted.append(res[1])
            except allowances.SpendLimitExceeded as err:
                with lock:
                    rejected.append(err)
        finally:
            conn.close()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Cap is $1.00 and each reservation is $0.25 -> strictly 4 granted, 4 rejected.
    assert len(granted) == 4
    assert len(rejected) == 4
    with closing(db.connect()) as database:
        snap = spend_limits.snapshot(database, now=clock().timestamp())
        assert snap.hourly_spent_usd == pytest.approx(1.0)


def test_spend_limit_expiry_releases_held_tasks() -> None:
    _set_caps(hourly=1.0)
    clock = MovableClock(datetime(2026, 12, 10, 0, 0, tzinfo=UTC))
    start_ts = clock().timestamp()

    with closing(db.connect()) as database:
        session_id = uuid.uuid4().hex
        sessions.create_session(
            database, session_id, source="chat", model="gpt-6-luna", now=start_ts
        )
        msg_id = sessions.add_message(
            database, session_id, sessions.Message("user", "Run"), now=start_ts
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=msg_id,
            instruction="Run",
            trigger="chat",
            toolset="chat",
            owner="engine",
            now=start_ts,
        )
        model_holds.hold(
            database,
            task,
            "Hourly spend cap reached ($1.00 / $1.00 USD).",
            cause="hourly spend cap ($1.00 USD)",
            now=start_ts,
            raises=True,
            kind="spend_limit",
            resets_at=start_ts + 3600.0,
        )
        tasks.finish(database, task, "waiting", now=start_ts + 1, wait_reason=model_holds.MODEL)

        model_holds.try_again(database, now=start_ts + 3600.0)

        found = tasks.find(database, task.id)
        assert found is not None
        assert (found.status, found.wait_reason) == ("ready", None)
        assert model_holds.problem(database) is None
