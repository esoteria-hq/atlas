"""This Profile's Blitz share of Esoteria's one Blitz key, as it stands: the records Atlas's
lookups used this calendar month (UTC), and how many more they may ask for."""

import math
import sqlite3
from datetime import UTC, datetime

from atlas import config
from atlas.store import atlas_lookup_pauses as pauses
from atlas.store import sales_quotes as lookups

PAUSED_FOR = 3600.0
PAUSED = (
    "Atlas's lookups paused before the work finished: its data allowance was used up, so nothing"
    " more was charged."
)


def month(now: float) -> tuple[datetime, datetime]:
    began = datetime.fromtimestamp(now, UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    following = began.replace(year=began.year + began.month // 12, month=began.month % 12 + 1)
    return began, following


def used(database: sqlite3.Connection, now: float) -> int:
    """Known usage plus uncertain attempts' maxima this month, every quote's."""
    return lookups.records_since(database, month(now)[0].timestamp())


def left_to_ask(database: sqlite3.Connection, share: config.BlitzShare, now: float) -> int:
    """Records the lookups may still ask for this month: the share less what they used and what
    the lookups still asking claimed."""
    asked = used(database, now) + lookups.asking_now(database)
    return max(share.records_a_month - asked, 0)


def used_up(now: float) -> str:
    return (
        "Your share of Atlas's lookups is used up for this month: they start again on"
        f" {starts_again(now)}."
    )


def starts_again(now: float) -> str:
    following = month(now)[1]
    return f"{following:%B} {following.day}"


def paused_until(database: sqlite3.Connection, now: float) -> float | None:
    """When the pause on Atlas's lookups ends; None while they aren't paused."""
    return pauses.paused_until(database, now)


def pause(database: sqlite3.Connection, quote_id: str, now: float) -> None:
    """Blitz said the key's record allowance is used up (its 402): lookups pause for an hour."""
    pauses.pause(database, quote_id, at=now, until=now + PAUSED_FOR)


def refused(database: sqlite3.Connection, quote_id: str, until: float, now: float) -> str:
    pauses.pause(database, quote_id, at=now, until=until)
    return (
        "Atlas's data allowance is used up for now, so its lookups are paused and nothing was"
        f" charged: they start again in {_about(until - now)}."
    )


def paused(until: float, now: float) -> str:
    return (
        "Atlas's lookups are paused for now: its data allowance is used up. They start again in"
        f" {_about(until - now)}."
    )


def stopped(database: sqlite3.Connection, quote_id: str) -> str | None:
    """The receipt's word for a quote whose lookups a pause stopped; None for any other."""
    return PAUSED if pauses.stopped(database, quote_id) else None


def _about(seconds: float) -> str:
    minutes = math.ceil(seconds / 60)
    return "about a minute" if minutes <= 1 else f"about {minutes} minutes"
