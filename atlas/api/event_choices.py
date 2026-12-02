"""Workflow answers admit fresh scoped executions; the decision task's authority stays intact."""

import json
import sqlite3
from collections.abc import Collection

from atlas.harness.agent import Agent
from atlas.proactive import event_choice_questions, event_dispatch, scheduler
from atlas.store import event_ownership, observations, routines, task_suspension, tasks
from atlas.store.db import transaction


def answer(
    agent: Agent,
    database: sqlite3.Connection,
    task: tasks.Task,
    question_id: str | None,
    text: str,
    now: float,
) -> bool | None:
    """An exact offered choice uses normal routine admission and keeps the communication card."""
    if not question_id or not question_id.startswith("event-owner:"):
        return None
    parsed = event_choice_questions.parse(question_id)
    if parsed is None:
        return False
    receipt, number = parsed
    row = database.execute(
        "SELECT decision_task_id FROM observation_owners WHERE observation_id=?", (receipt,)
    ).fetchone()
    if row is None or row[0] != task.id:
        return False
    offered, more = event_choice_questions.page(database, receipt, number)
    if text.strip() == event_choice_questions.MORE and more:
        with transaction(database):
            event_choice_questions.record_answer(database, task, question_id, text, now)
            tasks.continue_task(database, task.id, now=now)
            claimed = tasks.claim(database, task.id, agent.owner, now=now)
            assert claimed is not None
            event_choice_questions.ask(database, claimed, receipt, number + 1, now)
        return True
    chosen = next((choice for choice in offered if choice.label == text.strip()), None)
    routine = routines.find(database, chosen.owner.routine_id) if chosen else None
    if (
        chosen is None
        or routine is None
        or routine.deleted
        or not routine.enabled
        or routine.revision != chosen.owner.revision
    ):
        return False
    observation = observations.find(database, receipt)
    if observation is None:
        return False
    with transaction(database):
        admission = scheduler.enqueue(
            agent,
            database,
            routine,
            now,
            occurrence="observation:" + receipt,
            change=event_dispatch.watched(database, observation),
        )
        if admission.task_id is None:
            return False
        new_task = admission.task_id
        event_choice_questions.record_answer(database, task, question_id, text, now)
        tasks.continue_task(database, task.id, now=now)
        selected_task = tasks.claim(database, task.id, agent.owner, now=now)
        assert selected_task is not None
        tasks.finish(
            database,
            selected_task,
            "completed",
            now=now,
            result="Selected workflow: " + routine.name,
        )
        database.execute(
            "UPDATE execution_cards SET routine_id=?,title=? WHERE task_id=?",
            (routine.id, routine.name, task.id),
        )
        # The change may join the routine's waiting run, which can follow an earlier card already.
        database.execute(
            "INSERT OR IGNORE INTO execution_followups VALUES(?,?)", (new_task, task.id)
        )
        observations.taken_over(database, receipt, new_task)
        database.execute(
            "UPDATE observation_owners SET owners_json=?,decision_task_id=NULL "
            "WHERE observation_id=?",
            (
                json.dumps(
                    [{"routine_id": routine.id, "revision": routine.revision, "goal": None}]
                ),
                receipt,
            ),
        )
    return True


def current(database: sqlite3.Connection, task: tasks.Task, now: float) -> bool:
    row = database.execute(
        "SELECT o.id,x.decision_task_id FROM proactive_observations o "
        "JOIN observation_owners x ON x.observation_id=o.id WHERE o.task_id=?",
        (task.id,),
    ).fetchone()
    if row is None:
        return True
    if row[1]:
        return False
    for owner in event_ownership.owners(database, row[0]):
        routine = routines.find(database, owner.routine_id)
        if (
            not routine
            or routine.deleted
            or not routine.enabled
            or routine.revision != owner.revision
        ):
            # The rep changed, paused or removed the routine: nothing was given up.
            tasks.fence(
                database,
                task.id,
                why="the user changed, paused or removed the routine watching it",
                now=now,
                reason=None,
            )
            return False
    return True


def related(database: sqlite3.Connection, routine_id: str) -> list[str]:
    return [
        row[0]
        for row in database.execute(
            "SELECT DISTINCT o.task_id FROM proactive_observations o JOIN observation_owners x "
            "ON x.observation_id=o.id,json_each(x.owners_json) owner "
            "WHERE o.task_id IS NOT NULL AND json_extract(owner.value,'$.routine_id')=?",
            (routine_id,),
        )
    ]


def fence(
    agent: Agent,
    database: sqlite3.Connection,
    routine_id: str,
    now: float,
    *,
    keeping: Collection[str] = (),
) -> None:
    """A changed accepted definition immediately fences its admitted event work and helpers, but
    for the tasks in `keeping` (the run changing its own routine)."""
    for task_id in related(database, routine_id):
        if task_id in keeping:
            continue
        task = tasks.find(database, task_id)
        if task and not tasks.terminal(task):
            tasks.fence(
                database,
                task_id,
                why="the user changed the routine watching it",
                now=now,
                reason=None,
            )
            agent.stop_descendants(task_id)


def pause(
    agent: Agent,
    database: sqlite3.Connection,
    routine_id: str,
    now: float,
    *,
    keeping: Collection[str] = (),
) -> None:
    for task_id in related(database, routine_id):
        if task_id in keeping:
            continue
        task_suspension.suspend_family(database, task_id, "routine-pause", now=now)
        agent.stop_descendants(task_id)


def resume(database: sqlite3.Connection, routine_id: str, now: float) -> None:
    for task_id in related(database, routine_id):
        database.execute(
            "WITH RECURSIVE family(id) AS (SELECT ? UNION ALL SELECT t.id FROM tasks t "
            "JOIN family f ON t.parent_id=f.id) UPDATE tasks SET status='ready',wait_reason=NULL,"
            "updated_at=? WHERE id IN (SELECT id FROM family) AND stop_requested=0 "
            "AND status='waiting' AND wait_reason='routine-pause'",
            (task_id, now),
        )


def controls(
    agent: Agent,
    database: sqlite3.Connection,
    previous: routines.Routine,
    enabled: bool,
    now: float,
    *,
    keeping: Collection[str] = (),
) -> None:
    current_routine = routines.find(database, previous.id)
    if current_routine:
        with transaction(database):
            event_ownership.controls_changed(
                database, previous.id, previous.revision, current_routine.revision
            )
            if enabled:
                resume(database, previous.id, now)
            else:
                pause(agent, database, previous.id, now, keeping=keeping)
