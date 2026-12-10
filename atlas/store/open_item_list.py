"""The open items as Operations' `Open` lists them (`open_item.list`): each with the chat the task
that started it is for, and that chat's work area. The user's moves first, then the nearest
deadline, then the oldest."""

import sqlite3
from dataclasses import dataclass

from atlas.store import chat_areas, open_items
from atlas.work_areas import WorkArea


@dataclass(frozen=True)
class Listed:
    item: open_items.Item
    # The chat the work that started it is for: a Subagent's item is its root task's chat's.
    session_id: str | None
    area: WorkArea | None


# Each task asked about with the session of the root task up its Subagents' chain.
_CHAT_OF = (
    "WITH RECURSIVE up(origin, parent_id, session_id) AS ("
    " SELECT id, parent_id, session_id FROM tasks WHERE id IN ({marks})"
    " UNION SELECT up.origin, t.parent_id, t.session_id FROM up"
    " JOIN tasks t ON t.id = up.parent_id)"
    " SELECT origin, session_id FROM up WHERE parent_id IS NULL"
)


def describe(database: sqlite3.Connection, items: list[open_items.Item]) -> list[Listed]:
    """Attach each item's origin chat session and work area."""
    origins = sorted({item.origin_task_id for item in items if item.origin_task_id})
    chats: dict[str, str] = {}
    if origins:
        rows = database.execute(_CHAT_OF.format(marks=",".join("?" * len(origins))), origins)
        chats = {str(origin): str(session) for origin, session in rows}
    areas = chat_areas.areas(database, chats.values())
    return [
        Listed(item, chat, areas.get(chat) if chat else None)
        for item in items
        for chat in [chats.get(item.origin_task_id or "")]
    ]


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
