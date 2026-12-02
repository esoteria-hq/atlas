"""Execution card identities, titles, follow-ups, how their work started (its origin), the Open
item a card of Atlas's own work belongs to, and the review cards and files their own work
prepared. An Open item has one card (`item_card`; .scratch/proactivity/spec.md): a card that
waited is checked still true before it shows and withdrawn when its situation moved on
(`withdraw_if_moved_on`), and an item's card coming in front of the user or leaving rewrites its
Live card line in OPEN_ITEMS.md (`came_or_went`)."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store import card_liveness, review_visibility, sessions, waits, working_day
from atlas.store.db import transaction
from atlas.store.lifecycles import ROUTINE_AUTOMATION, TASKS


@dataclass(frozen=True)
class Card:
    task_id: str
    routine_id: str | None
    title: str
    scheduled_at: float
    discussion_session_id: str | None
    definition_json: str
    memory_scope: str
    visible: bool
    deliver_at: float | None = None
    delivery_paused: bool = False
    origin_kind: str = "routine"
    origin_id: str = ""
    category: str = "answer"
    category_reason: str = ""
    communication: str | None = None
    communication_refs: str = "{}"
    # When it last came in front of the rep; None while it never has.
    shown_at: float | None = None
    # What Atlas suggests the rep do next, apart from what happened; '' when nothing.
    your_move: str = ""
    # The Open item a card of Atlas's own work belongs to; None for briefs, write-ups, saved
    # routines' runs and the rep's own work.
    open_item_id: str | None = None

    @property
    def chosen_category(self) -> str | None:
        """The Grow, Save or Answer Atlas chose for the card, which always comes with its reason;
        None while it chose none (a Wake-up whose only card is a draft), when `category` is only
        the column's default."""
        return self.category if self.category_reason else None


def find(database: sqlite3.Connection, task_id: str) -> Card | None:
    row = database.execute("SELECT * FROM execution_cards WHERE task_id=?", (task_id,)).fetchone()
    return Card(*row) if row else None


def earlier(database: sqlite3.Connection, card: Card, *, most: int = 3) -> list[Card]:
    """The `most` cards before `card` from the same Open item (or, with none, the same routine),
    newest first: those that came in front of the user or that the Coordinator decided."""
    if card.open_item_id:
        same, value = "c.open_item_id=?", card.open_item_id
    elif card.routine_id:
        same, value = "c.routine_id=?", card.routine_id
    else:
        return []
    return [
        Card(*row)
        for row in database.execute(
            "SELECT c.* FROM execution_cards c "
            "LEFT JOIN coordinator_reports r ON r.task_id=c.task_id "
            f"WHERE {same} AND c.task_id!=? AND c.scheduled_at<=? "
            "AND (c.shown_at IS NOT NULL OR r.decision IS NOT NULL) "
            "ORDER BY c.scheduled_at DESC, c.task_id DESC LIMIT ?",
            (value, card.task_id, card.scheduled_at, most),
        )
    ]


def list_cards(database: sqlite3.Connection) -> list[Card]:
    """The cards shown (`card_liveness`, group `shown`), newest first. Unbounded, so a reader
    bounds them only after dropping the results that faded (`card_liveness.faded`)."""
    return [
        Card(*row)
        for row in database.execute(
            "SELECT c.* FROM execution_cards c "
            f"JOIN tasks t ON t.id=c.task_id {card_liveness.JOIN} "
            f"WHERE {card_liveness.where('shown')} "
            "ORDER BY c.scheduled_at DESC,c.task_id DESC"
        )
    ]


def set_aside_cards(database: sqlite3.Connection) -> list[Card]:
    """The cards the user set aside with Not now that haven't come back yet, newest first."""
    return [
        Card(*row)
        for row in database.execute(
            f"SELECT c.* FROM execution_cards c {card_liveness.JOIN} "
            f"WHERE {card_liveness.STANDING}='set_aside' "
            "ORDER BY c.scheduled_at DESC,c.task_id DESC"
        )
    ]


_ON_THE_USER = sorted(waits.ON_THE_REP)


