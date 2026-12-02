"""How soon a card that needs the user does (.scratch/proactivity/spec.md; PR #94's ask): now when
its Open item's deadline is within hours or Atlas gave a specific urgent reason, today when the
deadline falls in the user's day, otherwise whenever."""

import sqlite3
from datetime import datetime
from typing import Literal

from atlas import config
from atlas.store import execution_cards, notifications, open_items

type Urgency = Literal["now", "today", "whenever"]
# A deadline this close makes a card "now".
_SOON = 4 * 3600.0


def of(database: sqlite3.Connection, card: execution_cards.Card, *, now: float) -> Urgency:
    if notifications.urgent_reason(database, card.task_id):
        return "now"
    item = open_items.get(database, card.open_item_id) if card.open_item_id else None
    if item is None or item.deadline is None:
        return "whenever"
    if item.deadline - now <= _SOON:
        return "now"
    zone = config.rep_timezone()
    same_day = (
        datetime.fromtimestamp(item.deadline, zone).date()
        == datetime.fromtimestamp(now, zone).date()
    )
    return "today" if same_day else "whenever"
