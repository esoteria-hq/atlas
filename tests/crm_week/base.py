"""Maya, the user of the CRM example week, and its days."""

from datetime import UTC, datetime

MAYA = "maya@northwind.io"


def october(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)
