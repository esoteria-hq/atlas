"""Spends on a prospect list: the `credits.spend` cards naming its `list_id`, waiting on the user's
yes (`pending`) or under way (`sending`), which say which column Atlas is about to fill or is
filling now."""

import sqlite3
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ListSpend:
    card_id: str
    list_id: str
    # The payload's `work`: `apollo.emails`, `clay.research`.
    work: str
    status: Literal["pending", "sending"]


def list_spends(database: sqlite3.Connection) -> list[ListSpend]:
    """Every spend on a prospect list waiting on the user or under way, oldest first."""
    rows = database.execute(
        "SELECT id, json_extract(payload, '$.list_id'), json_extract(payload, '$.work'), status"
        " FROM approvals WHERE kind = 'credits.spend' AND status IN ('pending', 'sending')"
        " AND json_extract(payload, '$.list_id') IS NOT NULL ORDER BY created_at, rowid"
    ).fetchall()
    return [ListSpend(str(i), str(listed), str(work), status) for i, listed, work, status in rows]
