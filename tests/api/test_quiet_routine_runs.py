"""A Teammate's finished quiet runs: told while anything of theirs waits on the user, else left out
of the pass however many are kept."""

import sqlite3
from collections.abc import Callable
from typing import cast

import pytest

from atlas.api import teammate_routines
from atlas.api.live_sessions import LiveSessions
from atlas.harness.agent import Agent
from atlas.store import (
    approvals,
    connect_cards,
    routine_stuck,
    routines,
    sessions,
    tasks,
    teammates,
)
from atlas.store.db import transaction

NOW = 1_797_600_000.0


class _Agent:
    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database

    def admit(
        self, session_id: str, told: str, *, trigger: str, toolset: str, hidden: bool
    ) -> tasks.Task:
        del hidden
        return _task(self._database, session_id, told, trigger=trigger, toolset=toolset)


class _LiveSessions:
    approvals = property(lambda self: self)

    def updates(self, _card_ids: list[str]) -> None: ...

    def invalidate_pages(self, *_pages: str) -> None: ...

    def tell_every_client(self, _payload: object) -> None: ...


def _task(
    database: sqlite3.Connection,
    session_id: str,
    told: str,
    *,
    trigger: str = "job",
    toolset: str = "routine",
    parent_id: str | None = None,
) -> tasks.Task:
    message_id = sessions.add_message(database, session_id, sessions.Message("user", told), now=NOW)
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=told,
        trigger=trigger,
        toolset=toolset,
        owner="test",
        now=NOW,
        parent_id=parent_id,
    )


def _finished(
    database: sqlite3.Connection, name: str, *, parent_id: str | None = None
) -> tasks.Task:
    sessions.create_session(database, f"chat-{name}", source="job", model="m", now=NOW)
    task = _task(database, f"chat-{name}", name, parent_id=parent_id)
    tasks.finish(database, task, "completed", now=NOW, result="")
    return task


def _routine(database: sqlite3.Connection) -> tuple[routines.Routine, teammates.Teammate]:
    maya = teammates.create_teammate(
        database, teammates.TeammateCreateOptions(name="Maya"), now=NOW
    )
    routine = routines.save(
        database,
        routine_id=None,
        name="Inbox watch",
        instruction="Watch the inbox.",
        schedule="*/15 * * * *",
        timezone="UTC",
        enabled=True,
        next_at=NOW + 900,
        now=NOW,
    )
    routines.bind_teammate(database, routine.id, maya.id, maya.session_id)
    return routine, maya


def _run(
    database: sqlite3.Connection, routine_id: str, name: str = "run", *, quiet: bool = True
) -> tasks.Task:
    task = _finished(database, name)
    database.execute(
        "INSERT INTO execution_cards(task_id, routine_id, title, scheduled_at, communication) "
        "VALUES(?, ?, 'Inbox watch', ?, ?)",
        (task.id, routine_id, NOW, None if quiet else "Two new leads."),
    )
    database.execute(
        "INSERT INTO routine_progress(task_id, quiet) VALUES(?, ?)", (task.id, int(quiet))
    )
    return task


def _follow_up(database: sqlite3.Connection, run: tasks.Task) -> tasks.Task:
    task = _finished(database, "follow-up")
    database.execute("INSERT INTO execution_followups VALUES(?, ?)", (task.id, run.id))
    return task


def _deliver(database: sqlite3.Connection) -> int:
    return teammate_routines.deliver(
        cast(Agent, _Agent(database)), cast(LiveSessions, _LiveSessions()), database, now=NOW
    )


def _told(database: sqlite3.Connection, maya: teammates.Teammate) -> list[str]:
    return [
        message.content
        for message in sessions.active_messages(database, maya.session_id)
        if "[BackgroundTaskCompletion]" in message.content
    ]


def _approval(database: sqlite3.Connection, session_id: str) -> str:
    return approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id="call",
        connection_id=None,
        account="Maya",
        kind="tool.action",
        payload={},
        summary="Send the renewal note",
        now=NOW,
    ).id


def _asks_approval_in_its_chat(database: sqlite3.Connection, task: tasks.Task) -> None:
    _approval(database, task.session_id)


def _asks_approval_in_another_chat(database: sqlite3.Connection, task: tasks.Task) -> None:
    sessions.create_session(database, "elsewhere", source="chat", model="m", now=NOW)
    card_id = _approval(database, "elsewhere")
    database.execute("INSERT INTO action_reviews VALUES(?, ?, '{}')", (card_id, task.id))


def _asks_a_question(database: sqlite3.Connection, task: tasks.Task) -> None:
    helper = _finished(database, "asker", parent_id=task.id)
    database.execute(
        "UPDATE tasks SET status = 'waiting', wait_reason = 'answer' WHERE id = ?", (helper.id,)
    )


def _asks_to_connect_in_its_chat(database: sqlite3.Connection, task: tasks.Task) -> None:
    connect_cards.ask(
        database,
        session_id=task.session_id,
        tool_call_id="call",
        connector="hubspot",
        why="Sync the deal",
        now=NOW,
    )


def _asks_to_connect_in_another_chat(database: sqlite3.Connection, task: tasks.Task) -> None:
    sessions.create_session(database, "elsewhere", source="chat", model="m", now=NOW)
    connect_cards.ask(
        database,
        session_id="elsewhere",
        tool_call_id="call",
        connector="hubspot",
        why="Sync the deal",
        now=NOW,
        task_id=task.id,
    )


