"""Batched reads and lightweight projections for execution card lists and approval card owners."""

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from atlas import config
from atlas.api import card_ends, task_views
from atlas.api.contracts.approval_actions import AppItem
from atlas.api.contracts.approvals import CardAbout, CardEnd
from atlas.api.contracts.executions import ExecutionListParams
from atlas.api.contracts.stored_sessions import HistoryMessage
from atlas.store import (
    card_estimates,
    card_expiry,
    card_moments,
    card_urgency,
    card_worth,
    chat_areas,
    connections,
    execution_attention,
    execution_cards,
    financial_accounting,
    published_files,
    sessions,
    stuck_cards,
    tasks,
    waits,
    working_day,
)
from atlas.store import (
    primary_deliveries as primary_deliveries_store,
)
from atlas.store import (
    secure_forms as secure_forms_store,
)
from atlas.store.display_metadata import DisplayMetadata, display_of
from atlas.store.question_steps import Question
from atlas.tool_names import current_name
from atlas.tools.info_cards import SHOW_INFO_CARDS
from atlas.tools.registry import (
    BROWSER_ASK_USER,
    SEND_TO_USER,
    JsonObject,
    SentMessage,
    as_sent,
    concrete_call,
    parse_arguments,
    read_sent,
)
from atlas.work_areas import WorkArea

_EXPIRY_KINDS = {"question": "question", "approval": "ready to approve", "stuck": "stuck"}


@dataclass(frozen=True)
class Reads:
    tasks_by_id: dict[str, tasks.Task]
    root_of: dict[str, str]
    by_root: dict[str, list[tasks.Task]]
    followups: dict[str, list[tasks.Task]]
    followup_parent: dict[str, str]
    stuck: dict[str, stuck_cards.Stuck]
    reviews_by_task: dict[str, list[tuple[float, int, str, str]]]
    approval_aside: set[str]
    moments: dict[str, float]
    seen_at: dict[str, float]
    answers: list[tuple[Any, ...]]
    files: list[published_files.PublishedFile]
    holds: dict[str, tuple[str | None, ...]]
    connections_by_id: dict[str, connections.Connection]
    reconnecting: dict[str, connections.Connection]
    in_play: dict[str, financial_accounting.InPlay]


@dataclass(frozen=True)
class Work:
    task: tasks.Task
    followups: list[tasks.Task]
    family: set[str]
    stuck: stuck_cards.Stuck | None
    review_ids: list[str]
    needs_you: bool


@dataclass(frozen=True)
class ViewBatch:
    attentions: dict[str, execution_attention.Attention]
    estimates: dict[str, card_estimates.Estimate]
    status_ids: set[str]
    own_work_ids: set[str]
    urgent_ids: set[str]
    items: dict[str, tuple[str, str, float | None]]
    forms_by_task: dict[str, list[tuple[int, secure_forms_store.SecureForm]]]
    review_worths: dict[str, Any]
    brief_meetings: set[str]
    app_items_by_card: dict[str, AppItem]
    abouts: dict[str, CardAbout]
    ends: dict[str, CardEnd | None]
    answer_file_keys: set[tuple[str, str]]
    areas: dict[str, WorkArea]
    todo_tasks: set[str]
    campaign_tasks: set[str]
    takeover_tasks: set[str]
    session_sources: dict[str, sessions.Source]
    discussions: dict[str, tuple[list[HistoryMessage], int]] | None
    listed_params: ExecutionListParams | None
    primary_deliveries: dict[str, primary_deliveries_store.PrimaryDelivery]


def _root_id(task: tasks.Task, by_id: dict[str, tasks.Task], cache: dict[str, str]) -> str:
    if task.id in cache:
        return cache[task.id]
    trail: list[str] = []
    current = task
    while current.parent_id:
        if current.id in cache:
            top = cache[current.id]
            for tid in trail:
                cache[tid] = top
            return top
        trail.append(current.id)
        parent = by_id.get(current.parent_id)
        assert parent is not None
        current = parent
    top = current.id
    cache[top] = top
    for tid in trail:
        cache[tid] = top
    return top


