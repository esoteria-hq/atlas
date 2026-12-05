"""Stuck cards: an Atlas card whose work can't go on, with why in plain words and the fix the
engine can carry out.
Being stuck surfaces the card whatever its quiet choice, makes it need the rep and notifies once for
each new reason; the rep's fix or Stop takes it off. `refusal` is the engine's check that a fix
Atlas chose is one it can carry out."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal

from atlas import apps, config
from atlas.store import connections, execution_cards, notifications, routine_states
from atlas.store.db import transaction

# Connect opens the stuck card's connector; Take over hands the rep the cloud computer; Try again
# runs the work again.
type Fix = Literal["connect", "take_over", "try_again"]
FIXES: tuple[Fix, ...] = ("connect", "take_over", "try_again")

# What Atlas does when no fix would get the work going: a card the user can do nothing with isn't
# stuck (live 2026-10-24, `.scratch/open-item-owner/issues/03-stuck-only-with-a-fix.md`).
NO_FIX = (
    "Choose another fix only if it would get the work going. When none would, the work isn't "
    "stuck: publish what it got done as a result, with no stuck_reason, or finish quietly."
)

FENCED = (
    "Atlas stopped this part way because what it started from changed: the item, the app's"
    " access or what Atlas is set to watch. Try again to look at it as it is now."
)


@dataclass(frozen=True)
class Stuck:
    reason: str
    fix: Fix
    # The connector Connect opens; None for any other fix.
    connector: str | None = None
    # Atlas wrote it, with what happened as the card's message; False when the engine raised it.
    said: bool = False


def stuck(
    database: sqlite3.Connection,
    task_id: str,
    reason: str,
    *,
    now: float,
    fix: Fix = "try_again",
    connector: str | None = None,
    said: bool = False,
) -> bool:
    """Mark the Atlas card owning `task_id`'s work stuck for `reason` with its `fix`: it surfaces
    and notifies once, again only for a new reason. `said`: the card's message is Atlas's words
    for this stuck card, which leave with it once it is fixed or stopped. False, changing nothing,
    when no Atlas card owns the work or it is the rep's own discussion of one (that chat shows
    what happened)."""
    from atlas.store import execution_attention

    card_id = execution_cards.owning_card(database, task_id, discussions=False)
    if card_id is None:
        return False
    if fix == "try_again" and not carries_on(database, card_id):
        ended(database, card_id, reason, now)
        return True
    with transaction(database):
        execution_attention.recall(database, card_id)
        previous = database.execute(
            "SELECT reason FROM stuck_cards WHERE task_id=?", (card_id,)
        ).fetchone()
        mark(
            database, card_id, reason, fix=fix, connector=connector, now=now, by=task_id, said=said
        )
        if (previous is None or previous[0] != reason) and execution_cards.surface(
            database, card_id, now, urgent=True
        ):
            notifications.tell(database, card_id, "stuck", now)
    return True


def mark(
    database: sqlite3.Connection,
    card_id: str,
    reason: str,
    *,
    fix: Fix,
    connector: str | None = None,
    now: float,
    by: str | None = None,
    said: bool = False,
) -> None:
    """Keep the card's stuck reason and fix, telling no one: for the engine's own stuck cards,
    which tell the rep themselves (`watched_stuck_cards.stick`). `by` is the work that got stuck,
    the card's own unless a helper's."""
    database.execute(
        "INSERT INTO stuck_cards(task_id,stuck_task_id,reason,fix,stuck_at,connector,said) "
        "VALUES(?,?,?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET "
        "stuck_task_id=excluded.stuck_task_id,reason=excluded.reason,fix=excluded.fix,"
        "stuck_at=excluded.stuck_at,connector=excluded.connector,said=excluded.said",
        (card_id, by or card_id, reason, fix, now, connector if fix == "connect" else None, said),
    )
    if fix == "connect" and connector:
        # Here, not at the top: the rules read the Rolodex and routines, which import this.
        from atlas.store import work_area_rules

        work_area_rules.stuck_on(database, card_id, connector)


def find(database: sqlite3.Connection, card_id: str) -> Stuck | None:
    row = database.execute(
        "SELECT reason,fix,connector,said FROM stuck_cards WHERE task_id=?", (card_id,)
    ).fetchone()
    return Stuck(row[0], row[1], row[2], bool(row[3])) if row else None


def refusal(
    database: sqlite3.Connection,
    card_id: str,
    fix: object,
    connector: object,
    *,
    has_computer: bool,
) -> str | None:
    """Why the engine can't carry out `fix` on the card, in words for the model; None when it
    can. Connect needs a connector the rep can connect, Take over the rep's cloud computer, Apply
    a routine change this card's own work proposed and still waits on. Each refusal ends with
    `NO_FIX`."""
    why = _why_not(database, card_id, fix, connector, has_computer=has_computer)
    return f"{why} {NO_FIX}" if why else None


def _why_not(
    database: sqlite3.Connection,
    card_id: str,
    fix: object,
    connector: object,
    *,
    has_computer: bool,
) -> str | None:
    if fix not in FIXES:
        return (
            "A stuck card needs the fix that gets the work going: connect (with its connector), "
            "take_over or try_again."
        )
    if fix == "connect":
        return connector_refusal(database, connector)
    if fix == "try_again" and not carries_on(database, card_id):
        return "Try again can't carry this work on: its routine was stopped or passed its deadline."
    if fix == "take_over" and not has_computer:
        return "Take over hands the user the cloud computer, and this profile has none."
    return None


def carries_on(database: sqlite3.Connection, card_id: str) -> bool:
    """Whether Try again can run the card's work again: not once the rep stopped its routine,
    or its routine passed its deadline (`task.continue` refuses both), unless this run is the one
    that stopped it (`routine_states.run_fence`)."""
    return routine_states.run_fence(database, card_id) != "stopped"


def ended(database: sqlite3.Connection, card_id: str, why: str, now: float) -> None:
    """Work no fix can carry on reaches the rep as a result saying it ended before it finished,
    `why` in a sentence, and what it got done: Atlas's words on the card, else its last
    checkpoint; never a stuck card, never a notice."""
    from atlas.store import checkpoints, coordinator_reports

    card = execution_cards.find(database, card_id)
    if card is None:
        return
    done = card.communication or checkpoints.latest(database, card_id)[1]
    words = " ".join(["This work ended before it finished.", why.strip()]).strip() + (
        f" What it got done: {done.strip()}"
        if done.strip()
        else " It got nothing done before then."
    )
    with transaction(database):
        clear(database, [card_id])
        notifications.settle(database, [card_id])
        execution_cards.status_card(database, card_id)
        execution_cards.communicate(
            database,
            card_id,
            title=card.title,
            text=words,
            category=card.category,
            reason=card.category_reason,
            quiet=False,
        )
        if coordinator_reports.holds(database, card_id):
            coordinator_reports.report(database, card_id, "done", now)
        execution_cards.surface(database, card_id, now, urgent=True)


def stuck_work(database: sqlite3.Connection, card_id: str) -> str:
    """The work that got the card stuck: its own, or one of its helpers'."""
    row = database.execute(
        "SELECT stuck_task_id FROM stuck_cards WHERE task_id=?", (card_id,)
    ).fetchone()
    return str(row[0]) if row else card_id


