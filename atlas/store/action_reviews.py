"""Bind review cards to the task and exact user directions that prepared them, and say which
cards a task's end waits on (docs/adr/2026-11-11-a-new-message-keeps-a-waiting-card.md)."""

import json
import sqlite3
from collections.abc import Collection
from typing import Literal, cast

from atlas.authority import AuthorityChanged
from atlas.card_kinds import AUTO_REVIEW_CARD, CardKind, facts, kinds_where
from atlas.store import (
    action_permissions,
    auto_review_blocks,
    campaign_cards,
    campaign_operations,
    checked_tries,
    notifications,
    review_sources,
    task_directions,
    tasks,
)
from atlas.store.approvals import proposed_by
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS
from atlas.tool_names import current_name, old_names

_CHAT_TURNS = frozenset({"chat", "compose"})
_IN_PLAY = APPROVALS.group("in_play")


def answers_in_chat(task: tasks.Task) -> bool:
    return task.parent_id is None and task.trigger in _CHAT_TURNS and task.toolset in _CHAT_TURNS


def bind(database: sqlite3.Connection, card_id: str, task: tasks.Task) -> None:
    root = tasks.root(database, task)
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO action_reviews VALUES (?,?,?)",
            (card_id, task.id, json.dumps(task_directions.rep_instructions(database, root))),
        )
        campaign_cards.bind(database, card_id, task.id)
        review_sources.bind(database, card_id, task.id)


def task_for(database: sqlite3.Connection, card_id: str) -> tasks.Task | None:
    row = database.execute(
        "SELECT task_id FROM action_reviews WHERE card_id=?", (card_id,)
    ).fetchone()
    return tasks.find(database, row[0]) if row else None


def keep_own_cards(database: sqlite3.Connection, task_id: str) -> None:
    """Keep a chat reply's own pending standalone cards approvable when the user presses Stop
    mid-reply (`session.interrupt`). Cards that carry the stopped run on or rely on a revoked cloud
    browser page stay excluded."""
    task = tasks.find(database, task_id)
    if task is None or not answers_in_chat(task):
        return
    rows = database.execute(
        "SELECT a.id,a.kind,a.payload FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
        "WHERE r.task_id=? AND a.status='pending'",
        (task.id,),
    ).fetchall()
    kept = [
        (str(card_id),)
        for card_id, kind, payload in rows
        if _can_keep_on_stop(database, cast(CardKind, kind), json.loads(payload))
    ]
    if not kept:
        return
    with transaction(database):
        database.executemany("INSERT OR IGNORE INTO kept_on_stop_cards VALUES (?)", kept)


def drop_kept(database: sqlite3.Connection, task_ids: Collection[str]) -> None:
    """Clear kept-on-stop marks for `task_ids` (explicit `task.stop` or card withdrawal)."""
    if not task_ids:
        return
    marks = ",".join("?" * len(task_ids))
    with transaction(database):
        database.execute(
            "DELETE FROM kept_on_stop_cards WHERE card_id IN "
            f"(SELECT card_id FROM action_reviews WHERE task_id IN ({marks}))",
            tuple(task_ids),
        )


def _can_keep_on_stop(database: sqlite3.Connection, kind: CardKind, payload: object) -> bool:
    if kind == "browser.send" or facts(kind).carries_on:
        return False
    if kind != AUTO_REVIEW_CARD or not isinstance(payload, dict):
        return True
    named = cast(dict[str, object], payload)
    holds = named.get("holds")
    if holds is None:
        return (
            named.get("tool") not in auto_review_blocks.RETRIED_IN_ITS_RUN
            and named.get(auto_review_blocks.RETRIED_IN_ITS_RUN_KEY) is not True
        )
    if not isinstance(holds, str):
        return False
    inner = database.execute(
        "SELECT kind,payload FROM approvals WHERE id=? AND status='pending'", (holds,)
    ).fetchone()
    return inner is not None and _can_keep_on_stop(
        database, cast(CardKind, inner[0]), json.loads(inner[1])
    )


def _kept_on_stop(
    database: sqlite3.Connection, card_id: str, task: tasks.Task, root: tasks.Task
) -> bool:
    return (
        task.id == root.id
        and answers_in_chat(task)
        and database.execute(
            "SELECT 1 FROM kept_on_stop_cards WHERE card_id=?", (card_id,)
        ).fetchone()
        is not None
    )


