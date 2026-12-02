"""What a stuck card's fix does (`.scratch/card-system/spec.md` decision 7), for the fixes that
aren't simply running the work again: Try again on a card with no run of its own (an offer, a
promise, a job, an item's failing checks: `stuck_cards.raise_card`) puts that thing's own
follow-up back to work (`again`);
Try again on work waiting for Atlas to tell whether an action went lets it carry on, told it still
can't tell (`reconciled`); and work stuck for a connector carries on by itself once the rep
connects it, told so in their words (`connected`). Take over's Hand back is the cloud computer's
(`screen.hand_back`)."""

import sqlite3

from atlas.store import connect_cards, connections, stuck_cards
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

# What the work hears when the rep's Try again carries it on past an action whose outcome no one
# can tell: it looks before doing anything, and never does it again without the rep's yes.
STILL_UNKNOWN = (
    "The user pressed Try again, but Atlas still can't tell whether this went. Look at how it"
    " stands now before going on, and never do it again without the user's yes."
)


def again(database: sqlite3.Connection, card_id: str, now: float) -> bool | None:
    """Try again on a card with no run of its own: its offer, promise or job is followed again now,
    and the card stays (already told) until that goes well, when it leaves by itself. True when
    that was put back; None for a card whose work runs (the caller runs it again)."""
    from atlas.store import jobs, offers

    row = database.execute(
        "SELECT origin_id FROM execution_cards WHERE task_id=? AND origin_kind='follow'",
        (card_id,),
    ).fetchone()
    kind, _, key = str(row[0]).partition(":") if row else ("", "", "")
    if kind == "job":
        jobs.set_due_now(database, key, now=now)
        return True
    if kind == "offer":
        jobs.set_due_now(database, offers.JOB, now=now)
        return True
    if kind == "check":
        from atlas.store import next_checks

        try:
            next_checks.run_now(
                database, key, "The user pressed Try again after its checks kept failing.", now
            )
        except ValueError:
            # Its item closed or isn't followed any more, so no check is left to fail.
            stuck_cards.withdraw(database, next_checks.STUCK + key)
        return True
    if kind == "promise":
        # Atlas no longer reads a promise's source itself (proactive Atlas does, from the
        # Rolodex's page), so nothing is left to follow: the card goes.
        stuck_cards.withdraw(database, "promise:" + key)
        return True
    return None


def reconciled(database: sqlite3.Connection, task_id: str, now: float) -> None:
    """Work waiting for Atlas to tell whether an action went carries on, each such step's outcome
    said to be still unknown (the action's own card stays unknown)."""
    from atlas.store import step_reconciliation, tasks

    task = tasks.find(database, task_id)
    if task is None or task.status != "waiting" or task.wait_reason != "reconciliation":
        return
    for call_id, _name in step_reconciliation.pending_steps(database, task_id):
        step_reconciliation.resolve_step(
            database, task_id, call_id, "failed", STILL_UNKNOWN, now=now, by="atlas"
        )


# What the work hears when the rep hands the cloud computer back after Take over on its card.
HANDED_BACK = "I took over the cloud computer and handed it back: carry on."


def handed_back(
    database: sqlite3.Connection, session_id: str, now: float, *, task_id: str | None = None
) -> str | None:
    """The rep handed the cloud computer back on the Screen of an Atlas card stuck with Take over
    (its work waits as `blocked`): that work carries on with their word that they did, and the
    card is no longer stuck. The card's id; None when no such card is in `session_id`."""
    from atlas.store import sessions, tasks

    row = database.execute(
        "SELECT s.task_id,s.stuck_task_id FROM stuck_cards s JOIN tasks t ON t.id=s.task_id "
        "WHERE s.fix='take_over' AND t.session_id=? "
        "AND (? IS NULL OR t.id=? OR s.stuck_task_id=?) ORDER BY s.stuck_at DESC LIMIT 1",
        (session_id, task_id, task_id, task_id),
    ).fetchone()
    if row is None:
        return None
    card_id, stuck_id = row
    work = tasks.find(database, stuck_id)
    with transaction(database):
        if work is None or not tasks.continue_task(database, stuck_id, now=now):
            return None
        stuck_cards.clear(database, [card_id])
        sessions.add_message(
            database,
            work.session_id,
            sessions.Message("user", HANDED_BACK),
            now=now,
            task_id=work.id,
        )
    return str(card_id)


def connected(database: sqlite3.Connection, now: float) -> list[str]:
    """Each Atlas card stuck for a connector the rep has connected since, or that is connected and
    working when looked at: its work carries on with their word that they connected it, and the
    card is no longer stuck; a card with no run of its own leaves, its own follow-up going again
    by itself. Work that can't carry on by itself keeps its card stuck, saying so, with Try again
    (work already going is left to go). The engine's own connection cards settle themselves
    (`watched_stuck_cards`). The cards fixed, by id."""
    from atlas.store import sessions, tasks

    rows = database.execute(
        "SELECT s.task_id,s.stuck_task_id,s.connector,s.stuck_at,c.origin_kind,c.origin_id "
        "FROM stuck_cards s JOIN execution_cards c ON c.task_id=s.task_id "
        "WHERE s.fix='connect' AND s.connector IS NOT NULL "
        "AND s.task_id NOT IN (SELECT task_id FROM watched_stuck_cards WHERE task_id IS NOT NULL)"
    ).fetchall()
    fixed: list[str] = []
    for card_id, stuck_id, connector, stuck_at, origin, key in rows:
        if not (
            connect_cards.connected_since(database, connector, stuck_at)
            or connections.all_connected(database, connector)
        ):
            continue
        if origin == "follow":
            fixed.append(card_id)
            stuck_cards.withdraw(database, key)
            continue
        work = tasks.find(database, stuck_id)
        if work is not None and work.status in TASKS.group("going"):
            continue
        name = connect_cards.connected_apps(database, connector, stuck_at)
        with transaction(database):
            if work is None or not tasks.continue_task(database, stuck_id, now=now):
                stuck_cards.stuck(database, card_id, _CANT_CARRY_ON.format(name=name), now=now)
                continue
            fixed.append(card_id)
            sessions.add_message(
                database,
                work.session_id,
                sessions.Message("user", connect_cards.carry_on_words(name)),
                now=now,
                task_id=work.id,
            )
    return fixed


_CANT_CARRY_ON = (
    "{name} is connected now, but the work that needed it can't carry on by itself. Try again"
    " runs it again."
)
