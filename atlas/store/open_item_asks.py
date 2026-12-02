"""The user's own request behind an Open item, in their words: what the Decision model reads of an
item it may match a change to, and what a Wake-up on news about the item is told the user asked to
hear (ESO-285)."""

import sqlite3

from atlas.store import execution_cards, tasks
from atlas.store.open_items import Item
from atlas.text_security import redact

# The most of the user's own request an item carries.
_ASKED_CHARS = 300


def asked_words(database: sqlite3.Connection, item: Item) -> str | None:
    """The user's own request behind the item: the words of the first work they asked for that
    made it or wrote onto it; None when only Atlas's own work did. Writing onto it counts because
    a chat asked to watch what an item Atlas opened already cites writes onto that item (live
    2026-11-18, run 2026-11-18-15-12-45-2138). The item's words are Atlas's, which can leave the
    ask out: live 2026-11-16 (evals/noise), a watch kept as a pull request's title left Jev
    guessing whether the user asked to hear of a passed check."""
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