@pytest.mark.parametrize(
    "asks",
    [
        _asks_approval_in_its_chat,
        _asks_approval_in_another_chat,
        _asks_a_question,
        _asks_to_connect_in_its_chat,
        _asks_to_connect_in_another_chat,
    ],
)
@pytest.mark.parametrize("whose", ["the run", "its Subagent", "its follow-up", "their Subagent"])
@pytest.mark.parametrize("muted", [False, True])
def test_a_finished_quiet_run_is_told_once_while_its_work_waits_on_the_user(
    database_in_memory: sqlite3.Connection,
    asks: Callable[[sqlite3.Connection, tasks.Task], None],
    whose: str,
    muted: bool,
) -> None:
    routine, maya = _routine(database_in_memory)
    routines.set_muted(database_in_memory, routine.id, muted=muted, now=NOW)
    run = _run(database_in_memory, routine.id)
    assert _deliver(database_in_memory) == 0

    if whose == "the run":
        asker = run
    elif whose == "its Subagent":
        asker = _finished(database_in_memory, "subagent", parent_id=run.id)
    elif whose == "its follow-up":
        asker = _follow_up(database_in_memory, run)
    else:
        follow_up = _follow_up(database_in_memory, run)
        asker = _finished(database_in_memory, "subagent", parent_id=follow_up.id)
    asks(database_in_memory, asker)

    assert _deliver(database_in_memory) == 1
    assert _deliver(database_in_memory) == 0
    [told] = _told(database_in_memory, maya)
    assert run.id in told


def test_a_finished_quiet_run_is_told_while_its_routine_waits_for_a_sign_in(
    database_in_memory: sqlite3.Connection,
) -> None:
    routine, maya = _routine(database_in_memory)
    _run(database_in_memory, routine.id)
    sign_in = _finished(database_in_memory, "sign-in")
    with transaction(database_in_memory):
        database_in_memory.execute(
            "UPDATE tasks SET status = 'waiting', wait_reason = 'sign-in' WHERE id = ?",
            (sign_in.id,),
        )
        database_in_memory.execute(
            "INSERT INTO execution_cards(task_id, title, scheduled_at, visible, origin_kind) "
            "VALUES(?, 'Sign in', ?, 1, 'rep')",
            (sign_in.id, NOW),
        )
        database_in_memory.execute(
            "INSERT INTO login_cards(task_id, routine, origin, address, left_at) "
            "VALUES(?, ?, 'https://acme.test', 'https://acme.test/login', ?)",
            (sign_in.id, routine.id, NOW),
        )

    assert _deliver(database_in_memory) == 1
    [told] = _told(database_in_memory, maya)
    assert "Sign in to https://acme.test" in told


def test_a_finished_quiet_run_is_told_once_its_routine_is_stuck(
    database_in_memory: sqlite3.Connection,
) -> None:
    routine, maya = _routine(database_in_memory)
    run = _run(database_in_memory, routine.id)
    stuck = routine_stuck.Stuck(reason="The portal signed Atlas out", fix="answer", connector=None)
    routine_stuck.stick(database_in_memory, routine.id, run.id, stuck, NOW)

    _deliver(database_in_memory)

    [told] = _told(database_in_memory, maya)
    assert "The portal signed Atlas out" in told


def test_a_run_kept_from_the_user_is_told_once_it_has_something_to_say(
    database_in_memory: sqlite3.Connection,
) -> None:
    routine, maya = _routine(database_in_memory)
    routines.set_muted(database_in_memory, routine.id, muted=True, now=NOW)
    spoke = _run(database_in_memory, routine.id, "spoke", quiet=False)
    silent = _run(database_in_memory, routine.id, "silent")
    assert _deliver(database_in_memory) == 0

    routines.set_muted(database_in_memory, routine.id, muted=False, now=NOW)
    assert _deliver(database_in_memory) == 1
    assert spoke.id in _told(database_in_memory, maya)[0]

    database_in_memory.execute(
        "UPDATE execution_cards SET communication = 'A lead replied.' WHERE task_id = ?",
        (silent.id,),
    )
    database_in_memory.execute(
        "UPDATE routine_progress SET quiet = 0 WHERE task_id = ?", (silent.id,)
    )
    assert _deliver(database_in_memory) == 1
    assert "A lead replied." in _told(database_in_memory, maya)[1]


def test_a_card_moved_into_the_teammates_chat_reaches_the_quiet_run_working_there_at_once(
    database_in_memory: sqlite3.Connection,
) -> None:
    routine, maya = _routine(database_in_memory)
    spoke = _run(database_in_memory, routine.id, "spoke", quiet=False)
    _approval(database_in_memory, spoke.session_id)
    quiet = _run(database_in_memory, routine.id, "quiet")
    follow_up = _task(database_in_memory, maya.session_id, "Go on with it.")
    tasks.finish(database_in_memory, follow_up, "completed", now=NOW, result="")
    database_in_memory.execute(
        "INSERT INTO execution_followups VALUES(?, ?)", (follow_up.id, quiet.id)
    )

    assert _deliver(database_in_memory) == 2
    told = _told(database_in_memory, maya)
    assert [spoke.id in told[0], quiet.id in told[1]] == [True, True]


def test_a_pass_asks_the_database_no_more_for_a_month_of_quiet_runs(
    database_in_memory: sqlite3.Connection,
) -> None:
    routine, _ = _routine(database_in_memory)

    def asked_with(count: int) -> int:
        for number in range(count):
            _run(database_in_memory, routine.id, f"run-{count}-{number}")
        statements: list[str] = []
        database_in_memory.set_trace_callback(statements.append)
        assert _deliver(database_in_memory) == 0
        database_in_memory.set_trace_callback(None)
        return len(statements)

    assert asked_with(1) == asked_with(40)
