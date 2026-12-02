"""When Atlas last looked at each product of each connection: a round that went over it (its
WriteRoundNote's apps), or a Wake-up that read it for one change, each kind keeping its latest look.
A round opens with them, so it reads what's new since."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

type LookedBy = Literal["round", "wake_up"]


@dataclass(frozen=True)
class Looks:
    """A product's latest look of each kind; None while that kind never looked."""

    round_at: float | None = None
    wake_up_at: float | None = None


def looked(
    database: sqlite3.Connection, connection_id: str, product: str, by: LookedBy, at: float
) -> None:
    """Atlas looked at `product` of `connection_id` at `at`; an earlier look never replaces a
    later one."""
    database.execute(
        "INSERT INTO last_looked(connection_id,product,looked_by,looked_at) VALUES(?,?,?,?) "
        "ON CONFLICT(connection_id,product,looked_by) DO UPDATE SET "
        "looked_at=max(looked_at,excluded.looked_at)",
        (connection_id, product, by, at),
    )


def every(database: sqlite3.Connection) -> dict[tuple[str, str], Looks]:
    """Every product's looks, by (connection_id, product)."""
    found: dict[tuple[str, str], Looks] = {}
    for connection_id, product, by, at in database.execute(
        "SELECT connection_id,product,looked_by,looked_at FROM last_looked"
    ):
        key = (connection_id, product)
        before = found.get(key, Looks())
        found[key] = Looks(at, before.wake_up_at) if by == "round" else Looks(before.round_at, at)
    return found