def connector_refusal(
    database: sqlite3.Connection, connector: object, *, in_chat: bool = False
) -> str | None:
    """Why the rep can't connect `connector`, in words for the model; None for a connector the
    Connectors page has (a provider id, switched on) that isn't already connected and working.
    `in_chat`: asked for a chat's Connect card, which has no stuck card's Try again to offer."""
    if not isinstance(connector, str) or not connector:
        return "Name the connector Connect opens, a provider id such as hubspot."
    if (
        connector not in connections.PROVIDER_NAMES
        or apps.switched_off(connector)
        or not config.finance_switched_on(connector)
    ):
        # Words for the model alone, so the rep's step shows none of them (`shown_summary` drops
        # a sentence naming a tool): live 2026-10-20 "You can't connect 'mac'…" showed in a chat.
        return (
            f"AskToConnect takes a connector the Connectors page has and {connector!r} isn't "
            "one, so offer the user only what Atlas can do."
        )
    if connections.all_connected(database, connector):
        name = connections.PROVIDER_NAMES[connector]
        return f"{name} is already connected: use it." + (
            "" if in_chat else " If it still fails, the fix is try_again."
        )
    return None


def holds(database: sqlite3.Connection, task_id: str) -> bool:
    """True while this very work keeps its card stuck, so it can't end as completed."""
    return (
        database.execute("SELECT 1 FROM stuck_cards WHERE stuck_task_id=?", (task_id,)).fetchone()
        is not None
    )


