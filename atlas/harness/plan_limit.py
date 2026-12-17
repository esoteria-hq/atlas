"""A run's turn that met the usage limit of the user's own plan or free tier; and the plan's usage
windows as Codex and Claude Code report them on the way (`store.subscription_limits`), for the
composer's usage ring."""

from typing import TYPE_CHECKING, cast

from atlas.harness.events import MessageComplete
from atlas.store import subscription_limits, task_progress
from atlas.store.subscription_limits import LimitStatus, LimitWindow
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from claude_agent_sdk.types import RateLimitInfo

    from atlas.harness.loop import RunContext
    from atlas.store.sessions import JsonObject


def waits(run: "RunContext", total: Usage, resets_at: float | None) -> MessageComplete | None:
    """The run's ending when its task now waits for the plan to reset at `resets_at` (Unix seconds,
    None when the plan didn't say): a yield its task carries on from, nothing it did lost or done
    again. None when the turn ends saying so instead: the user's own turn, or a task that no longer
    owns its run."""
    task, of = run.tool_context.run_state.task, run.tool_context.run
    if (
        task is None
        or (task.trigger in task_progress.SOMEONE_WAITING and of.users_words)
        or of.in_compose
        or not task_progress.wait_for_plan(run.connection, task, now=run.now(), resets_at=resets_at)
    ):
        return None
    return MessageComplete("yielded", "", usage=total, retry_after=run.now())


def codex_reported(run: "RunContext", limits: "JsonObject") -> None:
    """Keep the windows of Codex's `account/rateLimits/updated`."""
    subscription_limits.record_windows(
        run.connection, "chatgpt", codex_windows(limits), now=run.now()
    )


def claude_reported(run: "RunContext", limit: "RateLimitInfo") -> None:
    """Keep the window of Claude Code's `RateLimitEvent`, whatever its status."""
    subscription_limits.record_windows(
        run.connection, "claude", [claude_window(limit)], now=run.now()
    )


_CODEX_LABELS = {300: "5-hour window", 10080: "7-day window"}


def codex_windows(limits: "JsonObject") -> list[LimitWindow]:
    """Codex's `primary` and `secondary` windows, each with how much of it is used
    (`usedPercent`), when it resets (`resetsAt`) and how long it is (`windowDurationMins`)."""
    found: list[LimitWindow] = []
    for key in ("primary", "secondary"):
        window = limits.get(key)
        if not isinstance(window, dict):
            continue
        window = cast("JsonObject", window)
        used, resets = _number(window.get("usedPercent")), _number(window.get("resetsAt"))
        if used is None:
            continue
        minutes = window.get("windowDurationMins")
        minutes = minutes if isinstance(minutes, int) and not isinstance(minutes, bool) else None
        percent = subscription_limits.clamped(used)
        found.append(
            LimitWindow(
                key=key,
                label=_codex_label(minutes, key),
                used_percent=percent,
                resets_at=resets,
                status=subscription_limits.status_of(percent),
                window_minutes=minutes,
            )
        )
    return found


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _codex_label(minutes: int | None, key: str) -> str:
    if minutes is None or minutes <= 0:
        return key.capitalize()
    if minutes in _CODEX_LABELS:
        return _CODEX_LABELS[minutes]
    if minutes % 1440 == 0:
        return f"{minutes // 1440}-day window"
    if minutes >= 60:
        return f"{minutes // 60}-hour window"
    return f"{minutes}-minute window"


_CLAUDE_WINDOWS: dict[str, tuple[str, int | None]] = {
    "five_hour": ("5-hour window", 300),
    "seven_day": ("7-day window", 10080),
    "seven_day_sonnet": ("7-day Sonnet", 10080),
    "seven_day_opus": ("7-day Opus", 10080),
    "overage": ("Extra usage", None),
}


def claude_window(limit: "RateLimitInfo") -> LimitWindow:
    """The window a `RateLimitEvent` reports: `rejected` is used up, `allowed_warning` near it;
    how much is used from its `utilization` (0..1) when Claude Code gives one."""
    label, minutes = _CLAUDE_WINDOWS.get(limit.rate_limit_type or "", ("Plan window", None))
    if limit.utilization is not None:
        used = subscription_limits.clamped(limit.utilization * 100.0)
    elif limit.status == "allowed_warning":
        used = subscription_limits.WARNING_PERCENT
    else:
        used = 0.0
    status: LimitStatus = "ok"
    if limit.status == "rejected":
        used, status = subscription_limits.REACHED_PERCENT, "reached"
    elif limit.status == "allowed_warning":
        status = "warning"
    return LimitWindow(
        key=limit.rate_limit_type or "plan",
        label=label,
        used_percent=used,
        resets_at=None if limit.resets_at is None else float(limit.resets_at),
        status=status,
        window_minutes=minutes,
    )
