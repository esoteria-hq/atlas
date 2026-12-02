"""Chat reports and refinements preserve background waits and exact user direction."""

from contextlib import closing
from typing import Literal

import pytest

from atlas.store import chat_questions, subagent_reports, task_directions, tasks
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked, subagent


@pytest.mark.parametrize("trigger", ["chat", "compose"])
def test_chat_delivers_finished_subagents_early_but_compose_keeps_batches(
    trigger: Literal["chat", "compose"],
) -> None:
    with closing(connect()) as database:
        parent = asked(database, "Compare two companies", trigger=trigger)
        first = subagent(database, parent, "Research first company")
        second = subagent(database, parent, "Research second company")
        tasks.finish(database, parent, "waiting", wait_reason="children", now=NOW)
        tasks.finish(database, first, "completed", result="First result", now=NOW)
        subagent_reports.wake_parents(database, now=NOW + 1)
        ready = tasks.find(database, parent.id)
        assert ready and ready.status == ("ready" if trigger == "chat" else "waiting")
        assert subagent_reports.reported_subagents(database, parent.id) == (
            {first.id} if trigger == "chat" else set()
        )
        tasks.finish(database, second, "completed", result="Second result", now=NOW + 2)
        subagent_reports.wake_parents(database, now=NOW + 3)
        if trigger == "compose":
            assert subagent_reports.reported_subagents(database, parent.id) == {first.id, second.id}
        else:
            # The queued parent takes the first report; a second result cannot queue it twice.
            assert subagent_reports.reported_subagents(database, parent.id) == {first.id}


def test_a_new_direction_or_required_wait_invalidates_optional_questions() -> None:
    with closing(connect()) as database:
        task = asked(database, "Find relevant roles")
        chat_questions.save(database, task, "market", {"questions": [{"question": "Market?"}]})
        assert chat_questions.pending(database, task)
        task_directions.add_authority(database, task.id, "Research Europe instead", now=NOW + 1)
        assert chat_questions.pending(database, task) is None
        assert chat_questions.consume(database, task, "market") is None
        chat_questions.save(database, task, "timing", {"questions": [{"question": "Start?"}]})
        assert chat_questions.pending(database, task)
        tasks.pause(database, task, "sign-in")
        assert chat_questions.pending(database, task) is None


def test_a_replaced_optional_question_cannot_take_a_stale_or_duplicate_answer() -> None:
    with closing(connect()) as database:
        task = asked(database, "Find roles")
        chat_questions.save(database, task, "old", {"questions": [{"question": "Market?"}]})
        chat_questions.save(database, task, "new", {"questions": [{"question": "Timing?"}]})
        assert chat_questions.consume(database, task, "old") is None
        assert chat_questions.consume(database, task, "new") is not None
        assert chat_questions.consume(database, task, "new") is None


def test_an_optional_question_is_not_saved_for_work_this_run_no_longer_owns() -> None:
    with closing(connect()) as database:
        task = asked(database, "Find roles")
        tasks.finish(database, task, "completed", result="Shortlist", now=NOW)
        assert not chat_questions.save(
            database, task, "market", {"questions": [{"question": "Market?"}]}
        )
        assert chat_questions.pending(database, task) is None
