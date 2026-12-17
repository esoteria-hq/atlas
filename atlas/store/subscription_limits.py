"""The latest usage windows the user's own plan reported: ChatGPT's through Codex
(`account/rateLimits/updated`) and Claude's through Claude Code (`RateLimitEvent`), one row per
window, for the composer's usage ring (`model_key.usage`). A window whose reset has gone by reads
as fresh, never as still used up."""

import sqlite3
from dataclasses import dataclass, replace
from typing import Literal

from atlas.store.db import transaction

type Subscription = Literal["chatgpt", "claude"]
type LimitStatus = Literal["ok", "warning", "reached"]

WARNING_PERCENT = 80.0
REACHED_PERCENT = 100.0


@dataclass(frozen=True)
class LimitWindow:
    """One plan window: how much of it is used (0..100) and when it resets (Unix seconds)."""

    key: str
    label: str
    used_percent: float
    resets_at: float | None
    status: LimitStatus
    window_minutes: int | None = None
    updated_at: float = 0.0


def status_of(used_percent: float) -> LimitStatus:
    """Reached at 100% used, a warning from 80%, else ok."""
    if used_percent >= REACHED_PERCENT:
        return "reached"
    if used_percent >= WARNING_PERCENT:
        return "warning"
    return "ok"


def clamped(used_percent: float) -> float:
    return round(min(100.0, max(0.0, used_percent)), 1)


def record_windows(
    database: sqlite3.Connection,
    subscription: Subscription,
    windows: list[LimitWindow],
    *,
    now: float,
) -> None:
    """Keep each window reported as the latest of its kind; windows not reported stay as they
    were (Claude Code reports one window at a time)."""
    if not windows:
        return
    with transaction(database):
        database.executemany(
            "INSERT INTO subscription_limits (subscription, window_key, label, used_percent,"
            " resets_at, level, window_minutes, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (subscription, window_key) DO UPDATE SET label = excluded.label,"
            " used_percent = excluded.used_percent, resets_at = excluded.resets_at,"
            " level = excluded.level, window_minutes = excluded.window_minutes,"
            " updated_at = excluded.updated_at",
            [
                (
                    subscription,
                    each.key,
                    each.label,
                    clamped(each.used_percent),
                    each.resets_at,
                    each.status,
                    each.window_minutes,
                    now,
                )
                for each in windows
            ],
        )


def read_windows(
    database: sqlite3.Connection, subscription: Subscription, *, now: float
) -> list[LimitWindow]:
    """The subscription's windows, shortest first; one whose reset has gone by (or, with no reset
    given, whose whole length has passed since it was reported) reads as fresh: nothing used, ok,
    its next reset unknown until the plan reports it again."""
    rows = database.execute(
        "SELECT window_key, label, used_percent, resets_at, level, window_minutes, updated_at"
        " FROM subscription_limits WHERE subscription = ?"
        " ORDER BY window_minutes IS NULL, window_minutes, window_key",
        (subscription,),
    ).fetchall()
    windows = [
        LimitWindow(
            key=key,
            label=label,
            used_percent=float(used),
            resets_at=None if resets_at is None else float(resets_at),
            status=level,
            window_minutes=minutes,
            updated_at=float(updated_at),
        )
        for key, label, used, resets_at, level, minutes, updated_at in rows
    ]
    return [_fresh(each) if _has_reset(each, now) else each for each in windows]


def _has_reset(window: LimitWindow, now: float) -> bool:
    if window.resets_at is not None:
        return window.resets_at <= now
    return window.window_minutes is not None and (
        window.updated_at + window.window_minutes * 60.0 <= now
    )


def _fresh(window: LimitWindow) -> LimitWindow:
    return replace(window, used_percent=0.0, resets_at=None, status="ok")
