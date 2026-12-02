"""Notifications (GLOSSARY: Notification; `.scratch/card-system/spec.md` decision 12): durable
notices, each leased to one of the rep's Devices at a time. An approval, question or stuck card
notifies, once when it first needs the rep and again only when it needs them afresh (a new
question, a new stuck reason, a newly prepared approval card); a finished run or a result never
does, but for a Comeback that showed the user a message, which rings once opening its chat
(`MESSAGE`). What a notice says is worked out when a Device claims it: what its card
needs now, the most pressing first, and that card's heading (`open_need`; an approval card's own
heading is read by `atlas.api.notifications`); a notice whose need closed first is never shown.
A notice for a card Atlas brought unasked settles `SETTLE` before a Device may show it, so a
second card about the same thing can join it first, and at most the day's limit of such cards
ring (`may_ring`, the user's `writing_first.notifications_a_day`, else
`proactivity.daily_notifications`) unless one has a stated urgent reason (`urgent`); past it a
card arrives quietly on Home (.scratch/proactivity/spec.md), as does one Atlas chose to bring
quietly, with its reason (`quiet`; .scratch/proactivity-lessons/spec.md). Outside the hours the
user lets Atlas write first (`writing_first.hours`), every notice Atlas raised without the user
in the turn (`writes_first`: a card of work the user didn't ask for, a routine's and an Open item
check's among them, or one Atlas posted by itself in a chat) waits until they open, urgent or
not.
Simultaneous notices also wait for `api.notification_settle` to compare their cards before
delivery."""

import json
import sqlite3
import uuid
from datetime import datetime
from typing import Literal

