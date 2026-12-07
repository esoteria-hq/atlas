"""A deleted chat leaves a continuation's request usable without inventing typed approval."""

import time
from contextlib import closing

from atlas.harness import task_authority
from atlas.store import sessions, task_directions, tasks
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked, run_of, scheduled_from


def test_a_check_keeps_the_deleted_chats_request_without_typed_provenance() -> None:
    with closing(connect()) as database:
        original = asked(database, "Email the customer when the signed contract arrives")
        routine = scheduled_from(database, original, limits=("Only customer@example.test",))
        check = run_of(database, routine, check=True)

        assert sessions.delete_session(database, original.session_id, now=time.time())
        assert tasks.find(database, original.id) is None
        authority = task_authority.of(database, check)

        assert authority.origin == "task_continuation"
        assert authority.user_directions == [
            task_directions.Direction(
                "Email the customer when the signed contract arrives", NOW, "spoken"
            )
        ]
        assert authority.inherited_scope == {"limits": ["Only customer@example.test"]}
        assert authority.trigger == routine.instruction
