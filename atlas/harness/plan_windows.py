"""One limit of a plan, as each plan's reader gives it (`plan_usage`, `gemini_usage`)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    """What the limit is called, how much of it is used (0 to 100), when it starts again (Unix
    seconds; None when the plan didn't say), and the one model it is for (None: all of them)."""

    label: str
    used_percent: float
    resets_at: float | None
    model: str | None = None


def number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def percent(used: float) -> float:
    return round(min(100.0, max(0.0, used)), 1)
