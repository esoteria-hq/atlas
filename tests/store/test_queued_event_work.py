"""Work that waits aside (event work while proactivity is off, work held on the model or on the
user) never fills the queue other work needs."""

import sqlite3
from contextlib import closing

from atlas import paths
from atlas.store import observations, tasks
from atlas.store.db import connect


def admitted_event(database: sqlite3.Connection, number: int) -> None:
    identifier = "event-" + str(number)
    database.execute(
        "INSERT INTO sessions(id,source,model,started_at,last_activity_at) "
        "VALUES(?,'job','model',1,1)",
        (identifier,),
    )
    database.execute(
        "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
        "created_at,updated_at) VALUES(?,?,1,'Handle the event.','event','proactive','ready',1,1)",
        (identifier, identifier),
    )
    observation = observations.Observation(
        "mail.changed", "acme", "message-" + str(number), "v1", 1, {}
    )
    observations.receive(database, observation, 1)
    database.execute(
        "UPDATE proactive_observations SET task_id=?,admitted=1 WHERE resource=?",
        (identifier, observation.resource),
    )
    database.commit()


def test_ready_event_work_is_not_queued_while_proactivity_is_off() -> None:
    with closing(connect()) as database:
        for number in range(3):
            admitted_event(database, number)
        assert tasks.queued_count(database) == 3
        paths.config_file().write_text("proactivity:\n  enabled: false\n")
        assert tasks.queued_count(database) == 0
        paths.config_file().write_text("proactivity:\n  enabled: true\n")
        assert tasks.queued_count(database) == 3


def test_work_held_on_the_model_never_fills_the_queue_new_work_needs() -> None:
    from atlas.store import model_holds

    with closing(connect()) as database:
        for number in range(3):
            admitted_event(database, number)
        database.execute("UPDATE tasks SET status='waiting',wait_reason=?", (model_holds.MODEL,))

        assert tasks.queued_count(database) == 0


def test_work_waiting_on_the_user_never_fills_the_queue_new_work_needs() -> None:
    with closing(connect()) as database:
        for number, wait in enumerate(["answer", "approval", "budget", "sign-in", "routine-pause"]):
            admitted_event(database, number)
            database.execute(
                "UPDATE tasks SET status='waiting',wait_reason=? WHERE id=?",
                (wait, "event-" + str(number)),
            )
        admitted_event(database, 9)
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='children' WHERE id='event-9'"
        )

        assert tasks.queued_count(database) == 1


def routine_run(database: sqlite3.Connection, routine_id: str, task_id: str, at: float) -> None:
    database.execute(
        "INSERT INTO sessions(id,source,model,started_at,last_activity_at) "
        "VALUES(?,'job','model',1,1)",
        (task_id,),
    )
    database.execute(
        "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
        "created_at,updated_at) VALUES(?,?,1,'Watch it.','job','routine','ready',?,?)",
        (task_id, task_id, at, at),
    )
    database.execute(
        "INSERT INTO routine_runs(routine_id,task_id,scheduled_at,occurrence) VALUES(?,?,?,?)",
        (routine_id, task_id, at, str(at)),
    )


def test_a_routines_runs_held_behind_one_waiting_on_the_user_never_fill_the_queue() -> None:
    from atlas.store import routines

    with closing(connect()) as database:
        database.execute(
            "INSERT INTO routines(id,name,instruction,schedule,timezone,enabled,created_at) "
            "VALUES('watch','Watch','Watch it.','0 * * * *','UTC',1,1)"
        )
        routine_run(database, "watch", "first", 1)
        database.execute("UPDATE tasks SET status='waiting',wait_reason='answer' WHERE id='first'")
        routine_run(database, "watch", "second", 2)
        routine_run(database, "watch", "third", 3)
        database.commit()
        assert routines.blocked(database, "second", now=4) and routines.blocked(
            database, "third", now=4
        )

        assert tasks.queued_count(database) == 0

        database.execute("UPDATE tasks SET status='completed',wait_reason=NULL WHERE id='first'")
        assert tasks.queued_count(database) == 2
