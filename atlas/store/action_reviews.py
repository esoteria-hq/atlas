"""Bind review cards to the task and exact user directions that prepared them, and say which
cards a task's end waits on (docs/adr/2026-11-11-a-new-message-keeps-a-waiting-card.md)."""

import json
import sqlite3
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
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
    permission_levels,
    review_sources,
    task_directions,
    tasks,
)
from atlas.store.approvals import Card, proposed_by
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


def tasks_for(database: sqlite3.Connection, card_ids: Sequence[str]) -> dict[str, tasks.Task]:
    """Batch version of `task_for` for `card_ids`."""
    unique = sorted(set(card_ids))
    if not unique:
        return {}
    cols = ",".join(f"t.{field}" for field in tasks.Task.__dataclass_fields__)
    found: dict[str, tasks.Task] = {}
    for start in range(0, len(unique), 500):
        chunk = unique[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for row in database.execute(
            f"SELECT r.card_id,{cols} FROM action_reviews r JOIN tasks t ON t.id=r.task_id "
            f"WHERE r.card_id IN ({marks})",
            chunk,
        ):
            found[str(row[0])] = tasks.Task(*row[1:])
    return found


def _batch_missing_origins(database: sqlite3.Connection, task_ids: list[str]) -> set[str]:
    missing: set[str] = set()
    for start in range(0, len(task_ids), 250):
        chunk = task_ids[start : start + 250]
        marks = ",".join("?" * len(chunk))
        for (orig,) in database.execute(
            "WITH RECURSIVE family(orig,id) AS ("
            f"SELECT id,id FROM tasks WHERE id IN ({marks}) "
            "UNION SELECT f.orig,t.parent_id FROM tasks t JOIN family f ON t.id=f.id "
            "WHERE t.parent_id IS NOT NULL "
            "UNION SELECT f.orig,t.id FROM tasks t JOIN family f ON t.parent_id=f.id "
            "UNION SELECT f.orig,e.execution_id FROM execution_followups e "
            "JOIN family f ON e.task_id=f.id "
            "UNION SELECT f.orig,e.task_id FROM execution_followups e "
            "JOIN family f ON e.execution_id=f.id) "
            "SELECT DISTINCT f.orig FROM family f LEFT JOIN execution_cards c ON c.task_id=f.id "
            "WHERE (c.origin_kind='event' OR EXISTS(SELECT 1 FROM routine_runs r "
            "WHERE r.task_id=f.id AND r.occurrence LIKE 'observation:%')) "
            "AND NOT EXISTS(SELECT 1 FROM task_source_origins o WHERE o.task_id IN "
            "(SELECT id FROM family f2 WHERE f2.orig=f.orig))",
            chunk,
        ):
            missing.add(str(orig))
    return missing


def _batch_roots(
    database: sqlite3.Connection, task_ids: list[str]
) -> tuple[dict[str, tasks.Task], dict[str, str]]:
    cols = ",".join(tasks.Task.__dataclass_fields__)
    root_ids: dict[str, str] = {}
    for start in range(0, len(task_ids), 500):
        chunk = task_ids[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for orig, root_id in database.execute(
            "WITH RECURSIVE up(orig,id,parent_id) AS ("
            f"SELECT id,id,parent_id FROM tasks WHERE id IN ({marks}) "
            "UNION ALL SELECT up.orig,t.id,t.parent_id FROM tasks t JOIN up ON t.id=up.parent_id) "
            "SELECT orig,id FROM up WHERE parent_id IS NULL",
            chunk,
        ):
            root_ids[str(orig)] = str(root_id)
    needed = sorted(set(task_ids) | set(root_ids.values()))
    loaded: dict[str, tasks.Task] = {}
    for start in range(0, len(needed), 500):
        chunk = needed[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for row in database.execute(f"SELECT {cols} FROM tasks WHERE id IN ({marks})", chunk):
            task = tasks.Task(*row)
            loaded[task.id] = task
    return loaded, root_ids


def _batch_directions(
    database: sqlite3.Connection, root_tasks: list[tasks.Task]
) -> dict[str, list[str]]:
    auth: dict[str, list[str]] = {}
    root_ids = sorted({t.id for t in root_tasks})
    for start in range(0, len(root_ids), 500):
        chunk = root_ids[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for tid, instruction in database.execute(
            "SELECT task_id,instruction FROM task_authority "
            f"WHERE task_id IN ({marks}) ORDER BY id",
            chunk,
        ):
            auth.setdefault(str(tid), []).append(str(instruction))
    missing = [t for t in root_tasks if t.id not in auth]
    from_atlas: set[int] = set()
    msg_ids = sorted({t.message_id for t in missing})
    for start in range(0, len(msg_ids), 500):
        chunk = msg_ids[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for (mid,) in database.execute(
            f"SELECT id FROM messages WHERE id IN ({marks}) "
            "AND json_extract(display_metadata,'$.from_atlas')",
            chunk,
        ):
            from_atlas.add(int(mid))
    for t in missing:
        auth[t.id] = [] if t.message_id in from_atlas else [t.instruction]
    return auth


@dataclass(frozen=True)
class _ProblemBatch:
    now: float | None
    connected_ids: set[str] | None
    permission_of: Callable[[str, str], permission_levels.ActionPermission] | None
    in_campaign: set[str]
    invalidated_guards: set[str]
    reviews: dict[str, tuple[str, str]]
    missing_origins: set[str]
    loaded_tasks: dict[str, tasks.Task]
    root_ids: dict[str, str]
    directions: dict[str, list[str]]
    kept_on_stop: set[str]


def _check_access_and_sources(
    database: sqlite3.Connection, card: Card, batch: _ProblemBatch
) -> str | None:
    if batch.connected_ids is not None and batch.permission_of is not None:
        if card.connection_id is not None and card.connection_id in batch.connected_ids:
            action = action_permissions.action_of(card)
            if action is not None and not batch.permission_of(card.connection_id, action).enabled:
                try:
                    action_permissions.check_card(database, card.id)
                except AuthorityChanged as error:
                    return str(error)
    else:
        try:
            action_permissions.check_card(database, card.id)
        except AuthorityChanged as error:
            return str(error)
    if card.id in batch.in_campaign:
        try:
            campaign_cards.check(database, card.id, now=batch.now)
        except AuthorityChanged as error:
            return str(error)
    review = batch.reviews.get(card.id)
    if review is not None and review[0] in batch.missing_origins:
        return (
            "The originating source identity is no longer retained. Start a new request naming "
            "the current source so Atlas can recheck it and prepare a fresh action."
        )
    if card.id in batch.invalidated_guards:
        return (
            "The source changed after this action was prepared. Dismiss this draft so Atlas "
            "can recheck the current source and prepare a fresh one."
        )
    return None


def _check_review_task(card: Card, batch: _ProblemBatch) -> str | None:
    review = batch.reviews.get(card.id)
    if review is None:
        return None
    task_id, authority = review
    task = batch.loaded_tasks.get(task_id)
    if task is None:
        return "The task that prepared this card no longer exists."
    root = batch.loaded_tasks[batch.root_ids[task_id]]
    given: list[str] = json.loads(authority)
    stopped = (
        task.stop_requested
        or root.stop_requested
        or task.status == "stopped"
        or root.status == "stopped"
    )
    kept = task.id == root.id and answers_in_chat(task) and card.id in batch.kept_on_stop
    if (
        (stopped and not kept)
        or task.superseded
        or root.superseded
        or batch.directions.get(root.id, [])[: len(given)] != given
    ):
        return "This card's task was stopped or changed. Ask for a fresh card."
    return None


def problems_for(
    database: sqlite3.Connection,
    cards: Sequence[Card],
    *,
    now: float | None = None,
    connected_ids: set[str] | None = None,
    permission_of: Callable[[str, str], permission_levels.ActionPermission] | None = None,
) -> dict[str, str]:
    """Batch version of `check`: maps each card_id that fails `check` to its AuthorityChanged
    message."""
    if not cards:
        return {}
    card_ids = [card.id for card in cards]
    in_campaign: set[str] = set()
    invalidated_guards: set[str] = set()
    reviews: dict[str, tuple[str, str]] = {}
    for start in range(0, len(card_ids), 500):
        chunk = card_ids[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for (cid,) in database.execute(
            f"SELECT card_id FROM campaign_operation_cards WHERE card_id IN ({marks})", chunk
        ):
            in_campaign.add(str(cid))
        for (cid,) in database.execute(
            f"SELECT card_id FROM review_source_guards WHERE card_id IN ({marks}) "
            "AND invalidated=1",
            chunk,
        ):
            invalidated_guards.add(str(cid))
        for cid, tid, authority in database.execute(
            f"SELECT card_id,task_id,authority FROM action_reviews WHERE card_id IN ({marks})",
            chunk,
        ):
            reviews[str(cid)] = (str(tid), str(authority))
    review_tids = sorted({tid for tid, _ in reviews.values()})
    missing_origins: set[str] = (
        _batch_missing_origins(database, review_tids) if review_tids else set()
    )
    loaded_tasks, root_ids = _batch_roots(database, review_tids) if review_tids else ({}, {})
    unique_roots = list({loaded_tasks[rid] for rid in root_ids.values() if rid in loaded_tasks})
    directions = _batch_directions(database, unique_roots) if unique_roots else {}
    stopped_cards = [
        cid
        for cid, (tid, _) in reviews.items()
        if (task := loaded_tasks.get(tid)) is not None
        and (root := loaded_tasks.get(root_ids.get(tid, ""))) is not None
        and (
            task.stop_requested
            or root.stop_requested
            or task.status == "stopped"
            or root.status == "stopped"
        )
    ]
    kept_on_stop: set[str] = set()
    for start in range(0, len(stopped_cards), 500):
        chunk = stopped_cards[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for (cid,) in database.execute(
            f"SELECT card_id FROM kept_on_stop_cards WHERE card_id IN ({marks})", chunk
        ):
            kept_on_stop.add(str(cid))
    batch = _ProblemBatch(
        now=now,
        connected_ids=connected_ids,
        permission_of=permission_of,
        in_campaign=in_campaign,
        invalidated_guards=invalidated_guards,
        reviews=reviews,
        missing_origins=missing_origins,
        loaded_tasks=loaded_tasks,
        root_ids=root_ids,
        directions=directions,
        kept_on_stop=kept_on_stop,
    )
    problems: dict[str, str] = {}
    for card in cards:
        problem = _check_access_and_sources(database, card, batch) or _check_review_task(
            card, batch
        )
        if problem is not None:
            problems[card.id] = problem
    return problems


def keep_own_cards(
    database: sqlite3.Connection, task_id: str, *, but: Collection[str] = ()
) -> None:
    """Keep a chat reply's own pending standalone cards approvable when the user presses Stop
    mid-reply (`session.interrupt`), except those in `but`. Cards that carry the stopped run on or
    rely on a revoked cloud browser page stay excluded."""
    task = tasks.find(database, task_id)
    if task is None or not answers_in_chat(task):
        return
    # A named click resumes this Compose press for verification (carries_on_waiting).
    # It belongs to the stopped press even if its tool step hasn't finished recording yet.
    rows = database.execute(
        "SELECT a.id,a.kind,a.payload FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
        "WHERE r.task_id=? AND a.status='pending' "
        "AND NOT (?='compose' AND a.kind='auto_review.action' "
        "AND a.tool_call_id GLOB 'named_control_*')",
        (task.id, task.trigger),
    ).fetchall()
    kept = [
        (str(card_id),)
        for card_id, kind, payload in rows
        if card_id not in but
        and _can_keep_on_stop(database, cast(CardKind, kind), json.loads(payload))
    ]
    if not kept:
        return
    with transaction(database):
        database.executemany("INSERT OR IGNORE INTO kept_on_stop_cards VALUES (?)", kept)


def drop_kept(database: sqlite3.Connection, task_ids: Collection[str]) -> None:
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
    # A direct Compose click is executed by its card. Resume only to observe its result.
    if database.execute(
        "SELECT 1 FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
        "JOIN tasks t ON t.id=r.task_id JOIN task_steps s ON s.task_id=t.id "
        "AND s.call_id=a.tool_call_id WHERE t.id=? AND t.trigger='compose' "
        "AND a.kind='auto_review.action' AND s.name='ClickInComputerApp' "
        "AND s.call_id GLOB 'named_control_*' "
        f"AND a.status IN ({','.join('?' * len(_IN_PLAY))}) LIMIT 1",
        (task_id, *_IN_PLAY),
    ).fetchone():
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
        "AND a.kind NOT IN ('mac_app.use', 'screen_control.lease') "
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