def item_card(
    database: sqlite3.Connection, item_id: str, *, besides: str, now: float
) -> str | None:
    """The card an Open item already has, by task, other than `besides`: one with something said
    on it, a question, approval or fix waiting on the user (`waits.ON_THE_REP`), or a stuck card
    whose work ended, that the user hasn't dismissed (`card_liveness`, group `kept`: shown, set
    aside or still to show) and that hasn't faded off Home (`card_liveness.standing`: one set
    aside starts its day again when it comes back, so it still holds). An item has at most one
    (.scratch/proactivity/spec.md); read inside the publishing transaction, so two runs finishing
    at once can't both make one."""
    rows = database.execute(
        f"SELECT c.*,t.status,{card_liveness.STANDING} FROM execution_cards c "
        f"JOIN tasks t ON t.id=c.task_id {card_liveness.JOIN} "
        f"WHERE c.open_item_id=? AND c.task_id!=? AND {card_liveness.where('kept')} "
        "ORDER BY c.scheduled_at DESC",
        (item_id, besides),
    ).fetchall()
    day = working_day.current()
    for *fields, status, stored in rows:
        card = Card(*fields)
        if _needs_the_user(database, card.task_id):
            return card.task_id
        if status in TASKS.group("not_done") or card.communication is None:
            continue
        # A result nobody touched no longer holds its item's one card once it faded off Home.
        faded = faded_off_home(database, card, status=status, now=now, day=day)
        if card_liveness.standing(stored, faded=faded) == "faded":
            continue
        return card.task_id
    return None


def belong(database: sqlite3.Connection, task_id: str, item_id: str) -> None:
    """The card belongs to this Open item from now on; an item has one card at a time
    (`item_card`)."""
    from atlas.store import open_items_file

    database.execute(
        "UPDATE execution_cards SET open_item_id=? WHERE task_id=?", (item_id, task_id)
    )
    open_items_file.write(database)


def claim(database: sqlite3.Connection, task_id: str, item_id: str) -> None:
    """`task_id`'s work wrote the open item `item_id`: the card owning that work belongs to it
    when the card is of Atlas's own work and has no item yet, so a card waiting on the user is its
    item's before any result names it. A card with an item keeps it; a saved routine's run, a
    brief and the user's own work (their discussion of a card among it) claim none."""
    card_id = owning_card(database, task_id, discussions=False)
    card = find(database, card_id) if card_id else None
    if card is None or card.open_item_id is not None or card.origin_kind == "routine":
        return
    if atlas_initiated(database, card.task_id):
        belong(database, card.task_id, item_id)


def live_cards(database: sqlite3.Connection, item_id: str, *, now: float) -> list[Card]:
    """The Open item's cards in front of the user at `now` (`card_liveness`, group `shown`:
    neither still to show, set aside nor dismissed), newest first, without a Finding that faded
    off Home by then (`faded_off_home`), so Atlas never joins news to a card the user can't
    see."""
    day = working_day.current()
    return [
        card
        for card, status in _shown(database, item_id)
        if not faded_off_home(database, card, status=status, now=now, day=day)
    ]


def shown_cards(database: sqlite3.Connection, item_id: str) -> list[Card]:
    """The Open item's cards shown, as stored (`card_liveness`, group `shown`), newest first,
    with no clock read: the copy of OPEN_ITEMS.md on disk (`open_items_file.stored`), which no
    fade changes."""
    return [card for card, _ in _shown(database, item_id)]


def _shown(database: sqlite3.Connection, item_id: str) -> list[tuple[Card, str]]:
    rows = database.execute(
        f"SELECT c.*,t.status FROM execution_cards c {card_liveness.JOIN} "
        "LEFT JOIN tasks t ON t.id=c.task_id "
        f"WHERE c.open_item_id=? AND {card_liveness.where('shown')} "
        "ORDER BY c.scheduled_at DESC,c.task_id DESC",
        (item_id,),
    ).fetchall()
    return [(Card(*fields), status or "") for *fields, status in rows]


def faded_off_home(
    database: sqlite3.Connection,
    card: Card,
    *,
    status: str,
    now: float,
    day: working_day.WorkingDay,
) -> bool:
    """Whether `card` is a Finding that faded off Home by `now` (`card_liveness.faded`), its work
    `status`, the user's part read here: none of its work waits on them and it has no stuck
    card."""
    needs_you = _needs_the_user(database, card.task_id)
    return card_liveness.faded(database, card, needs_you=needs_you, status=status, now=now, day=day)


