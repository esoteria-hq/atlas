"""Atlas picks its own work up again when it lost its place (a checkpoint it couldn't save),
never handing the user a stuck card for it: it resumes by itself, waiting longer each time, and
after its tries lets go quietly, or says so in the chat the user is waiting in."""

import sqlite3
import uuid
from contextlib import closing

from atlas.store import notifications, resumes, sessions, tasks
from atlas.store.db import connect

NOW = 1791532800.0


def _lost_its_place(
    database: sqlite3.Connection, *, trigger: str, routine: str | None = None
) -> tasks.Task:
    session = uuid.uuid4().hex
    source = "chat" if trigger == "chat" else "event"
    sessions.create_session(database, session, source=source, model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Look"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Look into the new Linear account",
        trigger=trigger,
        toolset="connection_assessment" if trigger == "event" else "chat",
        owner="runner",
        now=NOW,
    )
    if trigger == "event":
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,?,'Your Linear connection is ready',?,'event','obs')",
            (task.id, routine, NOW),
        )
    tasks.finish(database, task, "waiting", now=NOW, wait_reason="checkpoint")
    database.commit()  # the card's row above, written outside a transaction
    assert not database.in_transaction
    return task


def _status(database: sqlite3.Connection, task_id: str) -> tuple[str, str | None]:
    found = tasks.find(database, task_id)
    assert found is not None
    return found.status, found.wait_reason


def test_every_pass_leaves_the_database_with_nothing_held_open() -> None:
    """The first deploy of this rolled back, the second froze a profile: noting a task's first
    try outside a transaction left the engine's connection inside one, holding the write lock
    while every other writer waited."""
    with closing(connect()) as database:
        task = _lost_its_place(database, trigger="event")
        for now in (NOW, NOW + resumes.FIRST_WAIT, NOW + resumes.STALE_AFTER * 9):
            resumes.resume_due(database, now)
            assert not database.in_transaction
        assert tasks.find(database, task.id) is not None


def test_atlas_picks_its_own_work_up_again_without_telling_the_user() -> None:
    with closing(connect()) as database:
        task = _lost_its_place(database, trigger="event")
        notifications.record(database, task.id, NOW)

        resumes.resume_due(database, NOW)
        waited = _status(database, task.id)
        resumes.resume_due(database, NOW + resumes.FIRST_WAIT)
        resumed = _status(database, task.id)

        assert notifications.claim(database, "mac", None, NOW + 1) == []
        assert waited == ("waiting", "checkpoint")
        assert resumed == ("ready", None)


def _fails_every_time(database: sqlite3.Connection, task_id: str) -> float:
    """Resume the task each time it is due, and have it lose its place again; the time after."""
    now = NOW
    resumes.resume_due(database, now)
    for _ in range(resumes.TRIES):
        now += resumes.FIRST_WAIT * 4**resumes.TRIES
        resumes.resume_due(database, now)
        ran = tasks.claim(database, task_id, "runner", now=now)
        assert ran is not None
        tasks.finish(database, ran, "waiting", now=now, wait_reason="checkpoint")
    now += resumes.FIRST_WAIT * 4**resumes.TRIES
    resumes.resume_due(database, now)
    return now


def test_atlas_lets_its_own_background_work_go_quietly_after_its_tries() -> None:
    with closing(connect()) as database:
        task = _lost_its_place(database, trigger="event")
        now = _fails_every_time(database, task.id)

        assert _status(database, task.id)[0] == "stopped"
        assert notifications.claim(database, "mac", None, now) == []


def test_a_chat_that_lost_its_place_says_so_in_the_chat() -> None:
    with closing(connect()) as database:
        task = _lost_its_place(database, trigger="chat")
        _fails_every_time(database, task.id)

        ended = tasks.find(database, task.id)
        said = [m.content for m in sessions.active_messages(database, task.session_id)]
        assert ended is not None and ended.status == "failed"
        assert said[-1] == resumes.GAVE_UP


def test_a_routine_of_the_users_atlas_lets_go_ends_failed_where_they_look_for_it() -> None:
    """A run of the user's own routine (a brief's too) is theirs: it ends failed, not quietly."""
    from atlas.store import routines

    with closing(connect()) as database:
        theirs = routines.save(
            database,
            routine_id=None,
            name="Deals gone cold",
            instruction="List deals gone cold",
            schedule="0 9 * * 1",
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=NOW,
        )
        task = _lost_its_place(database, trigger="event", routine=theirs.id)
        _fails_every_time(database, task.id)

        assert _status(database, task.id)[0] == "failed"


def test_work_lost_long_before_atlas_saw_it_is_let_go_not_started_again() -> None:
    """Every task already stuck so when this was deployed would otherwise start again at once."""
    with closing(connect()) as database:
        task = _lost_its_place(database, trigger="event")
        resumes.resume_due(database, NOW + resumes.STALE_AFTER)

        assert _status(database, task.id)[0] == "stopped"
