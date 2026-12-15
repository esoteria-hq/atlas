"""The open items as Operations' `Open` lists them (`open_item.list`): each with the chat the task
that started it is for, and that chat's work area. The user's moves first, then the nearest
deadline, then the oldest."""

import sqlite3
from dataclasses import dataclass
from typing import cast

from atlas.store import chat_areas, open_items
from atlas.work_areas import WorkArea


@dataclass(frozen=True)
class Listed:
    item: open_items.Item
    # The chat the work that started it is for: a Subagent's item is its root task's chat's.
    session_id: str | None
    area: WorkArea | None


# Each task asked about with the session of the root task up its Subagents' chain, and whether
# that root task was a round (round sessions do not lend their area to items found by a Tune check).
_CHAT_OF = (
    "WITH RECURSIVE up(origin, parent_id, session_id, trigger) AS ("
    " SELECT id, parent_id, session_id, trigger FROM tasks WHERE id IN ({marks})"
    " UNION SELECT up.origin, t.parent_id, t.session_id, t.trigger FROM up"
    " JOIN tasks t ON t.id = up.parent_id)"
    " SELECT origin, session_id, trigger FROM up WHERE parent_id IS NULL"
)

# Newest Wake-up session with an area for each listed item, matching work_area_rules.open_item_area.
_WAKE_AREA_OF = (
    "SELECT c.open_item_id, s.area FROM execution_cards c"
    " JOIN tasks t ON t.id = c.task_id"
    " JOIN sessions s ON s.id = t.session_id"
    " WHERE c.open_item_id IN ({marks}) AND s.area IS NOT NULL"
    " ORDER BY c.scheduled_at DESC"
)


def describe(database: sqlite3.Connection, items: list[open_items.Item]) -> list[Listed]:
    """Attach each item's origin chat session and work area, matching work_area_rules."""
    origins = sorted({item.origin_task_id for item in items if item.origin_task_id})
    chats: dict[str, str] = {}
    round_origins: set[str] = set()
    if origins:
        rows = database.execute(_CHAT_OF.format(marks=",".join("?" * len(origins))), origins)
        for origin, session, trigger in rows:
            origin_id = str(origin)
            chats[origin_id] = str(session)
            if trigger == "round":
                round_origins.add(origin_id)
    non_round_chats = [
        session for origin_id, session in chats.items() if origin_id not in round_origins
    ]
    areas = chat_areas.areas(database, non_round_chats)
    missing_ids = [
        item.id
        for item in items
        if (
            not item.origin_task_id
            or item.origin_task_id in round_origins
            or areas.get(chats.get(item.origin_task_id, "")) is None
        )
    ]
    wake_areas: dict[str, WorkArea] = {}
    if missing_ids:
        wake_rows = database.execute(
            _WAKE_AREA_OF.format(marks=",".join("?" * len(missing_ids))), missing_ids
        )
        for item_id, area in wake_rows:
            wake_areas.setdefault(str(item_id), cast(WorkArea, area))
    result: list[Listed] = []
    for item in items:
        origin = item.origin_task_id or ""
        chat = chats.get(origin)
        area = (
            areas.get(chat) if chat and origin not in round_origins else None
        ) or wake_areas.get(item.id)
        result.append(Listed(item, chat, area))
    return result


def page(
    database: sqlite3.Connection, *, area: WorkArea | None, offset: int, limit: int
) -> tuple[list[Listed], int]:
    """The open items of `area` (None: every one) from `offset`, at most `limit`, and how many
    there are in all."""
    listed = describe(database, open_items.open_now(database))
    if area is not None:
        listed = [one for one in listed if one.area == area]
    listed.sort(
        key=lambda one: (
            one.item.waiting_on != "user",
            one.item.deadline is None,
            one.item.deadline or 0.0,
            one.item.created_at,
        )
    )
    return listed[offset : offset + limit], len(listed)