def load_reads(database: sqlite3.Connection) -> Reads:
    """Snapshot all profile-wide tables needed to inspect execution cards in O(1) queries."""
    from atlas.api.connection_holds import holds_by_connection

    all_tasks = tasks.list_tasks(database)
    tasks_by_id = {task.id: task for task in all_tasks}
    root_of: dict[str, str] = {}
    by_root: dict[str, list[tasks.Task]] = {}
    for task in all_tasks:
        by_root.setdefault(_root_id(task, tasks_by_id, root_of), []).append(task)
    followups: dict[str, list[tasks.Task]] = {}
    followup_parent: dict[str, str] = {}
    for execution_id, task_id in database.execute(
        "SELECT execution_id, task_id FROM execution_followups ORDER BY rowid"
    ):
        followup_parent[str(task_id)] = str(execution_id)
        if (found := tasks_by_id.get(str(task_id))) is not None:
            followups.setdefault(str(execution_id), []).append(found)
    stuck = {
        str(r[0]): stuck_cards.Stuck(r[1], r[2], r[3], bool(r[4]))
        for r in database.execute("SELECT task_id,reason,fix,connector,said FROM stuck_cards")
    }
    approval_aside = {str(r[0]) for r in database.execute("SELECT card_id FROM approval_attention")}
    moments = {
        str(r[0]): float(r[1])
        for r in database.execute("SELECT task_id, useful_until FROM card_useful_until")
    }
    seen_at = {
        str(r[0]): float(r[1])
        for r in database.execute("SELECT card_id, seen_at FROM card_seen WHERE card='atlas'")
    }
    conns = connections.list_connections(database)
    return Reads(
        tasks_by_id,
        root_of,
        by_root,
        followups,
        followup_parent,
        stuck,
        execution_cards.reviews_by_task(database),
        approval_aside,
        moments,
        seen_at,
        database.execute("SELECT * FROM execution_answers ORDER BY answered_at").fetchall(),
        published_files.list_files(database),
        holds_by_connection(database) if stuck else {},
        {account.id: account for account in conns},
        {account.id: account for account in conns if account.state == "needs_reconnect"},
        financial_accounting.in_play(database),
    )


def work_for(card: execution_cards.Card, reads: Reads) -> Work:
    """Compute a card's task family, review ids and `needs_you` purely from `reads`."""
    task = reads.tasks_by_id[card.task_id]
    followups = reads.followups.get(task.id, [])
    members = [
        each
        for root in dict.fromkeys([task.id, *(f.id for f in followups)])
        for each in reads.by_root.get(root, [])
    ]
    family = {each.id for each in members}
    stuck = reads.stuck.get(card.task_id)
    review_rows = sorted(
        (row for tid in family for row in reads.reviews_by_task.get(tid, ())),
        key=lambda row: (row[0], row[1]),
    )
    review_ids = [row[2] for row in review_rows]
    waiting = any(row[3] == "pending" and row[2] not in reads.approval_aside for row in review_rows)
    needs_you = (
        stuck is not None
        or waiting
        or any(
            t.id in family
            and not t.superseded
            and t.status == "waiting"
            and waits.meaning(t.wait_reason) in {"question", "stuck", None}
            for t in members
        )
    )
    return Work(task, followups, family, stuck, review_ids, needs_you)


def _chunks(values: Sequence[str], size: int = 500) -> list[tuple[list[str], str]]:
    unique = sorted(set(values))
    return [
        (chunk, ",".join("?" * len(chunk)))
        for start in range(0, len(unique), size)
        if (chunk := unique[start : start + size])
    ]


