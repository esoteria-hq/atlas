"""The real time, where it enters the harness as the default clock a caller or test replaces."""

from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC)
