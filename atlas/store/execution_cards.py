"""Execution cards: their identities, titles, follow-ups, origin and Open item, and the review
cards and files their own work prepared."""

import json
import sqlite3
from collections.abc import Sequence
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
    shown_at: float | None = None
    your_move: str = ""
    open_item_id: str | None = None

    @property
    def chosen_category(self) -> str | None:
        """None while Atlas chose none and `category` is only the column's default."""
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
            "ORDER BY c.scheduled_at DESC, c.rowid DESC LIMIT ?",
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
            "ORDER BY c.scheduled_at DESC,c.rowid DESC"
        )
    ]


def set_aside_cards(database: sqlite3.Connection) -> list[Card]:
    """The cards the user set aside with Not now that haven't come back yet, newest first."""
    return [
        Card(*row)
        for row in database.execute(
            f"SELECT c.* FROM execution_cards c {card_liveness.JOIN} "
            f"WHERE {card_liveness.STANDING}='set_aside' "
            "ORDER BY c.scheduled_at DESC,c.rowid DESC"
        )
    ]


_ON_THE_USER = sorted(waits.ON_THE_REP)


def item_card(
    database: sqlite3.Connection, item_id: str, *, besides: str, now: float
) -> str | None:
    """The card an Open item already has, other than `besides`. Read it inside the publishing
    transaction, so two runs finishing at once can't both make one."""
    rows = database.execute(
        f"SELECT c.*,t.status,{card_liveness.STANDING} FROM execution_cards c "
        f"JOIN tasks t ON t.id=c.task_id {card_liveness.JOIN} "
        f"WHERE c.open_item_id=? AND c.task_id!=? AND {card_liveness.where('kept')} "
        "ORDER BY c.scheduled_at DESC,c.rowid DESC",
        (item_id, besides),
    ).fetchall()
    day = working_day.current()
    for *fields, status, stored in rows:
        card = Card(*fields)
        if _needs_the_user(database, card.task_id):
            return card.task_id
        if status in TASKS.group("not_done") or card.communication is None:
            continue
        faded = faded_off_home(database, card, status=status, now=now, day=day)
        if card_liveness.standing(stored, faded=faded) == "faded":
            continue
        return card.task_id
    return None


def belong(database: sqlite3.Connection, task_id: str, item_id: str) -> None:
    """The card belongs to this Open item from now on; an item has one card at a time."""
    from atlas.store import open_items_file

    database.execute(
        "UPDATE execution_cards SET open_item_id=? WHERE task_id=?", (item_id, task_id)
    )
    open_items_file.write(database)


def claim(database: sqlite3.Connection, task_id: str, item_id: str) -> None:
    """The card owning `task_id`'s work belongs to `item_id` when it is of Atlas's own work and has
    no item yet. A card with an item keeps it; a routine's run, a brief and the user's own work
    claim none."""
    card_id = owning_card(database, task_id, discussions=False)
    card = find(database, card_id) if card_id else None
    if card is None or card.open_item_id is not None or card.origin_kind == "routine":
        return
    if atlas_initiated(database, card.task_id):
        belong(database, card.task_id, item_id)


def live_cards(database: sqlite3.Connection, item_id: str, *, now: float) -> list[Card]:
    """The Open item's cards in front of the user at `now`, newest first, without a Finding that
    faded off Home by then."""
    day = working_day.current()
    return [
        card
        for card, status in _shown(database, item_id)
        if not faded_off_home(database, card, status=status, now=now, day=day)
    ]


def shown_cards(database: sqlite3.Connection, item_id: str) -> list[Card]:
    """The Open item's cards shown, as stored, newest first, with no clock read."""
    return [card for card, _ in _shown(database, item_id)]