def clear(database: sqlite3.Connection, task_ids: list[str]) -> None:
    """The rep took the work on again (Try again) or stopped it: no card stays stuck by it, and
    the words Atlas wrote for a stuck card leave with it (the work's next message, if any, is
    its result)."""
    marks = ",".join("?" for _ in task_ids)
    with transaction(database):
        database.execute(
            "UPDATE execution_cards SET communication=NULL,your_move='' WHERE task_id IN "
            "(SELECT task_id FROM "
            f"stuck_cards WHERE said=1 AND (task_id IN ({marks}) OR stuck_task_id IN ({marks})))",
            (*task_ids, *task_ids),
        )
        database.execute(
            f"DELETE FROM stuck_cards WHERE task_id IN ({marks}) OR stuck_task_id IN ({marks})",
            (*task_ids, *task_ids),
        )


def blocker(database: sqlite3.Connection, task_id: str) -> str | None:
    """Why an Atlas card's own work, finishing now, can't count as done: the blocker it published,
    a checklist item it left blocked or a campaign it left blocked. None for work no Atlas card
    owns."""
    found = database.execute(
        "SELECT reason FROM stuck_cards WHERE stuck_task_id=?", (task_id,)
    ).fetchone()
    if found:
        return str(found[0])
    if execution_cards.owning_card(database, task_id, discussions=False) != task_id:
        return None
    from atlas.store import campaigns, task_todos

    blocked = [
        item.text + (f" ({item.note})" if item.note else "")
        for item in task_todos.page(database, task_id).items
        if item.status == "blocked"
    ]
    if blocked:
        return "Atlas is blocked on: " + "; ".join(blocked) + "."
    held = [
        reason
        for campaign in campaigns.list_campaigns(database, task_id=task_id)
        for reason in campaign.blockers
    ]
    return "The campaign is blocked: " + " ".join(held) if held else None


def shown(database: sqlite3.Connection, task_id: str) -> bool:
    """True when the Atlas card owning this work is already in front of the rep."""
    card_id = execution_cards.owning_card(database, task_id, discussions=False)
    card = execution_cards.find(database, card_id) if card_id else None
    return bool(card and card.visible)


