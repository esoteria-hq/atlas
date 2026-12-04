"""Profile defaults for the Rolodex's readings (.scratch/rolodex-wiki/spec.md, Reading)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RolodexSettings:
    """How the Rolodex is read, from config.yaml's `rolodex:`."""

    # The time from which the day's reading (the first hourly one at or after it, which reads
    # Slack and lints) starts, on the user's clock (HH:MM).
    reading_time: str = "21:00"
    # What readings may spend, in US dollars: the first fill in all, then each day. None: no
    # limit, a self-hosted Atlas's own (its user's model pays) unless config.yaml sets one.
    first_fill_usd: float | None = 100.0
    daily_usd: float | None = 5.0
