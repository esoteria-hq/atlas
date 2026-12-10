"""Rolling hourly and daily USD spend cap calculations for circuit-breaker enforcement."""

import math
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from atlas import config

HOURLY_WINDOW_SECONDS = 3600.0
DAILY_WINDOW_SECONDS = 86400.0
_EPS = 1e-9

type SpendWindow = Literal["hourly", "daily"]


@dataclass(frozen=True)
class SpendLimitHit:
    """Details of a rolling spend window that would be exceeded by a new reservation."""

    window: SpendWindow
    spent_usd: float
    cap_usd: float
    resets_at: float


@dataclass(frozen=True)
class SpendCheckResult:
    """Rolling hourly and daily spend totals against configured caps, with any tripped breaker."""

    hourly_spent_usd: float
    hourly_cap_usd: float | None
    daily_spent_usd: float
    daily_cap_usd: float | None
    hit: SpendLimitHit | None = None


@dataclass(frozen=True)
class SpendSnapshot:
    """Current rolling hourly and daily spend alongside the profile's configured caps."""

    hourly_spent_usd: float
    hourly_cap_usd: float | None
    daily_spent_usd: float
    daily_cap_usd: float | None


@dataclass(frozen=True)
class _WindowConfig:
    window: SpendWindow
    window_seconds: float
    cap_usd: float | None


def check(
    database: sqlite3.Connection,
    *,
    now: float,
    amount: float = 0.0,
    policy: config.ExecutionPolicy | None = None,
) -> SpendCheckResult:
    """Check whether reserving `amount` USD at `now` would breach the profile's rolling hourly or
    daily spend cap, returning exact `resets_at` timestamps when tripped."""
    effective = policy if policy is not None else config.execution_policy()
    daily_charges = _window_charges(database, window_start=now - DAILY_WINDOW_SECONDS)
    hourly_start = now - HOURLY_WINDOW_SECONDS
    hourly_charges = [pair for pair in daily_charges if pair[0] > hourly_start]

    hourly_spent, hourly_hit = _evaluate_window(
        _WindowConfig("hourly", HOURLY_WINDOW_SECONDS, effective.hourly_spend_cap_usd),
        hourly_charges,
        now=now,
        amount=amount,
    )
    daily_spent, daily_hit = _evaluate_window(
        _WindowConfig("daily", DAILY_WINDOW_SECONDS, effective.daily_spend_cap_usd),
        daily_charges,
        now=now,
        amount=amount,
    )
    if hourly_hit is not None and daily_hit is not None:
        hit = daily_hit if daily_hit.resets_at >= hourly_hit.resets_at else hourly_hit
    else:
        hit = hourly_hit or daily_hit
    return SpendCheckResult(
        hourly_spent_usd=hourly_spent,
        hourly_cap_usd=effective.hourly_spend_cap_usd,
        daily_spent_usd=daily_spent,
        daily_cap_usd=effective.daily_spend_cap_usd,
        hit=hit,
    )


def snapshot(
    database: sqlite3.Connection,
    *,
    now: float,
    policy: config.ExecutionPolicy | None = None,
) -> SpendSnapshot:
    """Return current rolling 1-hour and 24-hour spend totals and configured caps."""
    checked = check(database, now=now, amount=0.0, policy=policy)
    return SpendSnapshot(
        hourly_spent_usd=checked.hourly_spent_usd,
        hourly_cap_usd=checked.hourly_cap_usd,
        daily_spent_usd=checked.daily_spent_usd,
        daily_cap_usd=checked.daily_cap_usd,
    )


def save_caps(
    *,
    hourly_cap_usd: float | None,
    daily_cap_usd: float | None,
) -> config.ExecutionPolicy:
    """Persist rolling hourly and daily USD spend caps under `execution:` in `config.yaml`,
    leaving other execution settings untouched. `None` clears the corresponding cap."""
    for name, value in (
        ("hourly_spend_cap_usd", hourly_cap_usd),
        ("daily_spend_cap_usd", daily_cap_usd),
    ):
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError(f"{name} must be a positive USD amount or unset.")
    raw = config.setting("execution")
    updated: dict[str, object] = dict(cast(dict[str, object], raw)) if isinstance(raw, dict) else {}
    if hourly_cap_usd is None:
        updated.pop("hourly_spend_cap_usd", None)
    else:
        updated["hourly_spend_cap_usd"] = round(float(hourly_cap_usd), 4)
    if daily_cap_usd is None:
        updated.pop("daily_spend_cap_usd", None)
    else:
        updated["daily_spend_cap_usd"] = round(float(daily_cap_usd), 4)
    filtered = {k: v for k, v in updated.items() if k not in {"task_usd", "profile_day_usd"}}
    validated = config.ExecutionPolicy.model_validate(filtered)
    config.save_value("execution", updated)
    return validated


def _window_charges(
    database: sqlite3.Connection, *, window_start: float
) -> list[tuple[float, float]]:
    """All charges strictly after `window_start`, oldest first: recorded LLM `usage` plus
    unsettled `call_allowances` (`reserved`/`uncertain`) and billed non-model allowances,
    avoiding double-counting settled model calls."""
    rows = database.execute(
        "SELECT created_at, cost_usd FROM usage WHERE created_at > ? AND cost_usd > 0 "
        "UNION ALL "
        "SELECT created_at, amount FROM call_allowances "
        "WHERE status IN ('reserved', 'uncertain') AND created_at > ? AND amount > 0 "
        "UNION ALL "
        "SELECT created_at, actual_usd FROM call_allowances "
        "WHERE status = 'billed' AND kind != 'model' AND created_at > ? AND actual_usd > 0 "
        "ORDER BY created_at ASC",
        (window_start, window_start, window_start),
    ).fetchall()
    return [(float(created_at), float(cost)) for created_at, cost in rows]


def _evaluate_window(
    spec: _WindowConfig,
    charges: list[tuple[float, float]],
    *,
    now: float,
    amount: float,
) -> tuple[float, SpendLimitHit | None]:
    spent = sum(cost for _, cost in charges)
    if spec.cap_usd is None or spent + amount <= spec.cap_usd + _EPS:
        return spent, None
    if amount > spec.cap_usd + _EPS:
        resets_at = (
            (charges[-1][0] + spec.window_seconds) if charges else (now + spec.window_seconds)
        )
    else:
        remaining = spent
        resets_at = now + spec.window_seconds
        for created_at, cost in charges:
            remaining -= cost
            resets_at = created_at + spec.window_seconds
            if remaining + amount <= spec.cap_usd + _EPS:
                break
    return spent, SpendLimitHit(
        window=spec.window,
        spent_usd=spent,
        cap_usd=spec.cap_usd,
        resets_at=resets_at,
    )
