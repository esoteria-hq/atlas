"""Fence archived profile work before its cloud computer and Linux user are retired."""

import sqlite3
import time

from atlas.store import tasks
from atlas.store.db import transaction


def retire(database: sqlite3.Connection) -> None:
    """Stop all recorded work and disable schedules; completed receipts remain for retention."""
    now = time.time()  # noqa: TID251 - written before the clock rule
    with transaction(database):
        for task in tasks.list_tasks(database):
            if task.parent_id is None and not tasks.terminal(task):
                tasks.stop(database, task.id, now=now)
        database.execute("UPDATE routines SET enabled=0")
        database.execute("UPDATE tasks SET owner=NULL,lease_until=0,epoch=epoch+1")
