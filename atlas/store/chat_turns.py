"""Where each chat's turn stands: the rail's mark for a session whose job is unfinished (`marks`),
and whether a chat's current turn is still open (`open_now`), so words Atlas says there by itself
wait until it isn't. A chat turn that answered with a card still in play counts as unfinished: a
card waiting for the user's yes needs them, one on its way after it is still Atlas at work."""

import sqlite3

from atlas.store import comebacks, tasks, waits
from atlas.store.approvals import proposed_by
from atlas.store.comebacks import passed_over
from atlas.store.lifecycles import TASKS


def marks(database: sqlite3.Connection, *, now: float) -> dict[str, str]:
    """Each session whose newest top-level task (past a Comeback `comebacks.passed_over` names) is
    unfinished: "needs_you" when it, or one of its
    helper jobs it waits on, waits on the user (a card of its waiting for their yes counts), else
    "working"; a chat whose only waits on the user they set aside with Not now gets no mark until
    its morning."""
    rows = [
        (row[0], row[1], *_answered(row[2], row[3], row[4]))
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
    # A chat whose only waiting cards the user set aside with Not now needs nothing from them
    # until those come back; a card whose morning came is back, though `approval_attention.wake`
    # hasn't run yet.
    set_aside = {
        session
        for (session,) in database.execute(
            "SELECT a.session_id FROM approvals a WHERE a.status='pending' GROUP BY a.session_id "
            "HAVING SUM(a.id NOT IN (SELECT card_id FROM approval_attention WHERE until_at > ?))"
            " = 0",
            (now,),
        )
    }
    # So is a chat whose question the user set aside, until its morning.
    questions_aside = {
        task
        for (task,) in database.execute(
            "SELECT task_id FROM question_attention WHERE until_at > ?", (now,)
        )
    }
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


def _answered(status: str, reason: str | None, card_waits: int) -> tuple[str, str | None]:
    """A chat turn that answered reads as waiting on the user's yes while a card of it waits, and
    as at work while its cards are only on their way; any other turn as it is."""
    if status != "completed":
        return status, reason
    return ("waiting", waits.APPROVAL) if card_waits else ("running", None)


def open_now(database: sqlite3.Connection, session_id: str, *, now: float) -> bool:
    """Whether the chat's current turn (`tasks.current`, or its newest top-level turn when a
    Subagent's job is newer) is still open: about to run, running, waiting (on the user or on its
    helpers), or answered with a card still in play. Atlas's own words posted now (`tasks.posted`)
    would become the chat's current turn and displace it, so the turn the user is answering would
    never hear their answer; they wait until it isn't. A finished Comeback doesn't close an earlier
    turn whose card still waits (`comebacks.latest_shown`). A run whose owner went quiet (its lease
    ran out) is no longer going."""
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
