"""Reconcile durable financial request bindings before the API dispatches or cancels research."""

import sqlite3
from dataclasses import dataclass

from atlas.store import financial, financial_evidence, tasks, waits
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS


@dataclass(frozen=True)
class Recovery:
    revision: int
    sessions: frozenset[str]
    stop_tasks: tuple[str, ...]


def maintain(database: sqlite3.Connection, owned: set[str], now: float) -> Recovery:
    """Fail interrupted bindings, stop obsolete jobs and return committed state for broadcasts."""
    stop: list[str] = []
    with transaction(database):
        bindings = database.execute(
            "SELECT session_id,kind,card_id FROM financial_cards WHERE state='researching'"
        ).fetchall()
        for session, kind, card in bindings:
            task = tasks.current(database, session)
            stopped = financial_evidence.stopped(database, kind, card)
            ended = task and task.status in TASKS.group("finished")
            # Research runs where no rep sees it, so any wait on the rep (a question, a sign-in, its
            # loop stalled, the AI service stayed down) would leave the card researching for good.
            paused = task and task.status == "waiting" and task.wait_reason in waits.ON_THE_REP
            if stopped or ended or paused or (task is None and session not in owned):
                financial.fail(
                    database, session, "Research ended without a current assessment.", now
                )
        sessions = frozenset(
            row[0]
            for row in database.execute(
                "SELECT session_id FROM financial_cards WHERE state='researching'"
            )
        )
        orphaned = database.execute(
            "SELECT id FROM tasks WHERE toolset='financial' AND status IN "
            f"{TASKS.sql('unfinished')} AND session_id NOT IN "
            "(SELECT session_id FROM financial_cards WHERE state='researching' "
            "AND session_id IS NOT NULL)"
        ).fetchall()
        for (task_id,) in orphaned:
            tasks.stop(database, task_id, now=now)
            stop.append(task_id)
        revision = database.execute("SELECT COALESCE(MAX(id),0) FROM financial_changes").fetchone()[
            0
        ]
        # Only the newest change number is ever read; AUTOINCREMENT keeps it rising after pruning.
        database.execute("DELETE FROM financial_changes WHERE id<?", (revision,))
    return Recovery(revision, sessions, tuple(stop))