def _batch_app_items(database: sqlite3.Connection, task_ids: Sequence[str]) -> dict[str, AppItem]:
    """Batch version of `app_items.of_card` for execution card `task_ids`."""
    found: dict[str, AppItem] = {}
    for chunk, marks in _chunks(task_ids):
        for row in database.execute(
            "SELECT c.task_id,i.app,i.title,i.state,i.people_json,i.link,i.ref "
            "FROM execution_cards c JOIN app_items i ON i.observation_id=c.origin_id "
            f"WHERE c.task_id IN ({marks}) AND c.origin_kind IN ('event','connection') "
            "UNION ALL SELECT r.task_id,i.app,i.title,i.state,i.people_json,i.link,i.ref "
            "FROM routine_runs r JOIN app_items i ON i.observation_id=substr(r.occurrence,13) "
            f"WHERE r.task_id IN ({marks}) AND r.occurrence LIKE 'observation:%'",
            (*chunk, *chunk),
        ):
            found.setdefault(
                str(row[0]),
                AppItem(
                    app=row[1],
                    title=row[2],
                    state=row[3],
                    people=list(json.loads(row[4])),
                    link=row[5],
                    ref=row[6],
                ),
            )
    return found


def batch_abouts(
    database: sqlite3.Connection,
    cards: Sequence[execution_cards.Card],
    connections_by_id: Mapping[str, connections.Connection],
    *,
    app_items_by_card: Mapping[str, AppItem] | None = None,
) -> dict[str, CardAbout]:
    """Batch version of `card_about.about` for execution cards."""
    if not cards:
        return {}
    by_card = (
        app_items_by_card
        if app_items_by_card is not None
        else _batch_app_items(database, [c.task_id for c in cards])
    )
    routine_names: dict[str, str] = {}
    for chunk, marks in _chunks(
        [c.routine_id for c in cards if c.origin_kind == "routine" and c.routine_id]
    ):
        for rid, name in database.execute(
            f"SELECT id,name FROM routines WHERE id IN ({marks})", chunk
        ):
            routine_names[str(rid)] = str(name)
    meeting_titles: dict[str, str] = {}
    for chunk, marks in _chunks(
        [
            c.origin_id
            for c in cards
            if c.task_id not in by_card and c.origin_kind == "event" and c.origin_id
        ]
    ):
        for oid, ctx_json in database.execute(
            f"SELECT id,context_json FROM proactive_observations "
            f"WHERE id IN ({marks}) AND source='atlas.meeting'",
            chunk,
        ):
            meeting: object = json.loads(ctx_json).get("meeting")
            title: object = (
                cast(dict[str, object], meeting).get("title") if isinstance(meeting, dict) else None
            )
            if isinstance(title, str) and title.strip():
                meeting_titles[str(oid)] = title.strip()
    return {
        c.task_id: _about_one(
            c, by_card.get(c.task_id), routine_names, meeting_titles, connections_by_id
        )
        for c in cards
    }


def _about_one(
    card: execution_cards.Card,
    item: AppItem | None,
    routine_names: Mapping[str, str],
    meeting_titles: Mapping[str, str],
    connections_by_id: Mapping[str, connections.Connection],
) -> CardAbout:
    if item is None:
        if card.origin_kind == "event" and card.origin_id in meeting_titles:
            item = AppItem(
                app="Calendar",
                title=meeting_titles[card.origin_id],
                state=None,
                people=[],
                link=None,
            )
        elif card.origin_kind == "connection" and card.origin_id:
            account = connections_by_id.get(card.origin_id)
            if account is not None and account.provider in connections.PROVIDER_NAMES:
                item = AppItem(
                    app=account.app_name, title=account.app_name, state=None, people=[], link=None
                )
    if card.origin_kind != "routine" or not card.routine_id:
        return CardAbout(item=item)
    name = routine_names.get(card.routine_id) or json.loads(card.definition_json).get("name")
    return CardAbout(routine=name if isinstance(name, str) and name else None, item=item)


@dataclass(frozen=True)
class _EndInput:
    day: working_day.WorkingDay
    waits: Sequence[execution_cards.UserWait]
    stuck_at: float | None
    moment: card_moments.Moment | None
    deadline: float | None