def check(database: sqlite3.Connection, card_id: str, *, now: float | None = None) -> None:
    """Rejects stopped or superseded work, or work whose directions were taken back, including
    between provider retries; directions given after the card don't reject it. A chat reply's own
    pending standalone card kept on mid-reply Stop (`keep_own_cards`) stays approvable unless the
    work is later superseded, its directions taken back, or stopped explicitly."""
    action_permissions.check_card(database, card_id)
    campaign_cards.check(database, card_id, now=now)
    review_sources.check(database, card_id)
    row = database.execute(
        "SELECT task_id,authority FROM action_reviews WHERE card_id=?", (card_id,)
    ).fetchone()
    if row is None:
        return
    task = tasks.find(database, row[0])
    if task is None:
        raise AuthorityChanged("The task that prepared this card no longer exists.")
    root = tasks.root(database, task)
    given: list[str] = json.loads(row[1])
    stopped = (
        task.stop_requested
        or root.stop_requested
        or task.status == "stopped"
        or root.status == "stopped"
    )
    if (
        (stopped and not _kept_on_stop(database, card_id, task, root))
        or task.superseded
        or root.superseded
        or task_directions.rep_instructions(database, root)[: len(given)] != given
    ):
        raise AuthorityChanged("This card's task was stopped or changed. Ask for a fresh card.")


def directed_since(database: sqlite3.Connection, card_id: str) -> bool:
    row = database.execute(
        "SELECT task_id,authority FROM action_reviews WHERE card_id=?", (card_id,)
    ).fetchone()
    task = tasks.find(database, row[0]) if row else None
    if row is None or task is None:
        return False
    root = tasks.root(database, task)
    return json.loads(row[1]) != task_directions.rep_instructions(database, root)


def waiting(
    database: sqlite3.Connection, task_id: str, *, kinds: Collection[CardKind] | None = None
) -> bool:
    if kinds is None:
        return bool(database.execute(f"SELECT {proposed_by('?')}", (task_id,)).fetchone()[0])
    return (
        database.execute(
            "SELECT 1 FROM action_reviews r JOIN approvals a ON a.id=r.card_id WHERE r.task_id=? "
            f"AND a.status IN ({','.join('?' * len(_IN_PLAY))}) "
            f"AND a.kind IN ({','.join('?' * len(kinds))}) LIMIT 1",
            (task_id, *_IN_PLAY, *kinds),
        ).fetchone()
        is not None
    )


def locks_turn(database: sqlite3.Connection, task_id: str, *, kinds: Collection[CardKind]) -> bool:
    """An allowed Auto Review control its run retries holds no lock while it waits for that run;
    sending actions and payments still do."""
    return (
        database.execute(
            "SELECT 1 FROM action_reviews r JOIN approvals a ON a.id=r.card_id WHERE r.task_id=? "
            f"AND a.status IN ({','.join('?' * len(_IN_PLAY))}) "
            f"AND a.kind IN ({','.join('?' * len(kinds))}) AND NOT EXISTS ("
            "SELECT 1 FROM auto_review_blocks b WHERE b.card_id=a.id "
            "AND a.kind='auto_review.action' AND json_extract(a.payload, '$.holds') IS NULL "
            "AND b.decision IN ('allowed_once','always_allowed') "
            f"AND {auto_review_blocks.retried_in_run_sql()}) LIMIT 1",
            (task_id, *_IN_PLAY, *kinds),
        ).fetchone()
        is not None
    )


def carries_on_waiting(database: sqlite3.Connection, task_id: str) -> bool:
    if waiting(database, task_id, kinds=kinds_where(lambda each: each.carries_on)):
        return True
    in_run = auto_review_blocks.RETRIED_IN_ITS_RUN
    key = auto_review_blocks.RETRIED_IN_ITS_RUN_KEY
    return (
        database.execute(
            "SELECT 1 FROM action_reviews r JOIN approvals a ON a.id=r.card_id WHERE r.task_id=? "
            f"AND a.status IN ({','.join('?' * len(_IN_PLAY))}) AND a.kind='auto_review.action' "
            f"AND (json_extract(a.payload, '$.tool') IN ({','.join('?' * len(in_run))}) "
            f"OR json_extract(a.payload, '$.{key}') = 1) LIMIT 1",
            (task_id, *_IN_PLAY, *sorted(in_run)),
        ).fetchone()
        is not None
    )


CARD_WORDING = frozenset({"heading", "quiet", "review_first"})
RETRY_WORDING = frozenset({"request_approval", "block_reason"})