from atlas import bringing
from atlas.store import (
    connect_search,
    connections,
    coordinator_reports,
    execution_cards,
    question_steps,
    sessions,
    waits,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.store.routine_memory import is_quiet
from atlas.store.waits import Need
from atlas.tool_names import current_name

# The most of a heading a notice carries; the card has all of it.
_HEADING_CHARS = 240
# The kind of notice a Comeback's message raises: nothing it needs, words Atlas wrote first.
MESSAGE = "message"
# How Atlas said a card of its own work arrives: ringing past the day's limit (`card_urgency`), or
# quietly (`card_quiet`). A card is in at most one of the two tables.
type Arrives = Literal["urgent", "quiet"]
_TABLES: dict[Arrives, str] = {"urgent": "card_urgency", "quiet": "card_quiet"}


def record(database: sqlite3.Connection, task_id: str, now: float) -> None:
    """The work changed state: finished work surfaces its Atlas card without a notice; work newly
    waiting on the rep notifies the card owning it, or its chat when no Atlas card does; work with
    neither (a round) notifies nothing."""
    with transaction(database):
        row = database.execute(
            "SELECT parent_id,status,wait_reason,last_notice FROM tasks WHERE id=?", (task_id,)
        ).fetchone()
        if row is None:
            return
        parent, status, wait, previous = row
        if status == "waiting":
            _waited(database, task_id, wait, previous, now)
        elif status in TASKS.group("ran_to_an_end") and parent is None and previous != status:
            _finished(database, task_id, status, now)
            if status == "completed":
                _came_back(database, task_id, now)


def _a_comeback(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the chat turn is a Comeback, Atlas's own turn there: what it asks writes first."""
    from atlas.store import comebacks

    return comebacks.item_of(database, task_id) is not None


def _came_back(database: sqlite3.Connection, task_id: str, now: float) -> None:
    """A Comeback that showed the user a message rings once, opening its chat and reading what it
    said: Atlas writing first, so it waits for the user's hours and counts against the day's
    number as a card Atlas brought unasked does, with no card to settle beside others. A silent
    one rings nothing."""
    from atlas.store import comebacks

    if not _a_comeback(database, task_id):
        return
    said = comebacks.said(database, task_id)
    if said is None or not may_ring(database, task_id, now):
        return
    database.execute(
        "INSERT INTO task_notifications(id,task_id,session_id,kind,heading,created_at,unasked,"
        "writes_first,settlement_checked) SELECT ?,id,session_id,?,?,?,1,1,1 FROM tasks "
        "WHERE id=?",
        (uuid.uuid4().hex, MESSAGE, _heading(said), now, task_id),
    )


def settle(database: sqlite3.Connection, task_ids: list[str]) -> None:
    """The notices for this work are done with: no Device shows them any more."""
    marks = ",".join("?" for _ in task_ids)
    database.execute(
        f"UPDATE task_notifications SET delivered=1 WHERE task_id IN ({marks})", task_ids
    )


def tell(database: sqlite3.Connection, task_id: str, need: Need, now: float) -> None:
    """Notify that the card owning `task_id`'s work needs the rep for `need`. A notice for it no
    Device has claimed yet says the newest need instead of a second one being added."""
    with transaction(database):
        _tell(database, execution_cards.owning_card(database, task_id), task_id, need, now)


def _waited(
    database: sqlite3.Connection, task_id: str, wait: str | None, previous: str | None, now: float
) -> None:
    need = waits.need(wait)
    owner = execution_cards.owning_card(database, task_id)
    if need is None:
        return
    key = _notice_key(database, task_id, wait)
    # A Connect card is what the work waits on when the rep's answer is connecting an app: it
    # reads "Stuck" and "Connect HubSpot", and its notice says the same.
    if wait == "answer" and (asked := _connect_asked(database, task_id)) is not None:
        need, key = "stuck", "connect:" + asked[0]
    if key == previous:
        return
    if (
        owner is not None
        and need in {"approval", "question", "stuck"}
        and _for_the_coordinator(database, owner, now)
    ):
        # Background work's draft, question or stuck card waits for the Coordinator to show it.
        return
    if owner is not None:
        from atlas.store import execution_attention

        execution_attention.needed_afresh(database, owner)
    if not execution_cards.surface(database, task_id, now, urgent=True):
        return
    database.execute("UPDATE tasks SET last_notice=? WHERE id=?", (key, task_id))
    _tell(database, owner, task_id, need, now)


def _finished(database: sqlite3.Connection, task_id: str, status: str, now: float) -> None:
    """A finished run's card reaches Home (a result once it has something to show, a failure at
    once); a brief's failure is its own stuck card (`briefs.stick_failed`)."""
    if status == "completed" and (
        is_quiet(database, task_id) or _nothing_to_show(database, task_id)
    ):
        return
    if execution_cards.is_brief(database, task_id):
        if status == "completed" and not _brief_for_the_coordinator(database, task_id, now):
            execution_cards.surface(database, task_id, now)
        return
    if status == "completed" and _for_the_coordinator(database, task_id, now):
        return
    if execution_cards.surface(database, task_id, now, urgent=status != "completed"):
        database.execute("UPDATE tasks SET last_notice=? WHERE id=?", (status, task_id))


def _for_the_coordinator(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """Whether background work's card (a routine's run, an Open item's check) waits for the
    Coordinator to show it: reported once, here, unless its run reported first, and held until
    it is shown. A stuck card raised without a report keeps to itself."""
    card = execution_cards.find(database, task_id)
    if card is None or card.origin_kind not in {"routine", "check"} or card.routine_id is None:
        return False
    if coordinator_reports.reported(database, task_id):
        return coordinator_reports.holds(database, task_id)
    from atlas.store import stuck_cards

    if stuck_cards.find(database, task_id) is not None:
        return False
    coordinator_reports.report(database, task_id, "done", now)
    return coordinator_reports.holds(database, task_id)


def _brief_for_the_coordinator(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """Whether an automatic brief's card waits for the Coordinator to show it: a brief Subagent's,
    reported once, here; one the user asked for is theirs and shows at once."""
    row = database.execute(
        "SELECT subagent_type,trigger FROM tasks WHERE id=?", (task_id,)
    ).fetchone()
    if row is None or row[0] != "brief" or row[1] != "event":
        return False
    coordinator_reports.report(database, task_id, "done", now)
    return coordinator_reports.holds(database, task_id)


def shown(database: sqlite3.Connection, task_id: str, now: float) -> None:
    """In the caller's transaction: the Coordinator showed this run's card, which reaches the user
    as any run's does: a finished run's as finished, one waiting on the user's yes with its
    notice."""
    row = database.execute(
        "SELECT status,wait_reason,last_notice FROM tasks WHERE id=?", (task_id,)
    ).fetchone()
    if row is not None and row[0] == "waiting":
        _waited(database, task_id, row[1], row[2], now)
    else:
        _finished(database, task_id, "completed", now)


def _nothing_to_show(database: sqlite3.Connection, task_id: str) -> bool:
    card = execution_cards.find(database, task_id)
    return bool(
        card
        and not card.visible
        and not card.communication
        and not database.execute(
            "SELECT 1 FROM tasks WHERE id=? AND result<>''", (task_id,)
        ).fetchone()
        and not execution_cards.has_deliverable(database, task_id)
    )


def _tell(
    database: sqlite3.Connection,
    owner: str | None,
    task_id: str,
    need: Need,
    now: float,
) -> None:
    root = database.execute(
        "WITH RECURSIVE up(id,parent_id) AS (SELECT id,parent_id FROM tasks WHERE id=? "
        "UNION ALL SELECT t.id,t.parent_id FROM tasks t JOIN up ON t.id=up.parent_id) "
        "SELECT t.session_id,s.source,t.id FROM up JOIN tasks t ON t.id=up.id "
        "LEFT JOIN sessions s ON s.id=t.session_id WHERE up.parent_id IS NULL",
        (task_id,),
    ).fetchone()
    if root is None or owner is None and root[1] not in sessions.LISTED_SOURCES:
        # Nothing the user could open: no card owns the work and its session is no chat (a round).
        return
    said = heading_of(database, task_id, need)
    card_or_work = owner or task_id
    # The run that needs the user says whose work it is, not its card: a chat's own work, or the
    # user's ask in the discussion of a card Atlas brought, is theirs. Atlas's own (`unasked`)
    # settles first and counts against their number; anything they didn't ask for writes to them
    # first, so its notice waits for their hours.
    started = execution_cards.origin(database, root[2]).origin if owner is not None else None
    unasked = started == "atlas_initiated"
    writes_first = (
        started is not None and started != "user_request" or _a_comeback(database, root[2])
    )
    if unasked and owner is not None and not may_ring(database, owner, now):
        # Past the day's limit: the card is on Home, arriving quietly.
        return
    # One notice for each card no Device has claimed yet: what it says is worked out again when
    # one claims it (`open_need`), so a newer need never hides an older one still open.
    pending = database.execute(
        "SELECT id FROM task_notifications WHERE task_id=? AND delivered=0 AND (lease_until<=? "
        "OR (unasked=1 AND device_id IS NULL)) "
        "ORDER BY created_at DESC LIMIT 1",
        (card_or_work, now),
    ).fetchone()
    if pending:
        database.execute(
            "UPDATE task_notifications SET kind=?,heading=? WHERE id=?",
            (need, said, pending[0]),
        )
        return
    # A card Atlas brought unasked settles a short while before it rings, so a second card
    # about the same thing can join it first; a Device claims it only after (`claim`'s lease).
    database.execute(
        "INSERT INTO task_notifications(id,task_id,session_id,kind,heading,created_at,unasked,"
        "writes_first,lease_until) VALUES(?,?,?,?,?,?,?,?,?)",
        (
            uuid.uuid4().hex,
            card_or_work,
            root[0],
            need,
            said,
            now,
            int(unasked),
            int(writes_first),
            now + settle_for() if unasked else 0,
        ),
    )


# How long a notice for a card Atlas brought unasked waits before a Device may show it.
SETTLE = 120.0


def settle_for() -> float:
    """`SETTLE`, read when a notice is made (tests set it to 0 for notices at once)."""
    return SETTLE


def may_ring(database: sqlite3.Connection, owner: str, now: float) -> bool:
    """Whether a card Atlas brought unasked may ring: under the day's limit, counted from midnight
    on the user's clock (the engine's until their time zone is saved) as the cards whose notice a
    Device showed or is still to show (one withdrawn before any Device showed it never rang, and a
    card rings once however often), or with a stated urgent reason; never one Atlas brought
    quietly."""
    if quiet_reason(database, owner):
        return False
    if urgent_reason(database, owner):
        return True
    from atlas import config

    zone = config.rep_timezone()
    local = datetime.fromtimestamp(now, zone)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    rung = database.execute(
        "SELECT count(DISTINCT task_id) FROM task_notifications WHERE unasked=1 "
        "AND created_at>=? AND (device_id IS NOT NULL OR delivered=0)",
        (start,),
    ).fetchone()[0]
    return rung < bringing.notifications_a_day()


def urgent(database: sqlite3.Connection, task_id: str, reason: str, now: float) -> None:
    """The card is urgent for a specific, unresolved reason, so it may ring past the limit."""
    _arrives(database, task_id, "urgent", reason, now)


def quiet(database: sqlite3.Connection, task_id: str, reason: str, now: float) -> None:
    """The card arrives quietly for Atlas's stated reason: on Needs you with no ring, counting
    nothing against the day's limit."""
    _arrives(database, task_id, "quiet", reason, now)


def not_quiet(database: sqlite3.Connection, task_id: str) -> None:
    """The card no longer arrives quietly: a card the floor keeps waits in its work, and rings
    under the day's number (an urgent reason still holds)."""
    database.execute("DELETE FROM card_quiet WHERE task_id=?", (task_id,))


def decide_again(database: sqlite3.Connection, task_id: str) -> None:
    """News joined the card and its work carries on: how the card arrived was Atlas's word for it
    as it was, so neither urgent nor quiet holds any more, and the run carrying it on rings under
    the day's number unless it says one again (live, a quiet card's later draft rang nothing after
    the user took back the lesson it was quiet for)."""
    for table in _TABLES.values():
        database.execute(f"DELETE FROM {table} WHERE task_id=?", (task_id,))


def urgent_reason(database: sqlite3.Connection, task_id: str) -> str | None:
    return _reason(database, task_id, "urgent")


def quiet_reason(database: sqlite3.Connection, task_id: str) -> str | None:
    """Why Atlas brought the card quietly, or None when it didn't."""
    return _reason(database, task_id, "quiet")


def _arrives(
    database: sqlite3.Connection, task_id: str, how: Arrives, reason: str, now: float
) -> None:
    with transaction(database):
        for other in (table for kind, table in _TABLES.items() if kind != how):
            database.execute(f"DELETE FROM {other} WHERE task_id=?", (task_id,))
        database.execute(
            f"INSERT INTO {_TABLES[how]}(task_id,reason,at) VALUES(?,?,?) "
            "ON CONFLICT(task_id) DO UPDATE SET reason=excluded.reason,at=excluded.at",
            (task_id, reason, now),
        )


def _reason(database: sqlite3.Connection, task_id: str, how: Arrives) -> str | None:
    row = database.execute(
        f"SELECT reason FROM {_TABLES[how]} WHERE task_id=?", (task_id,)
    ).fetchone()
    return str(row[0]) if row else None


def heading_of(database: sqlite3.Connection, task_id: str, need: Need) -> str:
    """The heading a notice for `task_id`'s work reads for `need`: a Connect card's "Connect
    HubSpot", an open question's words, else the card's heading (a chat's title or request)."""
    if need == "stuck" and (asked := _connect_asked(database, task_id)) is not None:
        said = "Connect " + connections.lost_apps(database, asked[1])
    else:
        root = database.execute(
            "WITH RECURSIVE up(id,parent_id) AS (SELECT id,parent_id FROM tasks WHERE id=? "
            "UNION ALL SELECT t.id,t.parent_id FROM tasks t JOIN up ON t.id=up.parent_id) "
            "SELECT t.instruction,s.title FROM up JOIN tasks t ON t.id=up.id "
            "LEFT JOIN sessions s ON s.id=t.session_id WHERE up.parent_id IS NULL",
            (task_id,),
        ).fetchone()
        owner = execution_cards.owning_card(database, task_id)
        card = execution_cards.find(database, owner) if owner else None
        asks = database.execute(
            "SELECT 1 FROM tasks WHERE id=? AND wait_reason='answer'", (task_id,)
        ).fetchone()
        said = (
            (need == "question" and asks and _question(database, task_id))
            or (card.title if card else None)
            or (root and (root[1] or root[0]))
            or ""
        )
    return _heading(said)


def _heading(said: str) -> str:
    return said if len(said) <= _HEADING_CHARS else said[: _HEADING_CHARS - 1] + "…"


# What a card needs first when it needs the rep for more than one thing.
_PRESSING: tuple[Need, ...] = ("stuck", "question", "approval")


def open_need(database: sqlite3.Connection, task_id: str) -> tuple[Need, str] | None:
    """What the work a notice is for (an Atlas card, or a chat's task) needs of the rep now, the
    most pressing first (a stuck card's fix, a question's answer, a yes), with the task that needs
    it; None once nothing does, so the notice is no longer shown."""
    card = execution_cards.destination(database, task_id)
    if (
        card is not None
        and database.execute("SELECT 1 FROM stuck_cards WHERE task_id=?", (card,)).fetchone()
    ):
        return ("stuck", card)
    family = (
        execution_cards.family(database, card)
        if card
        else [
            (str(row[0]), str(row[1]), row[2])
            for row in database.execute(
                "WITH RECURSIVE down(id) AS (SELECT ? UNION ALL SELECT t.id FROM tasks t "
                "JOIN down ON t.parent_id=down.id) SELECT t.id,t.status,t.wait_reason "
                "FROM tasks t WHERE t.id IN down ORDER BY t.updated_at,t.rowid",
                (task_id,),
            )
        ]
    )
    waiting = [(work, wait) for work, status, wait in reversed(family) if status == "waiting"]
    needs = {
        "stuck" if wait == "answer" and _connect_asked(database, work) else waits.need(wait): work
        for work, wait in reversed(waiting)
    }
    pending = database.execute(
        "SELECT r.task_id FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
        "WHERE a.status='pending' AND r.task_id IN (SELECT value FROM json_each(?)) "
        "ORDER BY a.created_at DESC LIMIT 1",
        (json.dumps([work for work, _, _ in family]),),
    ).fetchone()
    if pending and "approval" not in needs:
        needs["approval"] = str(pending[0])
    return next(((need, needs[need]) for need in _PRESSING if needs.get(need)), None)


def _connect_asked(database: sqlite3.Connection, task_id: str) -> tuple[str, str] | None:
    """The call id and connector of the Connect card the work asked for last, when it is the
    newest of the work's asks (a question asked after it is what the work waits on; an
    AskToConnect search asks nothing, `connect_search`)."""
    row = database.execute(
        f"SELECT name,call_id,arguments FROM task_steps WHERE task_id=? AND "
        f"{connect_search.ASKS_THE_USER} AND status='completed' ORDER BY rowid DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    if current_name(row[0]) != "AskToConnect":
        # A draft through an app that isn't connected put its Connect card up itself.
        made = database.execute(
            "SELECT connector FROM connect_cards WHERE tool_call_id=?", (row[1],)
        ).fetchone()
        return (str(row[1]), str(made[0])) if made else None
    try:
        connector: object = json.loads(row[2])["connector"]
    except (ValueError, KeyError, TypeError):
        return None
    return (str(row[1]), connector) if isinstance(connector, str) and connector else None


def _newest_ask(database: sqlite3.Connection, task_id: str) -> tuple[str, str] | None:
    """The newest question step the work completed: its call id and its arguments."""
    newest = question_steps.newest(database, task_id)
    return (newest[0], json.dumps(newest[1])) if newest else None


def _question(database: sqlite3.Connection, task_id: str) -> str | None:
    """The words of the newest question the work asked the rep, its first when it asked several."""
    row = _newest_ask(database, task_id)
    try:
        asked: object = json.loads(row[1])["questions"][0]["question"] if row else None
    except (ValueError, KeyError, IndexError, TypeError):
        return None
    return (asked.strip() or None) if isinstance(asked, str) else None


def card_posted(
    database: sqlite3.Connection,
    task_id: str,
    session_id: str,
    card_id: str,
    heading: str,
    now: float,
) -> None:
    """A notice of an approval card Atlas posted by itself in the chat `session_id` (an Atlas
    mailbox renewal quote), on that chat's `task_id`: it reads `heading` and opens the card, and
    is shown only while the card waits for the user's yes, and like any card Atlas brings by
    itself only in the hours the user lets it write first. What Atlas only says by itself in a
    chat (mailboxes slow to get ready, or ended) never notifies: only a card that needs the user
    does."""
    with transaction(database):
        database.execute(
            "INSERT INTO task_notifications(id,task_id,session_id,kind,heading,created_at,card_id,"
            "writes_first) VALUES(?,?,?,'approval',?,?,?,1)",
            (uuid.uuid4().hex, task_id, session_id, heading[:_HEADING_CHARS], now, card_id),
        )


def claim(
    database: sqlite3.Connection, device_id: str, viewing: str | None, now: float
) -> list[dict[str, object]]:
    """Lease up to 16 notices to the Device, each saying what its work needs now and the heading
    for that, with the task that needs it (`waiting`); one whose work no longer needs the rep is
    settled instead (`open_need`). Outside the hours the user lets Atlas write first, a notice
    Atlas raised without the user in the turn (`writes_first`) waits until they open
    (`config.may_write_first`)."""
    from atlas import config

    held = not config.may_write_first(now)
    with transaction(database):
        if viewing:
            database.execute(
                "UPDATE task_notifications SET delivered=1 WHERE session_id=? AND delivered=0",
                (viewing,),
            )
        rows = database.execute(
            "SELECT id,task_id,session_id,kind,heading,created_at,card_id FROM task_notifications"
            " WHERE delivered=0 AND lease_until<=? "
            "AND (unasked=0 OR settlement_checked=1 OR ?<=0) AND NOT (writes_first=1 AND ?) "
            "ORDER BY created_at,id",
            (now, settle_for(), held),
        ).fetchall()
        fields = ("id", "task_id", "session_id", "kind", "heading", "created_at")
        claimed: list[dict[str, object]] = []
        for row in rows:
            if len(claimed) == 16:
                break
            notice: dict[str, object] = dict(zip(fields, row[:6], strict=True))
            if row[3] == MESSAGE:
                # A Comeback's message: shown once, opening its chat.
                claimed.append(notice | {"waiting": row[1]})
                continue
            if row[6] is not None:
                # A card Atlas posted by itself: shown while it waits, opening it.
                if _waits(database, str(row[6])):
                    claimed.append(notice | {"waiting": row[1], "card_id": row[6]})
                else:
                    database.execute(
                        "UPDATE task_notifications SET delivered=1 WHERE id=?", (row[0],)
                    )
                continue
            if (needed := open_need(database, str(row[1]))) is None or (
                execution_cards.withdraw_if_moved_on(database, str(row[1]), now)
            ):
                database.execute("UPDATE task_notifications SET delivered=1 WHERE id=?", (row[0],))
                continue
            need, waiting = needed
            if need != row[3]:
                notice |= {"kind": need, "heading": heading_of(database, waiting, need)}
            elif need == "question":
                notice["heading"] = heading_of(database, waiting, need)
            claimed.append(notice | {"waiting": waiting})
        database.executemany(
            "UPDATE task_notifications SET device_id=?,lease_until=? WHERE id=?",
            [(device_id, now + 30, notice["id"]) for notice in claimed],
        )
    return claimed


def _waits(database: sqlite3.Connection, card_id: str) -> bool:
    """Whether the approval card still waits for the rep's yes."""
    return (
        database.execute(
            "SELECT 1 FROM approvals WHERE id=? AND status='pending'", (card_id,)
        ).fetchone()
        is not None
    )


def acknowledge(database: sqlite3.Connection, device: str, ids: list[str]) -> bool:
    with transaction(database):
        changed = 0
        for notice in ids:
            changed += database.execute(
                "UPDATE task_notifications SET delivered=1 WHERE id=? AND device_id=?",
                (notice, device),
            ).rowcount
    return changed == len(ids)


def _notice_key(database: sqlite3.Connection, task_id: str, key: str | None) -> str | None:
    """A wait's identity: each new question or newly prepared review card is told again."""
    if key == "approval":
        card = database.execute(
            "SELECT a.id FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
            "WHERE r.task_id=? AND a.status='pending' ORDER BY a.created_at DESC,a.rowid DESC",
            (task_id,),
        ).fetchone()
        return "approval:" + card[0] if card else key
    if key != "answer":
        return key
    question = _newest_ask(database, task_id)
    return "answer:" + question[0] if question else key