def batch_card_ends(
    database: sqlite3.Connection, cards: Sequence[execution_cards.Card]
) -> dict[str, CardEnd | None]:
    """Batch version of `card_ends.of` for execution cards."""
    if not cards:
        return {}
    card_ids = [c.task_id for c in cards]
    waits_by_card = execution_cards.user_waits_by_card(database, card_ids)
    stuck_by_card: dict[str, float] = {}
    moments_by_card: dict[str, card_moments.Moment] = {}
    for chunk, marks in _chunks(card_ids):
        for tid, stuck_at in database.execute(
            f"SELECT task_id,stuck_at FROM stuck_cards WHERE task_id IN ({marks})", chunk
        ):
            stuck_by_card[str(tid)] = float(stuck_at)
        for tid, until, why in database.execute(
            f"SELECT task_id,useful_until,why FROM card_useful_until WHERE task_id IN ({marks})",
            chunk,
        ):
            moments_by_card[str(tid)] = card_moments.Moment(float(until), str(why))
    deadlines = _item_deadlines(database, [c.open_item_id for c in cards if c.open_item_id])
    day = working_day.current()
    return {
        c.task_id: _end_one(
            c,
            _EndInput(
                day,
                waits_by_card.get(c.task_id, ()),
                stuck_by_card.get(c.task_id),
                moments_by_card.get(c.task_id),
                deadlines.get(c.open_item_id or ""),
            ),
        )
        for c in cards
    }


def _item_deadlines(database: sqlite3.Connection, item_ids: Sequence[str]) -> dict[str, float]:
    deadlines: dict[str, float] = {}
    for chunk, marks in _chunks(item_ids):
        for iid, deadline in database.execute(
            f"SELECT id,deadline FROM open_items WHERE id IN ({marks}) AND deadline IS NOT NULL",
            chunk,
        ):
            deadlines[str(iid)] = float(deadline)
    return deadlines


def _end_one(card: execution_cards.Card, info: _EndInput) -> CardEnd | None:
    came = card.shown_at if card.shown_at is not None else card.scheduled_at
    began = [
        (wait.since, _EXPIRY_KINDS[need])
        for wait in info.waits
        if (need := waits.need(wait.reason)) is not None
    ]
    if info.stuck_at is not None:
        began.append((info.stuck_at, "stuck"))
    own = [(info.moment.at, info.moment.why)] if info.moment is not None else []
    if not began:
        at, why = min([(info.day.end_after(came), card_expiry.DAY_END), *own], key=lambda e: e[0])
        return card_ends.from_expiry(card_expiry.Expiry("result", at, why))
    candidates: list[card_expiry.Expiry] = []
    for since, kind in began:
        started = max(since, came)
        ends = (
            [(started + card_expiry.APPROVAL_WINDOW_SECONDS, card_expiry.APPROVAL_WINDOW)]
            if kind == "ready to approve"
            else [(info.day.end_after(started), card_expiry.DAY_END)]
        )
        if info.deadline is not None and info.deadline > started:
            ends.append((info.deadline, card_expiry.DEADLINE))
        if info.moment is not None and info.moment.at > since:
            ends += own
        at, why = min(ends, key=lambda e: e[0])
        candidates.append(card_expiry.Expiry(kind, at, why))
    return card_ends.from_expiry(min(candidates, key=lambda expiry: expiry.at))


def batch_urgencies(
    database: sqlite3.Connection, cards: Sequence[execution_cards.Card], *, now: float
) -> dict[str, card_urgency.Urgency]:
    """Batch version of `card_urgency.of` for execution cards."""
    if not cards:
        return {}
    urgent_ids = {
        str(r[0])
        for chunk, marks in _chunks([c.task_id for c in cards])
        for r in database.execute(
            f"SELECT task_id FROM card_urgency WHERE task_id IN ({marks})", chunk
        )
    }
    deadlines = _item_deadlines(database, [c.open_item_id for c in cards if c.open_item_id])
    zone = config.rep_timezone()
    today = datetime.fromtimestamp(now, zone).date()
    return {
        c.task_id: urgency_for(
            is_urgent=c.task_id in urgent_ids,
            deadline=deadlines.get(c.open_item_id or ""),
            now=now,
            today=today,
            zone=zone,
        )
        for c in cards
    }