def repeat(database: sqlite3.Connection, task: tasks.Task, name: str, args: str) -> str | None:
    """The status of the card an unchanged task already has for the same reviewed effect, which
    a new tool-call ID cannot replay; None when it has none. `args` are the call's own arguments;
    how the card is worded (`CARD_WORDING`), or a retry asking for approval (`RETRY_WORDING`),
    never makes it new. An allowed Auto Review card whose call the run is to make again
    (`auto_review_blocks.use_allowance`) is no repeat until that call used it, and a card asking
    to use an app on the user's Mac never is: its call runs once allowed. A step the task made
    before its tool was renamed holds the card under the tool's old name (`atlas.tool_names`)."""
    authority = task_directions.rep_instructions(database, tasks.root(database, task))
    now = current_name(name)
    named = (now, *old_names(now))
    rows = database.execute(
        "SELECT s.arguments,a.status,r.authority FROM action_reviews r "
        "JOIN approvals a ON a.id=r.card_id JOIN task_steps s "
        "ON s.task_id=r.task_id AND s.call_id=a.tool_call_id "
        f"WHERE r.task_id=? AND s.name IN ({','.join('?' * len(named))}) "
        "AND a.kind!='mac_app.use' "
        "AND NOT EXISTS (SELECT 1 FROM auto_review_blocks b "
        "WHERE b.card_id=a.id AND b.decision IN ('allowed_once','always_allowed') "
        f"AND b.allowance_used_at IS NULL AND {auto_review_blocks.retried_in_run_sql()})",
        (task.id, *named),
    )
    for arguments, status, directions in rows:
        if _effect(arguments) == _effect(args) and json.loads(directions) == authority:
            return str(status)
    return None


def _effect(arguments: str) -> object:
    parsed: object = json.loads(arguments)
    if not isinstance(parsed, dict):
        return parsed
    named = cast(dict[str, object], parsed)
    return {
        key: value
        for key, value in named.items()
        if key not in CARD_WORDING and key not in RETRY_WORDING
    }


def outcomes(database: sqlite3.Connection, task_id: str) -> list[dict[str, object]]:
    """Current recorded card decisions are evidence, never permission for another action."""
    rows = database.execute(
        "SELECT a.id,a.kind,a.payload,a.status,a.problem,a.result_id,a.outcome "
        "FROM action_reviews r JOIN approvals a ON a.id=r.card_id WHERE r.task_id=?",
        (task_id,),
    )
    return [
        {
            "id": row[0],
            "kind": row[1],
            "payload": json.loads(row[2]),
            "status": row[3],
            "problem": row[4],
            "result_id": row[5],
            "outcome": row[6],
        }
        for row in rows
    ]


def settle(database: sqlite3.Connection, card_id: str, *, now: float) -> None:
    """Resolves the durable wait once every card settles; an uncertain one asks the user, and a
    card Atlas is still checking on hasn't settled."""
    campaign_operations.settle_card(database, card_id, now=now)
    task = task_for(database, card_id)
    card = database.execute(
        "SELECT tool_call_id,status,problem FROM approvals WHERE id=?", (card_id,)
    ).fetchone()
    checked = checked_tries.checking(database, [card_id])
    if task and card and card[1] == "unknown" and card_id not in checked:
        asks = _waits_again(database, task)
        with transaction(database):
            database.execute(
                "UPDATE task_steps SET status='uncertain',output=? WHERE task_id=? AND call_id=?",
                (json.dumps({"error": card[2], "uncertain": True}), task.id, card[0]),
            )
            if asks:
                database.execute(
                    "UPDATE tasks SET wait_reason='reconciliation',status=CASE status WHEN "
                    "'completed' THEN 'waiting' ELSE status END WHERE id=? AND stop_requested=0",
                    (task.id,),
                )
                notifications.record(database, task.id, now)
    if task is None or task.status != "waiting" or task.wait_reason != "approval":
        return
    if waiting(database, task.id):
        return
    of_task = [
        str(row[0])
        for row in database.execute(
            "SELECT card_id FROM action_reviews WHERE task_id=?", (task.id,)
        ).fetchall()
    ]
    if checked_tries.checking(database, of_task):
        return
    unknown = database.execute(
        "SELECT 1 FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
        "WHERE r.task_id=? AND a.status='unknown' LIMIT 1",
        (task.id,),
    ).fetchone()
    with transaction(database):
        database.execute(
            "UPDATE tasks SET status=?,wait_reason=?,updated_at=? WHERE id=? "
            "AND status='waiting' AND wait_reason='approval' AND stop_requested=0",
            (
                "waiting" if unknown else "ready",
                "reconciliation" if unknown else None,
                now,
                task.id,
            ),
        )
        notifications.record(database, task.id, now)


def _waits_again(database: sqlite3.Connection, task: tasks.Task) -> bool:
    if task.status != "completed":
        return True
    current = tasks.current(database, task.session_id)
    return current is not None and current.id == task.id


def resolve(
    database: sqlite3.Connection,
    task_id: str,
    call_id: str,
    status: str,
    receipt: str,
    *,
    by: Literal["rep", "atlas"] = "rep",
) -> None:
    """Records the verified outcome of an uncertain action without re-executing it."""
    with transaction(database):
        database.execute(
            "UPDATE approvals SET status=?,problem=NULL,outcome=? WHERE status='unknown' "
            "AND tool_call_id=? AND id IN (SELECT card_id FROM action_reviews WHERE task_id=?)",
            (
                "sent" if status == "completed" else "failed",
                json.dumps(
                    {"said": ("User confirmed: " if by == "rep" else "Atlas checked: ") + receipt}
                ),
                call_id,
                task_id,
            ),
        )
