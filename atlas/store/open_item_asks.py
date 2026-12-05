"""The user's own request behind an Open item, in their words."""

import sqlite3

from atlas.store import execution_cards, tasks
from atlas.store.open_items import Item
from atlas.text_security import redact

_ASKED_CHARS = 300


def asked_words(database: sqlite3.Connection, item: Item) -> str | None:
    """The words of the first work the user asked for that made the item or wrote onto it; None
    when only Atlas's own work did."""
    written = [item.origin_task_id] + [
        row[0]
        for row in database.execute(
            "SELECT task_id FROM open_item_history WHERE item_id=? ORDER BY revision", (item.id,)
        )
    ]
    for task_id in dict.fromkeys(written):
        task = tasks.find(database, task_id) if task_id else None
        if task is None:
            continue
        root = tasks.root(database, task)
        if not execution_cards.atlas_initiated(database, root.id):
            return redact(" ".join(root.instruction.split()))[:_ASKED_CHARS]
    return None