def urgency_for(
    *,
    is_urgent: bool,
    deadline: float | None,
    now: float,
    today: Any,
    zone: Any,
) -> card_urgency.Urgency:
    if is_urgent:
        return "now"
    if deadline is None:
        return "whenever"
    if deadline - now <= 4 * 3600.0:
        return "now"
    return "today" if datetime.fromtimestamp(deadline, zone).date() == today else "whenever"


def _load_card_tables(
    database: sqlite3.Connection, task_ids: list[str]
) -> tuple[
    dict[str, execution_attention.Attention],
    dict[str, card_estimates.Estimate],
    set[str],
    set[str],
    set[str],
]:
    if not task_ids:
        return {}, {}, set(), set(), set()
    marks = ",".join("?" * len(task_ids))
    attentions = {
        str(r[0]): execution_attention.Attention(*r)
        for r in database.execute(
            "SELECT task_id,until_at,declined,optional_opportunity,opportunity_key,"
            f"evidence_signature,evidence_json FROM execution_attention WHERE task_id IN ({marks})",
            task_ids,
        )
    }
    estimates = {
        str(r[0]): card_estimates.Estimate(int(r[1]), str(r[2]), str(r[3]), str(r[4]), str(r[5]))
        for r in database.execute(
            f"SELECT task_id,amount_cents,currency,basis,how,source FROM card_estimates "
            f"WHERE task_id IN ({marks})",
            task_ids,
        )
    }
    status_ids = {
        str(r[0])
        for r in database.execute(
            f"SELECT task_id FROM status_cards WHERE task_id IN ({marks})", task_ids
        )
    }
    urgent_ids = {
        str(r[0])
        for r in database.execute(
            f"SELECT task_id FROM card_urgency WHERE task_id IN ({marks})", task_ids
        )
    }
    brief_meetings = {
        str(r[0])
        for r in database.execute(
            f"SELECT task_id FROM briefs WHERE task_id IN ({marks}) AND meeting_id IS NOT NULL",
            task_ids,
        )
    }
    return attentions, estimates, status_ids, urgent_ids, brief_meetings


def _load_task_flags(
    database: sqlite3.Connection, task_ids: list[str]
) -> tuple[set[str], set[str], set[str]]:
    todos, camps, takeovers = set[str](), set[str](), set[str]()
    names = task_views.TAKE_OVER_NAMES
    name_marks = ",".join("?" * len(names))
    for chunk, marks in _chunks(task_ids):
        todos.update(
            str(r[0])
            for r in database.execute(
                f"SELECT task_id FROM task_todos WHERE task_id IN ({marks})", chunk
            )
        )
        camps.update(
            str(r[0])
            for r in database.execute(
                f"SELECT DISTINCT task_id FROM campaign_tasks WHERE task_id IN ({marks})", chunk
            )
        )
        takeovers.update(
            str(r[0])
            for r in database.execute(
                f"SELECT DISTINCT task_id FROM task_steps WHERE task_id IN ({marks}) "
                f"AND status='completed' AND name IN ({name_marks})",
                (*chunk, *names),
            )
        )
    return todos, camps, takeovers