def raise_card(
    database: sqlite3.Connection,
    *,
    key: str,
    title: str,
    reason: str,
    now: float,
    fix: Fix = "try_again",
    connector: str | None = None,
    open_item_id: str | None = None,
) -> str:
    """A stuck card for work with no run of its own (an offer Atlas follows, a promise, a job,
    an Open item past its deadline, which the card belongs to), one for each `key` while it stays
    stuck: a later reason for the same key changes that card. Its Try again follows that thing
    again (`stuck_fixes.again`; an Open item's runs Atlas on the card's words). A key the rep
    stopped raises nothing until it goes well (`stopped`). Returns the card's id."""
    from atlas.store import sessions, tasks

    with transaction(database):
        held = database.execute(
            "SELECT c.task_id FROM stopped_checks k JOIN execution_cards c ON c.origin_id=k.key "
            "AND c.origin_kind='follow' WHERE k.key=? ORDER BY c.scheduled_at DESC LIMIT 1",
            (key,),
        ).fetchone()
        if held:
            return str(held[0])
        if (existing := raised(database, key)) is not None:
            stuck(database, existing, reason, now=now, fix=fix, connector=connector)
            return existing
        session_id = uuid.uuid4().hex
        sessions.create_session(database, session_id, source="event", model="", now=now)
        message_id = sessions.add_message(
            database, session_id, sessions.Message("user", title + "\n\n" + reason), now=now
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=message_id,
            instruction=title,
            trigger="event",
            toolset="proactive",
            owner="atlas",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,open_item_id) VALUES(?,NULL,?,?,'follow',?,?)",
            (task.id, title, now, key, open_item_id),
        )
        stuck(database, task.id, reason, now=now, fix=fix, connector=connector)
        tasks.finish(database, task, "failed", now=now, result=reason)
    return task.id


def raised(database: sqlite3.Connection, key: str) -> str | None:
    """The stuck card `raise_card` raised for `key`, by task, while it stays stuck; None when there
    is none."""
    row = database.execute(
        "SELECT c.task_id FROM execution_cards c JOIN stuck_cards s ON s.task_id=c.task_id "
        "WHERE c.origin_kind='follow' AND c.origin_id=?",
        (key,),
    ).fetchone()
    return str(row[0]) if row else None


def asking_to_connect(database: sqlite3.Connection, connector: str, *, besides: str) -> str | None:
    """The card, by task, already in front of the user asking them to connect `connector`, other
    than `besides`: one missing connection is one card, never an ask on every item it blocks
    (.scratch/proactivity/spec.md)."""
    row = database.execute(
        "SELECT s.task_id FROM stuck_cards s JOIN execution_cards c ON c.task_id=s.task_id "
        "LEFT JOIN execution_attention a ON a.task_id=s.task_id WHERE s.fix='connect' "
        "AND s.connector=? AND s.task_id!=? AND COALESCE(a.declined,0)=0 LIMIT 1",
        (connector, besides),
    ).fetchone()
    return str(row[0]) if row else None


def withdraw(database: sqlite3.Connection, key: str) -> None:
    """The work `key` names goes again by itself: its stuck card leaves, notification and all, and a
    Stop the rep gave it no longer holds."""
    with transaction(database):
        database.execute("DELETE FROM stopped_checks WHERE key=?", (key,))
        for (card_id,) in database.execute(
            "SELECT task_id FROM execution_cards WHERE origin_kind='follow' AND origin_id=? "
            "AND task_id IN (SELECT task_id FROM stuck_cards)",
            (key,),
        ).fetchall():
            database.execute("DELETE FROM stuck_cards WHERE task_id=?", (card_id,))
            execution_cards.hide(database, card_id)


def stopped(database: sqlite3.Connection, task_ids: list[str], now: float) -> None:
    """The rep stopped this work: no card stays stuck by it, and each card it kept stuck leaves
    their view, notifications settled; a card with no run of its own also stops following its thing,
    raising no stuck card for it until it goes well again (`withdraw`)."""
    marks = ",".join("?" for _ in task_ids)
    with transaction(database):
        for card_id, origin, key in database.execute(
            "SELECT c.task_id,c.origin_kind,c.origin_id FROM stuck_cards s JOIN execution_cards c "
            f"ON c.task_id=s.task_id WHERE s.task_id IN ({marks}) OR s.stuck_task_id IN ({marks})",
            (*task_ids, *task_ids),
        ).fetchall():
            execution_cards.hide(database, card_id)
            if origin == "follow":
                database.execute(
                    "INSERT OR REPLACE INTO stopped_checks(key,stopped_at) VALUES(?,?)", (key, now)
                )
        clear(database, task_ids)