def _shown(database: sqlite3.Connection, item_id: str) -> list[tuple[Card, str]]:
    rows = database.execute(
        f"SELECT c.*,t.status FROM execution_cards c {card_liveness.JOIN} "
        "LEFT JOIN tasks t ON t.id=c.task_id "
        f"WHERE c.open_item_id=? AND {card_liveness.where('shown')} "
        "ORDER BY c.scheduled_at DESC,c.rowid DESC",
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
    needs_you = _needs_the_user(database, card.task_id)
    return card_liveness.faded(database, card, needs_you=needs_you, status=status, now=now, day=day)


def _needs_the_user(database: sqlite3.Connection, card_id: str) -> bool:
    stuck = database.execute("SELECT 1 FROM stuck_cards WHERE task_id=?", (card_id,)).fetchone()
    return stuck is not None or bool(user_waits(database, card_id))


type Origin = Literal["user_request", "routine", "task_continuation", "atlas_initiated"]


@dataclass(frozen=True)
class WorkOrigin:
    origin: Origin
    routine_id: str | None = None
    continues_task_id: str | None = None
    open_item_id: str | None = None


def origin(database: sqlite3.Connection, root_id: str) -> WorkOrigin:
    """How the root task's work started, as its Atlas card says. A routine's run is as its maker
    made it, a Next check's Wake-up as its item keeps; a task with no card is the user's when they
    asked for it, else Atlas's own."""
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
    """True when Atlas started this work itself, so no request of the user's covers an external
    effect it prepares."""
    return origin(database, root_id).origin == "atlas_initiated"


def own_work_card(database: sqlite3.Connection, task_id: str) -> Card | None:
    """The Atlas card of work Atlas started itself that owns the task's work; None for a chat's
    work, the user's discussion of a card, and work the user asked for."""
    card_id = owning_card(database, task_id, discussions=False)
    if card_id is None or not atlas_initiated(database, card_id):
        return None
    return find(database, card_id)


def carries_on_card(database: sqlite3.Connection, task_id: str) -> str | None:
    """The card whose own work the root task carries on in the card's session; None for the
    user's discussion of a card and for any other task."""
    row = database.execute(
        "SELECT f.execution_id FROM execution_followups f JOIN tasks t ON t.id=f.task_id "
        "JOIN tasks c ON c.id=f.execution_id WHERE f.task_id=? AND t.session_id=c.session_id",
        (task_id,),
    ).fetchone()
    return str(row[0]) if row else None


def rep_discussion(database: sqlite3.Connection, task_id: str, session_id: str) -> bool:
    """True when the task is the user's own follow-up discussion of a card, not work Atlas
    admitted under the card itself."""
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
    """Keep the card's communication, the files it links and whether it stays quiet, together; a
    later one replaces the links and the move."""
    refs = json.dumps({"files": prepared_files or []})
    with transaction(database):
        database.execute(
            "UPDATE execution_cards SET title=?,communication=?,category=?,category_reason=?,"
            "communication_refs=?,your_move=? WHERE task_id=?",
            (title, text, category, reason, refs, your_move, task_id),
        )
        database.execute("UPDATE routine_progress SET quiet=? WHERE task_id=?", (quiet, task_id))


def keep_quiet(database: sqlite3.Connection, task_id: str) -> None:
    """The occurrence's card stays out of the user's view when its work ends."""
    database.execute(
        "INSERT INTO routine_progress(task_id,progress_json,quiet) VALUES(?,'{}',1) "
        "ON CONFLICT(task_id) DO UPDATE SET quiet=1",
        (task_id,),
    )


def categorize(database: sqlite3.Connection, task_id: str, category: str, reason: str) -> None:
    """Keep the Grow, Save or Answer Atlas chose for the card with its reason; its words are left
    as they are."""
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
    """Every task of the card's own work, by id with its status and wait, oldest first."""
    return [
        (str(row[0]), str(row[1]), row[2])
        for row in database.execute(
            _FAMILY + "SELECT t.id,t.status,t.wait_reason FROM tasks t "
            "WHERE t.id IN (SELECT id FROM family) ORDER BY t.updated_at,t.rowid",
            (card_id, card_id),
        )
    ]


def waiting_cards(database: sqlite3.Connection, card_id: str) -> list[str]:
    """The ids of the cards waiting for the user's yes anywhere in the card's own work, wherever
    each waits."""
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
    however each ended; the user's own discussion of the card is left out."""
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
    """The approval cards this card's own work prepared, oldest first; a helper's draft withdrawn
    to report back, internal execution receipts and active preparation are left out."""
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
    row = database.execute(
        "SELECT routine_id FROM execution_cards WHERE task_id=?", (task_id,)
    ).fetchone()
    return bool(row and row[0] and row[0].startswith("brief:"))


def status_card(database: sqlite3.Connection, task_id: str) -> None:
    """Mark the card a status card for good, so its words never queue a money check
    (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md). Call it before the card's
    words are written, in the same transaction."""
    database.execute("INSERT OR IGNORE INTO status_cards(task_id) VALUES(?)", (task_id,))


def is_status(database: sqlite3.Connection, task_id: str) -> bool:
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
            # `+` keeps SQLite off the status index, which reads every sent card.
            "AND +status='sent' LIMIT 1",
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
    """Rewrites the Live card line in OPEN_ITEMS.md of the Open item the card belongs to, if any."""
    item = database.execute(
        "SELECT open_item_id FROM execution_cards WHERE task_id=?", (task_id,)
    ).fetchone()
    if item and item[0]:
        from atlas.store import open_items_file

        open_items_file.write(database)


MOVED_ON = "You replied on that thread yourself after this was prepared, so it isn't needed."


def moved_on(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the change that woke the card's work is answered already: the user wrote on its
    thread after the card was made."""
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

    return execution_attention.withdraw(database, task_id, now, MOVED_ON) is not None


def deliver_due(database: sqlite3.Connection, now: float) -> None:
    """Deliver each card held for later once its hold ends: its delivery time came, or its routine
    paused, stopped or expired. The hold comes off first, so each card is handled once; one
    waiting on the Coordinator is left to it."""
    from atlas.store.notifications import record
    from atlas.store.routine_automation import finish_one_off

    # The first test of the hold reads only the card, so one never held costs no look at its task.
    rows = database.execute(
        "SELECT c.task_id, COALESCE(m.muted, 0) FROM execution_cards c "
        "CROSS JOIN tasks t ON t.id=c.task_id "
        "LEFT JOIN routines m ON m.id=c.routine_id "
        "LEFT JOIN routine_progress p ON p.task_id=t.id "
        "LEFT JOIN routine_automation a ON a.routine_id=c.routine_id "
        "LEFT JOIN coordinator_reports r ON r.task_id=c.task_id "
        "WHERE c.visible=0 AND (c.delivery_paused=1 OR c.deliver_at IS NOT NULL) "
        "AND t.status='completed' AND COALESCE(p.quiet,0)=0 "
        "AND (r.task_id IS NULL OR r.decision='show') "
        "AND (c.delivery_paused=1 OR c.deliver_at<=? OR c.deliver_at IS NOT NULL "
        f"AND COALESCE(a.state,'active') IN {ROUTINE_AUTOMATION.sql('held')})",
        (now,),
    ).fetchall()
    if not rows:
        return
    with transaction(database):
        for row in rows:
            database.execute(
                "UPDATE execution_cards SET delivery_paused=0,deliver_at=NULL WHERE task_id=?",
                (row[0],),
            )
            if row[1] and not waits_on_rep(database, row[0]):
                continue
            if withdraw_if_moved_on(database, row[0], now):
                continue
            record(database, row[0], now)
            card = find(database, row[0])
            if card and card.visible and card.routine_id:
                finish_one_off(database, card.routine_id)
                database.execute("UPDATE tasks SET updated_at=? WHERE id=?", (now, row[0]))


def hide(database: sqlite3.Connection, task_id: str) -> None:
    """The card leaves the user's view, its notifications settled; it stays for What Atlas did."""
    from atlas.store import notifications

    database.execute("UPDATE execution_cards SET visible=0 WHERE task_id=?", (task_id,))
    notifications.settle(database, [task_id])
    came_or_went(database, task_id)


def owning_card(
    database: sqlite3.Connection, task_id: str, *, discussions: bool = True
) -> str | None:
    """The Atlas card owning a task's work: the card its root task is, or the one a follow-up root
    carries on; None for work no Atlas card owns, and with `discussions` False for the user's own
    discussion of a card too."""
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


def find_many(database: sqlite3.Connection, task_ids: Sequence[str]) -> dict[str, Card]:
    """The execution cards that exist, keyed by task_id."""
    unique = sorted(set(task_ids))
    found: dict[str, Card] = {}
    for start in range(0, len(unique), 500):
        chunk = unique[start : start + 500]
        marks = ",".join("?" * len(chunk))
        rows = database.execute(f"SELECT * FROM execution_cards WHERE task_id IN ({marks})", chunk)
        for row in rows:
            found[str(row[0])] = Card(*row)
    return found


def all_shown_cards(database: sqlite3.Connection) -> dict[str, list[tuple[Card, str]]]:
    """Every Open item's shown cards, newest first, with each card's task status."""
    grouped: dict[str, list[tuple[Card, str]]] = {}
    for *fields, status in database.execute(
        f"SELECT c.*,t.status FROM execution_cards c {card_liveness.JOIN} "
        f"LEFT JOIN tasks t ON t.id=c.task_id WHERE c.open_item_id IS NOT NULL "
        f"AND {card_liveness.where('shown')} ORDER BY c.scheduled_at DESC,c.rowid DESC"
    ):
        card = Card(*fields)
        assert card.open_item_id is not None
        grouped.setdefault(card.open_item_id, []).append((card, status or ""))
    return grouped


def user_waits_by_card(
    database: sqlite3.Connection, card_ids: Sequence[str]
) -> dict[str, list[UserWait]]:
    """Current waits on the user for each card's family, oldest first."""
    unique = sorted(set(card_ids))
    if not unique:
        return {}
    wait_marks = ",".join("?" for _ in _ON_THE_USER)
    grouped: dict[str, list[UserWait]] = {}
    for start in range(0, len(unique), 250):
        chunk = unique[start : start + 250]
        marks = ",".join("?" * len(chunk))
        rows = database.execute(
            "WITH RECURSIVE family(card_id,id) AS ("
            f"SELECT id,id FROM tasks WHERE id IN ({marks}) "
            f"UNION ALL SELECT execution_id,task_id FROM execution_followups "
            f"WHERE execution_id IN ({marks}) "
            "UNION ALL SELECT f.card_id,t.id FROM tasks t JOIN family f ON t.parent_id=f.id) "
            "SELECT DISTINCT f.card_id,t.id,t.wait_reason,t.updated_at FROM family f "
            "JOIN tasks t ON t.id=f.id WHERE t.status='waiting' AND t.superseded=0 "
            f"AND t.wait_reason IN ({wait_marks}) ORDER BY t.updated_at,t.id",
            (*chunk, *chunk, *_ON_THE_USER),
        ).fetchall()
        for card_id, tid, reason, updated_at in rows:
            grouped.setdefault(str(card_id), []).append(UserWait(tid, reason, updated_at))
    return grouped


def reviews_by_task(database: sqlite3.Connection) -> dict[str, list[tuple[float, int, str, str]]]:
    """Non-internal review cards by proposing task_id as (created_at, rowid, card_id, status)."""
    saved = review_visibility.SAVED_BY_ATLAS_SQL
    grouped: dict[str, list[tuple[float, int, str, str]]] = {}
    rows = database.execute(
        "SELECT r.task_id,a.created_at,a.rowid,a.id,a.status FROM action_reviews r "
        "JOIN approvals a ON a.id=r.card_id JOIN tasks t ON t.id=r.task_id "
        "WHERE NOT (t.parent_id IS NOT NULL AND a.status='dismissed') "
        "AND a.id NOT IN (SELECT action_id FROM requested_actions) "
        f"AND a.id NOT IN (SELECT id FROM approvals WHERE {saved}) "
        "AND NOT EXISTS (SELECT 1 FROM task_steps s WHERE s.task_id=r.task_id "
        "AND s.call_id=a.tool_call_id AND s.status='started' AND t.status='running') "
        "ORDER BY a.created_at,a.rowid"
    ).fetchall()
    for task_id, created_at, rowid, card_id, status in rows:
        grouped.setdefault(str(task_id), []).append(
            (float(created_at), int(rowid), str(card_id), str(status))
        )
    return grouped


def _task_roots(database: sqlite3.Connection, unique: list[str]) -> dict[str, tuple[str, str]]:
    roots: dict[str, tuple[str, str]] = {}
    for start in range(0, len(unique), 500):
        chunk = unique[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for orig, root_id, session_id in database.execute(
            "WITH RECURSIVE up(orig,id,parent_id,session_id) AS ("
            f"SELECT id,id,parent_id,session_id FROM tasks WHERE id IN ({marks}) "
            "UNION ALL SELECT up.orig,t.id,t.parent_id,t.session_id FROM tasks t "
            "JOIN up ON t.id=up.parent_id) "
            "SELECT orig,id,session_id FROM up WHERE parent_id IS NULL",
            chunk,
        ):
            roots[str(orig)] = (str(root_id), str(session_id))
    return roots


def _destinations(database: sqlite3.Connection, root_ids: list[str]) -> dict[str, str]:
    dest: dict[str, str] = {}
    for start in range(0, len(root_ids), 500):
        chunk = root_ids[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for tid, eid in database.execute(
            f"SELECT task_id,execution_id FROM execution_followups WHERE task_id IN ({marks})",
            chunk,
        ):
            dest[str(tid)] = str(eid)
        for (tid,) in database.execute(
            f"SELECT task_id FROM execution_cards WHERE task_id IN ({marks})", chunk
        ):
            dest.setdefault(str(tid), str(tid))
    return dest


def owning_cards(
    database: sqlite3.Connection, task_ids: Sequence[str], *, discussions: bool = True
) -> dict[str, str]:
    """Batch version of `owning_card` for `task_ids`."""
    unique = sorted(set(task_ids))
    roots = _task_roots(database, unique) if unique else {}
    if not roots:
        return {}
    root_ids = sorted({root_id for root_id, _ in roots.values()})
    excluded: set[tuple[str, str]] = set()
    if not discussions:
        for start in range(0, len(root_ids), 500):
            chunk = root_ids[start : start + 500]
            marks = ",".join("?" * len(chunk))
            rows = database.execute(
                "SELECT f.task_id,c.discussion_session_id FROM execution_followups f "
                "JOIN execution_cards c ON c.task_id=f.execution_id "
                f"WHERE f.task_id IN ({marks}) AND c.discussion_session_id IS NOT NULL",
                chunk,
            )
            excluded.update((str(tid), str(sid)) for tid, sid in rows)
    dest = _destinations(database, root_ids)
    return {
        orig: dest[rid]
        for orig, (rid, sid) in roots.items()
        if (rid, sid) not in excluded and rid in dest
    }


def own_work_ids(database: sqlite3.Connection, task_ids: Sequence[str]) -> set[str]:
    """Subset of `task_ids` where `own_work_card(database, task_id) is not None`."""
    owners = owning_cards(database, task_ids, discussions=False)
    unique = sorted(set(owners.values()))
    atlas_cards: set[str] = set()
    for start in range(0, len(unique), 500):
        chunk = unique[start : start + 500]
        marks = ",".join("?" * len(chunk))
        rows = database.execute(
            "SELECT c.task_id,c.origin_kind,COALESCE(r.origin,i.check_origin) "
            "FROM execution_cards c LEFT JOIN routines r ON r.id=c.routine_id "
            "LEFT JOIN open_items i ON i.id=c.open_item_id AND c.origin_kind='check' "
            f"AND c.routine_id IS NULL WHERE c.task_id IN ({marks})",
            chunk,
        )
        atlas_cards.update(
            str(cid)
            for cid, kind, made in rows
            if kind != "rep"
            and (kind not in {"routine", "check"} or made is None or made == "atlas_initiated")
        )
    return {tid for tid, cid in owners.items() if cid in atlas_cards}