def load_view_batch(
    database: sqlite3.Connection,
    shown: list[tuple[execution_cards.Card, Work]],
    reads: Reads,
    kept_followups: dict[str, list[tasks.Task]],
    listed_params: ExecutionListParams | None,
) -> ViewBatch:
    """Batch-load all auxiliary tables for `shown` execution cards in O(1) SQL queries."""
    cards = [card for card, _ in shown]
    task_ids = [card.task_id for card in cards]
    attentions, estimates, status_ids, urgent_ids, brief_meetings = _load_card_tables(
        database, task_ids
    )
    items = {
        str(r[0]): (str(r[1]), str(r[2]), float(r[3]) if r[3] is not None else None)
        for chunk, marks in _chunks([c.open_item_id for c in cards if c.open_item_id])
        for r in database.execute(
            f"SELECT id,status,monitoring,deadline FROM open_items WHERE id IN ({marks})", chunk
        )
    }
    forms_by_task: dict[str, list[tuple[int, secure_forms_store.SecureForm]]] = {}
    all_family = [tid for _, work in shown for tid in work.family]
    for offset, (chunk, _) in enumerate(_chunks(all_family)):
        for order, form in enumerate(
            secure_forms_store.of_tasks(database, chunk), start=offset * 500
        ):
            if form.task_id is not None:
                forms_by_task.setdefault(form.task_id, []).append((order, form))
    all_review_ids = [rid for _, work in shown for rid in work.review_ids]
    review_worths = card_worth.worth_of_cards(database, all_review_ids) if all_review_ids else {}
    app_items_by_card = _batch_app_items(database, task_ids)
    abouts = batch_abouts(
        database, cards, reads.connections_by_id, app_items_by_card=app_items_by_card
    )
    ends = batch_card_ends(database, [card for card, work in shown if work.needs_you])
    answer_file_keys: set[tuple[str, str]] = (
        {
            (str(r[0]), str(r[1]))
            for r in database.execute(
                "SELECT DISTINCT task_id,question_id FROM execution_input_files"
            )
        }
        if reads.answers
        else set()
    )
    viewed_tasks = [t for card, work in shown for t in (work.task, *kept_followups[card.task_id])]
    areas = chat_areas.areas(database, [t.session_id for t in viewed_tasks])
    todo_tasks, campaign_tasks, takeover_tasks = _load_task_flags(
        database, [t.id for t in viewed_tasks]
    )
    disc_ids = sorted({c.discussion_session_id for c in cards if c.discussion_session_id})
    session_sources = sessions.sources(database, disc_ids)
    discussions = (
        _batch_listed_discussions(
            database,
            [sid for sid in disc_ids if session_sources.get(sid) != "chat"],
            listed_params.discussion,
        )
        if listed_params is not None
        else None
    )
    return ViewBatch(
        attentions,
        estimates,
        status_ids,
        execution_cards.own_work_ids(database, task_ids),
        urgent_ids,
        items,
        forms_by_task,
        review_worths,
        brief_meetings,
        app_items_by_card,
        abouts,
        ends,
        answer_file_keys,
        areas,
        todo_tasks,
        campaign_tasks,
        takeover_tasks,
        session_sources,
        discussions,
        listed_params,
        primary_deliveries_store.for_tasks(database, task_ids),
    )


@dataclass
class _DiscussionState:
    shown: list[tuple[HistoryMessage, bool]]
    sends: dict[str, dict[str, Any]]
    private_cards: dict[str, tuple[str, JsonObject]]
    woken: set[int]


def _atlas_reply(mid: int, created_at: float, compacted: int) -> HistoryMessage:
    return HistoryMessage(
        id=mid,
        role="atlas",
        text="",
        created_at=created_at,
        parts=[],
        interrupted=False,
        compacted=bool(compacted),
    )


def _reply_index(state: _DiscussionState, mid: int, created_at: float, compacted: int) -> int:
    if state.shown and state.shown[-1][0].role == "atlas":
        return len(state.shown) - 1
    state.shown.append((_atlas_reply(mid, created_at, compacted), False))
    return len(state.shown) - 1


def _apply_user(state: _DiscussionState, row: tuple[Any, ...], meta: DisplayMetadata) -> None:
    mid, _, content, created_at, _, _, _, compacted, _ = row
    if meta.out_of_band:
        idx = _reply_index(state, mid, created_at, compacted)
        state.shown[idx][0].interrupted = False
        state.shown[idx] = (state.shown[idx][0], True)
        return
    if meta.hidden:
        state.shown.append((_atlas_reply(mid, created_at, compacted), False))
        state.woken.add(mid)
        return
    entry = HistoryMessage(
        id=mid,
        role="rep",
        text=content,
        created_at=created_at,
        parts=[],
        interrupted=False,
        compacted=bool(compacted),
        reaction=meta.reaction,
    )
    state.shown.append((entry, False))


