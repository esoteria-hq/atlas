"""Where each chat's turn stands: the rail's mark for a session whose job is unfinished (`marks`),
and whether a chat's current turn is still open (`open_now`)."""

import sqlite3

from atlas.store import comebacks, tasks, waits
from atlas.store.approvals import proposed_by
from atlas.store.comebacks import passed_over
from atlas.store.lifecycles import TASKS


def marks(database: sqlite3.Connection, *, now: float) -> dict[str, str]:
    """Each session whose newest top-level task is unfinished: "needs_you" when it or a helper job
    it waits on waits on the user, else "working"; a chat waiting only on what the user set aside
    with Not now gets no mark until its morning."""
    rows = [
        (row[0], row[1], *_as_the_rail_reads(row[2], row[3], row[4]))
        for row in database.execute(
            f"SELECT id,session_id,status,wait_reason,{proposed_by('t.id', ('pending',))} "
            f"FROM tasks t WHERE parent_id IS NULL AND (status IN {TASKS.sql('unfinished')} "
            f"OR status='completed' AND {proposed_by('t.id')}) AND rowid IN (SELECT MAX(rowid) "
            f"FROM tasks n WHERE parent_id IS NULL AND NOT {passed_over('n.id')} "
            "GROUP BY session_id)"
        ).fetchall()
    ]
    on_the_user = ",".join("?" * len(waits.ON_THE_REP))
    helpers_waiting = {
        parent
        for (parent,) in database.execute(
            "SELECT DISTINCT parent_id FROM tasks WHERE parent_id IS NOT NULL AND superseded=0 "
            f"AND status='waiting' AND wait_reason IN ({on_the_user})",
            tuple(waits.ON_THE_REP),
        )
    }
    set_aside = _sessions_set_aside(database, now)
    questions_aside = _questions_set_aside(database, now)
    return {
        session: "needs_you"
        if status == "waiting" and (reason in waits.ON_THE_REP or task_id in helpers_waiting)
        else "working"
        for task_id, session, status, reason in rows
        if not (
            status == "waiting"
            and task_id not in helpers_waiting
            and (
                (reason == "approval" and session in set_aside)
                or (reason == "answer" and task_id in questions_aside)
            )
        )
    }


def _sessions_set_aside(database: sqlite3.Connection, now: float) -> set[str]:
    """Each session whose every waiting card the user put off with Not now until a later time."""
    return {
        session
        for (session,) in database.execute(
            "SELECT a.session_id FROM approvals a WHERE a.status='pending' GROUP BY a.session_id "
            "HAVING SUM(a.id NOT IN (SELECT card_id FROM approval_attention WHERE until_at > ?))"
            " = 0",
            (now,),
        )
    }


def _questions_set_aside(database: sqlite3.Connection, now: float) -> set[str]:
    """Each task whose question the user put off with Not now until a later time."""
    return {
        task
        for (task,) in database.execute(
            "SELECT task_id FROM question_attention WHERE until_at > ?", (now,)
        )
    }


def _as_the_rail_reads(status: str, reason: str | None, card_waits: int) -> tuple[str, str | None]:
    """A turn's status and wait as the rail reads them: a completed turn whose card still waits
    on the user waits on approval; one whose card is only going out is still working."""
    if status != "completed":
        return status, reason
    return ("waiting", waits.APPROVAL) if card_waits else ("running", None)


def open_now(database: sqlite3.Connection, session_id: str, *, now: float) -> bool:
    """Whether the chat's current turn is still open: about to run, running, waiting (on the user
    or on its helpers), or answered with a card still in play. A run whose owner went quiet (its
    lease ran out) is no longer going."""
    turns = (
        tasks.current(database, session_id),
        tasks.latest_top_level(database, session_id),
        comebacks.latest_shown(database, session_id),
    )
    return any(turn is not None and _open(database, turn, now) for turn in turns)


def _open(database: sqlite3.Connection, turn: tasks.Task, now: float) -> bool:
    if turn.status == "completed":
        return bool(database.execute(f"SELECT {proposed_by('?')}", (turn.id,)).fetchone()[0])
    return turn.status in TASKS.group("queued_or_waiting") or (
        turn.status == "running" and turn.lease_until > now
    )
