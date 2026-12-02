"""Atomically retain internal progress and yield an owned task without clearing Stop."""

import hashlib
import json
import logging
import sqlite3

from atlas.store import step_reconciliation, task_directions, tasks
from atlas.store.db import transaction
from atlas.store.sessions import active_history
from atlas.text_security import redact

logger = logging.getLogger(__name__)


def revision(database: sqlite3.Connection, task: tasks.Task) -> str:
    current = tasks.find(database, task.id)
    if current is None:
        return ""
    direction = task_directions.rep_instructions(database, tasks.root(database, current))
    return hashlib.sha256(json.dumps([direction, current.instruction]).encode()).hexdigest()


def latest(database: sqlite3.Connection, task_id: str) -> tuple[int, str]:
    row = database.execute(
        "SELECT generation,body FROM task_checkpoints WHERE task_id=? "
        "ORDER BY generation DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    return (row[0], row[1]) if row else (0, "")


def fits(body: str) -> bool:
    """Whether a closing call's reply can be saved as a checkpoint: words, at most 80 KB."""
    return bool(body.strip()) and len(body.encode()) <= 80_000


def save_and_yield(
    database: sqlite3.Connection,
    task: tasks.Task,
    body: str,
    expected_revision: str | None,
    *,
    now: float,
) -> bool:
    """Save and release ownership atomically; False preserves state on invalid text or fences.

    Ownership, direction, protected waits and uncertain outcomes must still match at commit.
    """
    with transaction(database):
        if not _save(database, task, body, expected_revision, now=now):
            return False
        database.execute(
            "UPDATE tasks SET status='ready',iterations=0,owner=NULL,lease_until=0,updated_at=?,"
            "queue_order=(SELECT COALESCE(MAX(queue_order),0)+1 FROM tasks) WHERE id=?",
            (now, task.id),
        )
        logger.info("task transition task=%s state=ready", task.id)
        return True


def check_in(
    database: sqlite3.Connection,
    task: tasks.Task,
    body: str,
    expected_revision: str | None,
    *,
    now: float,
) -> bool:
    """Save a Check-in's answer as the task's checkpoint, fenced as a yield is, and leave the task
    waiting on the rep (`check-in`) at once, so recovery never claims it again even if the engine
    stops before the run's end is recorded; False changes nothing."""
    with transaction(database):
        if not _save(database, task, body, expected_revision, now=now):
            return False
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='check-in',iterations=0,updated_at=? "
            "WHERE id=?",
            (now, task.id),
        )
        tasks.paused_on_the_rep(database, task.id, "check-in", now)
        logger.info("task transition task=%s state=check-in", task.id)
        return True


def _save(
    database: sqlite3.Connection,
    task: tasks.Task,
    body: str,
    expected_revision: str | None,
    *,
    now: float,
) -> bool:
    """Save the next checkpoint generation while the fences still match, inside the caller's
    transaction."""
    if not fits(body):
        return False
    current = tasks.find(database, task.id)
    if (
        not tasks.owned(database, task, now=now)
        or current is None
        or current.superseded
        or current.wait_reason is not None
        or revision(database, task) != expected_revision
        or step_reconciliation.has_uncertain_steps(database, task.id)
    ):
        return False
    generation = latest(database, task.id)[0] + 1
    coverage = json.dumps([stored.id for stored in active_history(database, task.session_id)])
    database.execute(
        "INSERT INTO task_checkpoints VALUES (?,?,?,?,?,?)",
        (task.id, generation, expected_revision, coverage, redact(body), now),
    )
    logger.info(
        "task checkpoint task=%s generation=%s coverage_count=%s",
        task.id,
        generation,
        len(json.loads(coverage)),
    )
    return True
