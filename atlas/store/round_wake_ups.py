"""The Wake-ups the hourly round starts for the Open items it finds needing work now, and the
hourly tidy-up for a card it finds out of date."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store import open_items, rounds, sessions, tasks, waits
from atlas.store.lifecycles import TASKS
from atlas.store.observations import Observation
from atlas.work_areas import WorkArea

SOURCE = "atlas.round"
WHY_CHARS = 1000
TIDY_UP_SURFACE = "tidy_up"

type Origin = Literal["round", "tidy_up"]


@dataclass(frozen=True)
class Starter:
    task_id: str
    origin: Origin


def starter(database: sqlite3.Connection, task: tasks.Task | None) -> Starter | None:
    """The hourly round a run is, or is a Subagent of, or the hourly tidy-up; None for any other
    work, the settle and the one-time cleanup among them though they share the tidy-up's tools."""
    found = rounds.of_run(database, task)
    if found is not None and found.task_id is not None:
        return Starter(found.task_id, "round")
    root = tasks.root(database, task) if task else None
    session = sessions.find_session(database, root.session_id) if root else None
    if root is not None and session is not None and session.surface == TIDY_UP_SURFACE:
        return Starter(root.id, "tidy_up")
    return None


@dataclass(frozen=True)
class Source:
    record: str
    connection_id: str = ""
    product: str = ""


def observation(
    item: open_items.Item,
    why: str,
    sources: list[Source],
    by: Starter,
    now: float,
    *,
    card: str | None = None,
    area: WorkArea | None = None,
) -> Observation:
    """The finding as the observation its Wake-up is admitted under, versioned by the run and the
    item, so a round or a tidy-up starts one Wake-up an item; `area` when an area's Tune check
    found it."""
    connection_id, thread = thread_of(item, sources)
    return Observation(
        SOURCE,
        connection_id,
        thread,
        f"{by.task_id}:{item.id}",
        now,
        {
            "item": item.id,
            "item_text": item.text,
            "why": why[:WHY_CHARS],
            "sources": [
                {
                    "connection_id": each.connection_id,
                    "product": each.product,
                    "record": each.record,
                }
                for each in sources
            ],
            **({"card": card} if card else {}),
            **({"area": area} if area else {}),
        },
        by.origin,
    )


def thread_of(item: open_items.Item, sources: list[Source]) -> tuple[str, str]:
    """The connection and thread a round's Wake-up is on: the item's own source reference on the
    first named source's connection, else the first named source, else the item's first source
    reference, else the item itself."""
    refs = [
        (str(ref.get("connection_id", "")), str(ref.get("resource", "")))
        for ref in cast(list[dict[str, object]], json.loads(item.sources_json or "[]"))
    ]
    refs = [(connection, resource) for connection, resource in refs if connection and resource]
    if sources:
        first = sources[0]
        on_it = [ref for ref in refs if ref[0] == first.connection_id]
        return on_it[0] if on_it else (first.connection_id, first.record)
    return refs[0] if refs else ("", f"open-item:{item.id}")


def started_this_round(database: sqlite3.Connection, round_task: str, item_id: str) -> bool:
    return (
        database.execute(
            "SELECT 1 FROM proactive_observations WHERE source=? AND version=? LIMIT 1",
            (SOURCE, f"{round_task}:{item_id}"),
        ).fetchone()
        is not None
    )


def work_on(
    database: sqlite3.Connection, item_id: str, *, redoing: str | None = None
) -> str | None:
    """The work on the item a round or tidy-up may start no Wake-up beside, by task id; None for
    none. Work whose card belongs to the item refuses only while it waits on the user or a limit,
    but for the card a tidy-up redoes (`redoing`); a Wake-up woken on a guessed item refuses while
    unfinished."""
    for task_id, status, wait, owned in database.execute(
        "SELECT t.id,t.status,t.wait_reason,? IN (c.open_item_id,k.item_id) FROM tasks t "
        "LEFT JOIN execution_cards c ON c.task_id=t.id "
        "LEFT JOIN open_item_checks k ON k.routine_id=c.routine_id "
        "LEFT JOIN proactive_observations o ON o.task_id=t.id "
        "LEFT JOIN ambient_decisions d ON d.observation_id=o.id "
        f"WHERE t.parent_id IS NULL AND t.status IN {TASKS.sql('unfinished')} "
        "AND ? IN (c.open_item_id,k.item_id,d.item_id)",
        (item_id, item_id),
    ).fetchall():
        at_work = status in TASKS.group("going") or wait in waits.ON_ITS_WAY
        if (task_id == redoing and status == "waiting") or (owned and at_work):
            continue
        return str(task_id)
    return None


def items_started_by(database: sqlite3.Connection, round_task: str) -> list[str]:
    """The Open items the round started a Wake-up for, in the order it did."""
    prefix = f"{round_task}:"
    return [
        str(row[0])
        for row in database.execute(
            "SELECT json_extract(context_json,'$.item') FROM proactive_observations "
            "WHERE source=? AND substr(version,1,?)=? ORDER BY received_at,rowid",
            (SOURCE, len(prefix), prefix),
        )
    ]


@dataclass(frozen=True)
class Started:
    """`task_id` None if it never started, with `not_started` saying why; `changed_at` None without
    a task; `carded` when its card reached the user; `by` the tidy-up for one started to redo a
    card."""

    item_id: str
    why: str
    at: float
    task_id: str | None
    status: str | None
    wait_reason: str | None
    result: str
    carded: bool
    not_started: str | None
    changed_at: float | None
    by: Origin = "round"


def started_since(database: sqlite3.Connection, moment: float) -> list[Started]:
    """Every Wake-up a round or the tidy-up started at or after `moment`, and every one started
    before whose task ended or changed at or after it; the latest started or changed first."""
    return [
        Started(
            str(item),
            str(why or ""),
            at,
            task,
            status,
            wait,
            result,
            bool(carded),
            waiting,
            changed,
            "tidy_up" if by == "tidy_up" else "round",
        )
        for item, why, at, task, status, wait, result, carded, waiting, changed, by in (
            database.execute(
                "SELECT json_extract(o.context_json,'$.item'),json_extract(o.context_json,'$.why'),"
                "o.received_at,o.task_id,t.status,t.wait_reason,COALESCE(t.result,''),"
                "COALESCE(c.visible,0),COALESCE(o.closed_reason,o.waiting_reason,"
                "(SELECT why FROM task_fences f WHERE f.task_id=o.task_id)),t.updated_at,"
                "o.origin_kind "
                "FROM proactive_observations o "
                "LEFT JOIN tasks t ON t.id=o.task_id "
                "LEFT JOIN execution_cards c ON c.task_id=o.task_id "
                "WHERE o.source=? AND (o.received_at>=? OR t.updated_at>=?) "
                "ORDER BY MAX(o.received_at,COALESCE(t.updated_at,0)) DESC,o.rowid DESC",
                (SOURCE, moment, moment),
            )
        )
    ]


def followed(database: sqlite3.Connection, found: Observation) -> bool:
    """Whether the item a round's Wake-up is for is still open and followed, as it must be when the
    Wake-up starts."""
    return no_longer_followed(database, found) is None


def no_longer_followed(database: sqlite3.Connection, found: Observation) -> str | None:
    """Why the item a round's Wake-up is for gives it nothing to do now, in the words the next
    round reads; None while it is open and followed."""
    item = open_items.get(database, str(found.context.get("item", "")))
    if item is None or item.status != "open":
        return "its Open item was closed"
    if item.monitoring != "active":
        return f"its Open item's tracking was {item.monitoring}"
    return None