def _needs_the_user(database: sqlite3.Connection, card_id: str) -> bool:
    """Whether something of the card's work waits on the user, or it is stuck (`stuck_cards`)."""
    stuck = database.execute("SELECT 1 FROM stuck_cards WHERE task_id=?", (card_id,)).fetchone()
    return stuck is not None or bool(user_waits(database, card_id))


# How a task's work started, the authority it carries following from it: the user asked for it
# (a chat or Compose request, their follow-up on a card); a routine they accepted is running; a
# later check Atlas scheduled to finish a task the user asked for; or Atlas started it itself.
type Origin = Literal["user_request", "routine", "task_continuation", "atlas_initiated"]


@dataclass(frozen=True)
class WorkOrigin:
    """A root task's origin, with the routine a run belongs to and, for a check continuing
    other work, the task it continues (`routines.MadeBy`); for a Next check's Wake-up, the Open
    item whose kept authority it runs with (`next_check_authority`)."""

    origin: Origin
    routine_id: str | None = None
    continues_task_id: str | None = None
    open_item_id: str | None = None


def origin(database: sqlite3.Connection, root_id: str) -> WorkOrigin:
    """How the work of the root task `root_id` started. Its Atlas card says: a source event, a
    connection review or something Atlas follows is Atlas's own; a run of a routine (an Open
    item's check of the release before among them) is as its routine's maker made it, and a Next
    check's Wake-up as its item keeps (`next_check_authority`), so one finishing the user's
    request keeps that request's authority. A task with no card of its own is the user's when
    they asked for it (a chat or Compose request, their follow-up on a card), else Atlas's own;
    Atlas carrying a card's own work on with news (`carries_on_card`) keeps that card's origin."""
    row = database.execute(
        "SELECT c.origin_kind,c.routine_id,COALESCE(r.origin,i.check_origin),"
        "COALESCE(r.continues_task_id,i.check_continues_task_id),i.id FROM execution_cards c "
        "LEFT JOIN routines r ON r.id=c.routine_id "
        "LEFT JOIN open_items i ON i.id=c.open_item_id AND c.origin_kind='check' "
        "AND c.routine_id IS NULL WHERE c.task_id=?",
        (root_id,),
    ).fetchone()
    if row is None and (card := carries_on_card(database, root_id)):
        return origin(database, card)
    if row is None:
        followup = database.execute(
            "SELECT 1 FROM execution_followups WHERE task_id=?", (root_id,)
        ).fetchone()
        trigger = database.execute("SELECT trigger FROM tasks WHERE id=?", (root_id,)).fetchone()
        asked = followup is not None or bool(trigger and trigger[0] in {"chat", "compose"})
        return WorkOrigin("user_request" if asked else "atlas_initiated")
    kind, routine_id, made, continues, item_id = row
    if kind == "rep":
        return WorkOrigin("user_request")
    if kind not in {"routine", "check"} or made is None:
        return WorkOrigin("atlas_initiated", open_item_id=item_id)
    return WorkOrigin(made, routine_id, continues, item_id)


def atlas_initiated(database: sqlite3.Connection, root_id: str) -> bool:
    """True when Atlas started this work itself (a source event, a connection review, its own
    follow-up), so no request of the user's covers an external effect it prepares; a check
    finishing a task the user asked for keeps that task's authority (`origin`)."""
    return origin(database, root_id).origin == "atlas_initiated"


def own_work_card(database: sqlite3.Connection, task_id: str) -> Card | None:
    """The Atlas card of work Atlas started itself that owns the task's work: for an Atlas card
    its own id, for an approval card the task that proposed it. None for a chat's work, the user's
    discussion of a card, and work the user asked for (a routine they made, a check finishing
    their request). Only such a card asks why on Dismiss and offers Stop bringing these."""
    card_id = owning_card(database, task_id, discussions=False)
    if card_id is None or not atlas_initiated(database, card_id):
        return None
    return find(database, card_id)


