"""Atomic checklist fences through the public Task store interface."""

from contextlib import closing

import pytest

from atlas.store import checkpoints, sessions, task_directions, task_todos, tasks
from atlas.store.db import connect


@pytest.mark.parametrize("change", ["direction", "owner", "stop"])
def test_stale_execution_or_direction_cannot_replace_retained_progress(change: str) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
        message_id = sessions.add_message(
            database, "one", sessions.Message("user", "Read reports"), now=1
        )
        task = tasks.begin(
            database,
            session_id="one",
            message_id=message_id,
            instruction="Read reports",
            trigger="chat",
            toolset="chat",
            owner="original",
            now=1,
        )
        direction = checkpoints.revision(database, task)
        task_todos.update(
            database,
            task,
            [{"id": "read", "text": "Read reports", "status": "completed"}],
            0,
            direction,
            now=1,
        )
        now = 1
        if change == "direction":
            task_directions.add_authority(database, task.id, "Read different reports", now=2)
        elif change == "owner":
            now = 100
            assert tasks.claim(database, task.id, "replacement", now=now) is not None
        else:
            tasks.stop(database, task.id, now=2)
        with pytest.raises(ValueError, match="changed, stopped"):
            task_todos.update(
                database,
                task,
                [{"id": "new", "text": "Wrong work", "status": "pending"}],
                1,
                direction,
                now=now,
            )
        retained = task_todos.page(database, task.id)
        assert retained.revision == 1
        assert [item.id for item in retained.items] == ["read"]
