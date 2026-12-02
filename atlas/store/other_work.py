"""What Atlas's other work did since a moment, for the next round to build on: the Wake-ups and
Open item checks that started, ended or changed since, the Open item changes made since with who
made them, and Atlas's cards in front of the user, set aside or dismissed, each newest first."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store import card_liveness, round_wake_ups


@dataclass(frozen=True)
class Run:
    """A Wake-up or an Open item check: its card's heading, where it stands and since when, what
    it ended with and the Open item it belongs to."""

    task_id: str
    kind: Literal["wake_up", "check"]
    title: str
    status: str
    result: str
    item_id: str | None
    started_at: float
    changed_at: float


def runs_since(database: sqlite3.Connection, moment: float) -> list[Run]:
    """Every Wake-up and Open item check that started at or after `moment`, and every one started
    before that ended or changed at or after it, so one still at work at one round has its ending
    told to a later one; the latest started or changed first. Those a round started are left out:
    the round's own list says them (`round_wake_ups.started_since`)."""
    return [
        Run(row[0], "wake_up" if row[1] == "event" else "check", *row[2:])
        for row in database.execute(
            "SELECT t.id,CASE WHEN c.origin_kind='check' THEN 'check' ELSE t.trigger END,"
            "COALESCE(c.title,t.instruction),t.status,t.result,"
            "COALESCE(c.open_item_id,k.item_id),t.created_at,t.updated_at FROM tasks t "
            "LEFT JOIN execution_cards c ON c.task_id=t.id "
            "LEFT JOIN open_item_checks k ON k.routine_id=c.routine_id "
            "WHERE t.parent_id IS NULL AND (t.created_at>=? OR t.updated_at>=?) "
            "AND (t.trigger='event' OR k.item_id IS NOT NULL) "
            "AND NOT EXISTS(SELECT 1 FROM proactive_observations o WHERE o.task_id=t.id "
            "AND o.source=?) "
            "ORDER BY MAX(t.created_at,t.updated_at) DESC,t.id DESC",
            (moment, moment, round_wake_ups.SOURCE),
        )
    ]


@dataclass(frozen=True)
class Change:
    """One revision of an Open item: the evidence given for it, the item as it then stood, and
    the task whose work made it (None for the rep's own edit)."""

    item_id: str
    revision: int
    at: float
    evidence: str
    snapshot: dict[str, object]
    task_id: str | None


def changes_since(database: sqlite3.Connection, moment: float) -> list[Change]:
    """Every Open item revision made at or after `moment`."""
    return [
        Change(row[0], row[1], row[2], row[3], json.loads(row[4]), row[5] or None)
        for row in database.execute(
            "SELECT item_id,revision,at,evidence,snapshot_json,task_id FROM open_item_history "
            "WHERE at>=? ORDER BY at DESC,item_id,revision DESC",
            (moment,),
        )
    ]


@dataclass(frozen=True)
class Card:
    """An Atlas card and where it stands with the rep: in front of them, set aside until a
    morning, dismissed by them, or withdrawn by Atlas with its reason."""

    task_id: str
    title: str
    item_id: str | None
    state: Literal["live", "set_aside", "dismissed", "withdrawn"]
    at: float
    until_at: float | None
    withdrawn_reason: str | None


def recent_cards(database: sqlite3.Connection, moment: float) -> list[Card]:
    """Atlas's cards shown at or after `moment` and still in front of the rep, every card set
    aside now, and those dismissed or withdrawn at or after `moment`."""
    cards: list[Card] = []
    standing = card_liveness.STANDING
    for row in database.execute(
        "SELECT c.task_id,c.title,c.open_item_id,COALESCE(c.shown_at,c.scheduled_at),"
        f"a.until_at,{standing},d.dismissed_at,d.withdrawn_reason "
        f"FROM execution_cards c {card_liveness.JOIN} "
        "LEFT JOIN card_dismissals d ON d.card='atlas' AND d.card_id=c.task_id "
        f"WHERE ({standing}='dismissed' AND d.dismissed_at>=?) OR {standing}='set_aside' "
        f"OR ({standing}='shown' AND COALESCE(c.shown_at,c.scheduled_at)>=?)",
        (moment, moment),
    ):
        task_id, title, item_id, shown_at, until_at, stood, dismissed_at, reason = row
        if stood == "dismissed":
            state = "withdrawn" if reason else "dismissed"
            cards.append(Card(task_id, title, item_id, state, dismissed_at, None, reason))
        elif stood == "set_aside":
            cards.append(Card(task_id, title, item_id, "set_aside", shown_at, until_at, None))
        else:
            cards.append(Card(task_id, title, item_id, "live", shown_at, None, None))
    return sorted(cards, key=lambda card: (-card.at, card.task_id))


type Kind = Literal["chat", "compose", "wake_up", "check", "routine", "round"]


def made_by(database: sqlite3.Connection, task_id: str) -> tuple[Kind, str] | None:
    """What kind of work the task is, by the root task it was delegated under, with that root's
    id; None when no such task is kept."""
    row = database.execute(
        "WITH RECURSIVE up(id,parent_id,trigger) AS (SELECT id,parent_id,trigger FROM tasks "
        "WHERE id=? UNION ALL SELECT t.id,t.parent_id,t.trigger FROM tasks t JOIN up "
        "ON t.id=up.parent_id) SELECT up.id,up.trigger,EXISTS(SELECT 1 FROM execution_cards c "
        "JOIN open_item_checks k ON k.routine_id=c.routine_id WHERE c.task_id=up.id) "
        "FROM up WHERE up.parent_id IS NULL",
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    root, trigger, check = row
    if trigger == "job":
        return ("check" if check else "routine"), root
    return ("wake_up" if trigger == "event" else trigger), root