def carries_on_card(database: sqlite3.Connection, task_id: str) -> str | None:
    """The card whose own work the root task `task_id` carries on in the card's own session
    (Atlas handing it later news, `item_cards.join`), by id; None for the rep's discussion of a
    card, which has a session of its own, and for any other task."""
    row = database.execute(
        "SELECT f.execution_id FROM execution_followups f JOIN tasks t ON t.id=f.task_id "
        "JOIN tasks c ON c.id=f.execution_id WHERE f.task_id=? AND t.session_id=c.session_id",
        (task_id,),
    ).fetchone()
    return str(row[0]) if row else None


def rep_discussion(database: sqlite3.Connection, task_id: str, session_id: str) -> bool:
    """True when the task is the rep's own follow-up discussion of a card (`execution.ask`), not
    work Atlas admitted under the card itself."""
    return (
        database.execute(
            "SELECT 1 FROM execution_followups f JOIN execution_cards c "
            "ON c.task_id=f.execution_id WHERE f.task_id=? AND c.discussion_session_id=?",
            (task_id, session_id),
        ).fetchone()
        is not None
    )


def communicate(
    database: sqlite3.Connection,
    task_id: str,
    *,
    title: str,
    text: str,
    category: str,
    reason: str,
    quiet: bool,
    prepared_files: list[str] | None = None,
    your_move: str = "",
) -> None:
    """Keep the card's useful communication (what happened and the rep's next move), the files it
    links and whether its occurrence stays quiet, together; a later communication replaces the
    links and the move."""
    refs = json.dumps({"files": prepared_files or []})
    with transaction(database):
        database.execute(
            "UPDATE execution_cards SET title=?,communication=?,category=?,category_reason=?,"
            "communication_refs=?,your_move=? WHERE task_id=?",
            (title, text, category, reason, refs, your_move, task_id),
        )
        database.execute("UPDATE routine_progress SET quiet=? WHERE task_id=?", (quiet, task_id))


def keep_quiet(database: sqlite3.Connection, task_id: str) -> None:
    """The occurrence's card stays out of the rep's view when its work ends."""
    database.execute(
        "INSERT INTO routine_progress(task_id,progress_json,quiet) VALUES(?,'{}',1) "
        "ON CONFLICT(task_id) DO UPDATE SET quiet=1",
        (task_id,),
    )


def categorize(database: sqlite3.Connection, task_id: str, category: str, reason: str) -> None:
    """Keep the Grow, Save or Answer Atlas chose for the card with its reason, its words left as
    they are (a brief's are its document)."""
    with transaction(database):
        database.execute(
            "UPDATE execution_cards SET category=?,category_reason=? WHERE task_id=?",
            (category, reason, task_id),
        )


_FAMILY = (
    "WITH RECURSIVE family(id,session_id) AS (SELECT id,session_id FROM tasks WHERE id=? "
    "OR id IN (SELECT task_id FROM execution_followups WHERE execution_id=?) "
    "UNION ALL SELECT t.id,t.session_id FROM tasks t JOIN family f ON t.parent_id=f.id) "
)


def family(database: sqlite3.Connection, card_id: str) -> list[tuple[str, str, str | None]]:
    """Every task of the card's own work (its occurrence, its follow-ups and their helpers), as
    `owning_card` finds them, by id with its status and wait, oldest first, in one query."""
    return [
        (str(row[0]), str(row[1]), row[2])
        for row in database.execute(
            _FAMILY + "SELECT t.id,t.status,t.wait_reason FROM tasks t "
            "WHERE t.id IN (SELECT id FROM family) ORDER BY t.updated_at,t.rowid",
            (card_id, card_id),
        )
    ]


def waiting_cards(database: sqlite3.Connection, card_id: str) -> list[str]:
    """The ids of the cards waiting for the user's yes anywhere in the card's own work: made in a
    session of its tasks, or bound to one of them wherever it waits (a Subagent's card waits in its
    parent's or root's chat)."""
    return [
        str(row[0])
        for row in database.execute(
            _FAMILY + "SELECT id FROM approvals WHERE status='pending' AND (session_id IN "
            "(SELECT session_id FROM family) OR id IN (SELECT card_id FROM action_reviews "
            "WHERE task_id IN (SELECT id FROM family)))",
            (card_id, card_id),
        )
    ]