def _apply_assistant(state: _DiscussionState, row: tuple[Any, ...], meta: DisplayMetadata) -> None:
    mid, _, content, created_at, calls, _, _, compacted, _ = row
    if meta.posted:
        reply = _atlas_reply(mid, created_at, compacted)
        reply.text, reply.interrupted = content, meta.interrupted
        reply.rating = meta.rating or None
        state.shown.append((reply, bool(content) or bool(calls and calls != "[]")))
        return
    idx = _reply_index(state, mid, created_at, compacted)
    reply, has_parts = state.shown[idx]
    reply.interrupted = meta.interrupted
    if meta.rating:
        reply.rating = meta.rating
    if meta.private:
        if meta.sent and content.strip():
            reply.text, has_parts = content.strip(), True
        if calls:
            _record_private_calls(state, reply, calls)
        state.shown[idx] = (reply, has_parts)
        return
    reply.text = content
    state.shown[idx] = (reply, has_parts or bool(content) or bool(calls and calls != "[]"))


def _record_private_calls(state: _DiscussionState, reply: HistoryMessage, calls: str) -> None:
    for call in json.loads(calls):
        name, args = concrete_call(call["name"], call["arguments"])
        if name == SEND_TO_USER:
            state.sends[call["call_id"]] = parse_arguments(args) or {}
            continue
        reply.call_ids.append(call["call_id"])
        if current_name(name) in {SHOW_INFO_CARDS, BROWSER_ASK_USER}:
            state.private_cards[call["call_id"]] = (current_name(name), parse_arguments(args) or {})


def _apply_tool(state: _DiscussionState, row: tuple[Any, ...], meta: DisplayMetadata) -> None:
    if not state.shown or state.shown[-1][0].role != "atlas":
        return
    from atlas.api.history import info_cards

    _, _, content, _, _, call_id, _, _, _ = row
    reply, has_parts = state.shown[-1]
    cid = call_id or ""
    send = state.sends.pop(cid, None)
    sent = read_sent(send) if send is not None and meta.ok else None
    if isinstance(sent, SentMessage):
        reply.text = as_sent(sent, parse_arguments(content) or {}).content
        has_parts = True
    elif isinstance(sent, Question):
        reply.call_ids.append(cid)
    pcard = state.private_cards.pop(cid, None)
    if pcard and meta.ok and (pcard[0] == BROWSER_ASK_USER or bool(info_cards(pcard[0], pcard[1]))):
        has_parts = True
    state.shown[-1] = (reply, has_parts)


def _batch_listed_discussions(
    database: sqlite3.Connection, session_ids: list[str], mode: str
) -> dict[str, tuple[list[HistoryMessage], int]]:
    if not session_ids:
        return {}
    rows_by_session: dict[str, list[tuple[Any, ...]]] = {}
    for chunk, marks in _chunks(session_ids):
        for row in database.execute(
            "SELECT session_id,id,role,content,created_at,tool_calls,tool_call_id,"
            f"display_metadata,compacted,chat_display_metadata FROM messages "
            f"WHERE session_id IN ({marks}) AND {sessions.SHOWN} ORDER BY session_id,id",
            chunk,
        ):
            rows_by_session.setdefault(str(row[0]), []).append(row[1:])
    return {sid: _project_discussion(rows_by_session.get(sid, ()), mode) for sid in session_ids}


def _project_discussion(
    rows: Sequence[tuple[Any, ...]], mode: str
) -> tuple[list[HistoryMessage], int]:
    state = _DiscussionState([], {}, {}, set())
    for row in rows:
        role = row[1]
        meta = display_of(row[6], row[8])
        if role == "user":
            _apply_user(state, row, meta)
        elif role == "assistant":
            _apply_assistant(state, row, meta)
        elif role == "tool":
            _apply_tool(state, row, meta)
    whole = [
        entry
        for entry, has_parts in state.shown
        if entry.id not in state.woken
        or bool(entry.text or has_parts or entry.call_ids or entry.interrupted)
    ]
    asked = [at for at, message in enumerate(whole) if message.role == "rep"]
    start = asked[-1] if asked else max(len(whole) - 1, 0)
    kept = whole[start:] if mode == "newest" else whole
    return kept, len(whole) - len(kept)