@dataclass(frozen=True)
class UserWait:
    """A current wait on the user anywhere in a card's work, including follow-ups and helpers."""

    task_id: str
    reason: str
    since: float


def user_waits(database: sqlite3.Connection, card_id: str) -> list[UserWait]:
    """Current waits on the user in the card's whole family, oldest first; superseded work
    cannot keep a card waiting."""
    marks = ",".join("?" for _ in _ON_THE_USER)
    return [
        UserWait(*row)
        for row in database.execute(
            _FAMILY + "SELECT id,wait_reason,updated_at FROM tasks "
            "WHERE id IN (SELECT id FROM family) AND status='waiting' AND superseded=0 "
            f"AND wait_reason IN ({marks}) ORDER BY updated_at,id",
            (card_id, card_id, *_ON_THE_USER),
        )
    ]


def prepared(database: sqlite3.Connection, task_id: str) -> list[str]:
    """The published files this card's communication links that still exist and still belong to
    its own work, in the order it gave them."""
    card = find(database, task_id)
    if card is None:
        return []
    files = list(json.loads(card.communication_refs).get("files", []))
    if not files:
        return []
    found = owned_files(database, task_id, files)
    return [file for file in files if file in found]


def owned_files(database: sqlite3.Connection, task_id: str, files: list[str]) -> set[str]:
    """Which of these published files this card's own work made: its occurrence, its follow-ups
    and their helpers."""
    return {
        row[0]
        for row in database.execute(
            _FAMILY + "SELECT id FROM published_files WHERE task_id IN (SELECT id FROM family) "
            "AND id IN (SELECT value FROM json_each(?))",
            (task_id, task_id, json.dumps(files)),
        )
    }


def holding_drafts(database: sqlite3.Connection, task_id: str) -> list[str]:
    """The tasks of this card's own work with an approval card still waiting for the user's yes,
    however each ended: its occurrence, its follow-ups and their helpers, the user's own
    discussion of the card aside (that chat's drafts keep a chat's rules)."""
    return [
        work
        for (work,) in database.execute(
            _FAMILY + "SELECT DISTINCT r.task_id FROM action_reviews r JOIN approvals a "
            "ON a.id=r.card_id WHERE r.task_id IN (SELECT id FROM family) AND a.status='pending'",
            (task_id, task_id),
        )
        if owning_card(database, work, discussions=False) is not None
    ]


def reviews(database: sqlite3.Connection, task_id: str) -> list[str]:
    """The approval cards this card's own work prepared (its occurrence, its follow-ups and
    their helpers, by the task each card is bound to), oldest first. A helper's draft it
    withdrew to report back is not one: the rep never saw it. Internal execution receipts and
    active preparation are also omitted, using the same rule as standalone approvals."""
    return [
        row[0]
        for row in database.execute(
            _FAMILY + "SELECT a.id FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
            "JOIN tasks t ON t.id=r.task_id WHERE r.task_id IN (SELECT id FROM family) "
            "AND NOT (t.parent_id IS NOT NULL AND a.status='dismissed') "
            "ORDER BY a.created_at,a.rowid",
            (task_id, task_id),
        )
        if not review_visibility.internal(database, row[0])
    ]


def waits_on_rep(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether an approval card this card's own work prepared waits for the user's yes, or a
    question it asked waits for their answer."""
    cards = reviews(database, task_id)
    if (
        cards
        and database.execute(
            "SELECT 1 FROM approvals WHERE status='pending' "
            "AND id IN (SELECT value FROM json_each(?))",
            (json.dumps(cards),),
        ).fetchone()
    ):
        return True
    return (
        database.execute(
            _FAMILY + "SELECT 1 FROM tasks WHERE id IN (SELECT id FROM family) "
            "AND status='waiting' AND wait_reason='answer'",
            (task_id, task_id),
        ).fetchone()
        is not None
    )


def given_words(database: sqlite3.Connection, session_id: str) -> str:
    """The words a card's work was given (its request, source context and tool results, never
    the model's own), where any dollar figure on the card must be written."""
    return "\n".join(
        message.api_content or message.content
        for message in sessions.active_messages(database, session_id)
        if message.role != "assistant"
    )


def is_brief(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the card is one of the built-in briefs' editions (morning, pre-meeting, write-up)."""
    row = database.execute(
        "SELECT routine_id FROM execution_cards WHERE task_id=?", (task_id,)
    ).fetchone()
    return bool(row and row[0] and row[0].startswith("brief:"))


def status_card(database: sqlite3.Connection, task_id: str) -> None:
    """The card is a status card: it only says how Atlas's own work went (a routine's missed run,
    work that ended before it finished, the Open-items move, a login card), so there is no money
    in it to check, and its words never queue a money check however often they're rewritten
    (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md). For good: call it before
    the card's words are written, in the same transaction."""
    database.execute("INSERT OR IGNORE INTO status_cards(task_id) VALUES(?)", (task_id,))


def is_status(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the card only says how Atlas's own work went (`status_card`)."""
    found = database.execute("SELECT 1 FROM status_cards WHERE task_id=?", (task_id,))
    return found.fetchone() is not None


def retitle(database: sqlite3.Connection, task_id: str, title: str) -> None:
    database.execute("UPDATE execution_cards SET title=? WHERE task_id=?", (title, task_id))


def has_deliverable(database: sqlite3.Connection, task_id: str) -> bool:
    """Child publications and completed actions are useful outputs of the owning occurrence."""
    return (
        database.execute(
            "WITH RECURSIVE family(id,session_id) AS (SELECT id,session_id FROM tasks WHERE id=? "
            "UNION ALL SELECT t.id,t.session_id FROM tasks t JOIN family f ON t.parent_id=f.id) "
            "SELECT 1 FROM published_files WHERE task_id IN (SELECT id FROM family) UNION ALL "
            "SELECT 1 FROM approvals WHERE session_id IN (SELECT session_id FROM family) "
            "AND status='sent' LIMIT 1",
            (task_id,),
        ).fetchone()
        is not None
    )


def surface(
    database: sqlite3.Connection, task_id: str, now: float, *, urgent: bool = False
) -> bool:
    """Surface the owning occurrence once; questions and results keep that identity."""
    row = database.execute(
        "WITH RECURSIVE family(id,parent_id) AS ("
        "SELECT id,parent_id FROM tasks WHERE id=? UNION ALL "
        "SELECT t.id,t.parent_id FROM tasks t JOIN family f ON t.id=f.parent_id) "
        "SELECT task_id,visible,deliver_at,delivery_paused FROM execution_cards "
        "WHERE task_id IN (SELECT id FROM family) "
        "OR task_id IN (SELECT execution_id FROM execution_followups "
        "WHERE task_id IN (SELECT id FROM family)) "
        "ORDER BY task_id IN (SELECT execution_id FROM execution_followups "
        "WHERE task_id IN (SELECT id FROM family)) DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    if row is None:
        return True
    from atlas.store.coordinator_reports import holds

    if holds(database, row[0]):
        return False
    stood = card_liveness.of(database, row[0])
    # Dismissed, or set aside until a morning still to come (`execution_attention.wake`).
    if stood and (stood[0] == "dismissed" or stood[1] is not None and stood[1] > now):
        return False
    if not urgent and not row[1] and (row[3] or row[2] is not None and row[2] > now):
        return False
    database.execute(
        "UPDATE execution_cards SET shown_at=CASE WHEN visible=1 THEN shown_at ELSE ? END,"
        "visible=1 WHERE task_id=?",
        (now, row[0]),
    )
    if not row[1]:
        came_or_went(database, row[0])
    return True


def came_or_went(database: sqlite3.Connection, task_id: str) -> None:
    """The card came in front of the user or left: when it belongs to an Open item, the item's
    Live card line in OPEN_ITEMS.md changed."""
    item = database.execute(
        "SELECT open_item_id FROM execution_cards WHERE task_id=?", (task_id,)
    ).fetchone()
    if item and item[0]:
        from atlas.store import open_items_file

        open_items_file.write(database)


# What a card that waited says once its situation moved on before it showed.
MOVED_ON = "You replied on that thread yourself after this was prepared, so it isn't needed."


def moved_on(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the change that woke the card's work is answered already: the user wrote on its
    thread after the card was made. A card that waited (its notice settling, a delivery time, Not
    now) is checked right before it shows and withdrawn instead (.scratch/proactivity/spec.md)."""
    card = find(database, task_id)
    if card is None or card.origin_kind != "event" or not card.origin_id:
        return False
    from atlas.store import observations

    return observations.replied_since(database, card.origin_id, card.scheduled_at)


def withdraw_if_moved_on(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """Withdraw the card, saying why, when its situation moved on; whether it did."""
    if not moved_on(database, task_id):
        return False
    from atlas.store import execution_attention

    try:
        execution_attention.withdraw(database, task_id, now, MOVED_ON)
    except ValueError:
        return False
    return True


def deliver_due(database: sqlite3.Connection, now: float) -> None:
    """Deliver each card held for later once its hold ends: its delivery time came, or at once
    when its routine paused (`delivery_paused`), or stopped or expired while it still had a
    delivery time, since no later time will come for it. The hold comes off first, so a card it
    then declines (withdrawn, nothing to show, dismissed) is handled once and never again; a card
    that never had a hold was settled when its work ended (`notifications.record`). One waiting on
    the Coordinator, or that it dropped, is left to it: its show delivers it
    (`notifications.shown`)."""
    from atlas.store.notifications import record
    from atlas.store.routine_automation import finish_one_off

    rows = database.execute(
        "SELECT c.task_id FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
        "LEFT JOIN routine_progress p ON p.task_id=t.id "
        "LEFT JOIN routine_automation a ON a.routine_id=c.routine_id "
        "LEFT JOIN coordinator_reports r ON r.task_id=c.task_id "
        "WHERE c.visible=0 AND t.status='completed' AND COALESCE(p.quiet,0)=0 "
        "AND (r.task_id IS NULL OR r.decision='show') "
        "AND (c.delivery_paused=1 OR c.deliver_at<=? OR c.deliver_at IS NOT NULL "
        f"AND COALESCE(a.state,'active') IN {ROUTINE_AUTOMATION.sql('held')})",
        (now,),
    ).fetchall()
    with transaction(database):
        for row in rows:
            database.execute(
                "UPDATE execution_cards SET delivery_paused=0,deliver_at=NULL WHERE task_id=?",
                (row[0],),
            )
            if withdraw_if_moved_on(database, row[0], now):
                continue
            record(database, row[0], now)
            card = find(database, row[0])
            if card and card.visible and card.routine_id:
                finish_one_off(database, card.routine_id)
                database.execute("UPDATE tasks SET updated_at=? WHERE id=?", (now, row[0]))


def hide(database: sqlite3.Connection, task_id: str) -> None:
    """The card leaves the rep's view, its notifications settled; it stays for What Atlas did."""
    from atlas.store import notifications

    database.execute("UPDATE execution_cards SET visible=0 WHERE task_id=?", (task_id,))
    notifications.settle(database, [task_id])
    came_or_went(database, task_id)


def owning_card(
    database: sqlite3.Connection, task_id: str, *, discussions: bool = True
) -> str | None:
    """The Atlas card owning a task's work: the card its root task is, or the one a follow-up root
    carries on; None for work no Atlas card owns, and with `discussions` False for the rep's own
    discussion of a card too (that chat shows what happened)."""
    root = database.execute(
        "WITH RECURSIVE up(id,parent_id,session_id) AS (SELECT id,parent_id,session_id FROM tasks "
        "WHERE id=? UNION ALL SELECT t.id,t.parent_id,t.session_id FROM tasks t JOIN up "
        "ON t.id=up.parent_id) SELECT id,session_id FROM up WHERE parent_id IS NULL",
        (task_id,),
    ).fetchone()
    if root is None or not discussions and rep_discussion(database, root[0], root[1]):
        return None
    return destination(database, root[0])


def destination(database: sqlite3.Connection, task_id: str) -> str | None:
    row = database.execute(
        "SELECT execution_id FROM execution_followups WHERE task_id=? UNION ALL "
        "SELECT task_id FROM execution_cards WHERE task_id=? LIMIT 1",
        (task_id, task_id),
    ).fetchone()
    return row[0] if row else None
