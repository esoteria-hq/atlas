"""Live attention items waiting on the user across active persistent Teammates."""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass
from typing import Literal, cast

from atlas.card_kinds import CardKind
from atlas.store import connections, question_steps, review_visibility, routine_stuck
from atlas.store.teammates import Teammate, get_teammate, list_teammates


@dataclass(frozen=True)
class ApprovalAttention:
    teammate: Teammate
    card_id: str
    card_kind: CardKind
    title: str
    summary: str
    created_at: float
    kind: Literal["approval"] = "approval"


@dataclass(frozen=True)
class QuestionAttention:
    teammate: Teammate
    question_id: str
    task_id: str
    title: str
    summary: str
    created_at: float
    kind: Literal["question"] = "question"


@dataclass(frozen=True)
class StuckRoutineAttention:
    teammate: Teammate
    routine_id: str
    task_id: str | None
    title: str
    summary: str
    fix: routine_stuck.Fix
    connector: str | None
    question: str | None
    created_at: float
    kind: Literal["stuck_routine"] = "stuck_routine"


@dataclass(frozen=True)
class LoginAttention:
    teammate: Teammate
    task_id: str
    routine_id: str
    origin: str
    address: str
    title: str
    summary: str
    created_at: float
    kind: Literal["login"] = "login"


@dataclass(frozen=True)
class ConnectAttention:
    teammate: Teammate
    card_id: str
    session_id: str
    task_id: str | None
    connector: str
    title: str
    summary: str
    created_at: float
    kind: Literal["connect"] = "connect"


type AttentionItem = (
    ApprovalAttention
    | QuestionAttention
    | StuckRoutineAttention
    | LoginAttention
    | ConnectAttention
)


def _target_teammates(
    database: sqlite3.Connection,
    *,
    teammate_id: str | None,
    include_hidden: bool,
) -> list[Teammate]:
    if teammate_id is not None:
        member = get_teammate(database, teammate_id)
        if member is None or (member.hidden and not include_hidden):
            return []
        return [member]
    return list_teammates(database, include_hidden=include_hidden)


def _collect_code_session_approvals(
    database: sqlite3.Connection,
    by_id: dict[str, Teammate],
    rows_by_card: dict[str, tuple[Teammate, CardKind, str, str, float]],
) -> None:
    tm_marks = ",".join("?" for _ in by_id)
    rows = database.execute(
        "SELECT a.id, cs.teammate_id, a.kind, a.heading, a.summary, a.created_at "
        "FROM approvals a "
        "JOIN code_sessions cs ON cs.session_id = a.session_id "
        "LEFT JOIN approval_attention aa ON aa.card_id = a.id "
        f"WHERE a.status = 'pending' AND aa.card_id IS NULL AND cs.teammate_id IN ({tm_marks})",
        list(by_id),
    ).fetchall()
    for card_id, owner_id, kind, heading, summary, created_at in rows:
        cid = str(card_id)
        if cid in rows_by_card:
            continue
        member = by_id.get(str(owner_id))
        if member is not None:
            summary_text = str(summary or "")
            title_text = str(heading or "").strip() or summary_text
            rows_by_card[cid] = (
                member,
                cast(CardKind, str(kind)),
                title_text,
                summary_text,
                float(created_at),
            )


def _pending_approvals(
    database: sqlite3.Connection, members: list[Teammate]
) -> list[ApprovalAttention]:
    by_session = {member.session_id: member for member in members}
    by_id = {member.id: member for member in members}
    session_marks = ",".join("?" for _ in by_session)
    tm_marks = ",".join("?" for _ in by_id)

    rows_by_card: dict[str, tuple[Teammate, CardKind, str, str, float]] = {}

    session_rows = database.execute(
        "SELECT a.id, a.session_id, a.kind, a.heading, a.summary, a.created_at "
        "FROM approvals a "
        "LEFT JOIN approval_attention aa ON aa.card_id = a.id "
        f"WHERE a.status = 'pending' AND aa.card_id IS NULL AND a.session_id IN ({session_marks})",
        list(by_session),
    ).fetchall()
    for card_id, session_id, kind, heading, summary, created_at in session_rows:
        member = by_session.get(str(session_id))
        if member is not None:
            summary_text = str(summary or "")
            title_text = str(heading or "").strip() or summary_text
            rows_by_card[str(card_id)] = (
                member,
                cast(CardKind, str(kind)),
                title_text,
                summary_text,
                float(created_at),
            )

    routine_rows = database.execute(
        "WITH RECURSIVE up(card_id, id, parent_id) AS ("
        "SELECT ar.card_id, t.id, t.parent_id FROM action_reviews ar "
        "JOIN approvals a ON a.id = ar.card_id "
        "JOIN tasks t ON t.id = ar.task_id "
        "LEFT JOIN approval_attention aa ON aa.card_id = a.id "
        "WHERE a.status = 'pending' AND aa.card_id IS NULL "
        "UNION ALL "
        "SELECT u.card_id, t.id, t.parent_id FROM tasks t JOIN up u ON t.id = u.parent_id) "
        "SELECT DISTINCT a.id, r.teammate_id, a.kind, a.heading, a.summary, a.created_at "
        "FROM up u "
        "JOIN approvals a ON a.id = u.card_id "
        "JOIN execution_cards ec ON ec.task_id = u.id "
        "JOIN routines r ON r.id = ec.routine_id "
        "WHERE u.parent_id IS NULL AND r.deleted = 0 "
        f"AND r.teammate_id IN ({tm_marks})",
        list(by_id),
    ).fetchall()
    for card_id, owner_id, kind, heading, summary, created_at in routine_rows:
        cid = str(card_id)
        if cid in rows_by_card:
            continue
        member = by_id.get(str(owner_id))
        if member is not None:
            summary_text = str(summary or "")
            title_text = str(heading or "").strip() or summary_text
            rows_by_card[cid] = (
                member,
                cast(CardKind, str(kind)),
                title_text,
                summary_text,
                float(created_at),
            )

    _collect_code_session_approvals(database, by_id, rows_by_card)

    if not rows_by_card:
        return []
    hidden = review_visibility.hidden_cards(database, list(rows_by_card))
    return [
        ApprovalAttention(
            teammate=member,
            card_id=cid,
            card_kind=kind,
            title=title,
            summary=summary,
            created_at=created_at,
        )
        for cid, (member, kind, title, summary, created_at) in rows_by_card.items()
        if cid not in hidden
    ]


def _collect_code_session_questions(
    database: sqlite3.Connection,
    by_id: dict[str, Teammate],
    tasks_by_id: dict[str, tuple[Teammate, str, float]],
) -> None:
    tm_marks = ",".join("?" for _ in by_id)
    rows = database.execute(
        "SELECT t.id, cs.teammate_id, t.instruction, t.updated_at "
        "FROM tasks t "
        "JOIN code_sessions cs ON cs.session_id = t.session_id "
        "LEFT JOIN question_attention qa ON qa.task_id = t.id "
        "WHERE t.status = 'waiting' AND t.wait_reason = 'answer' AND t.superseded = 0 "
        f"AND qa.task_id IS NULL AND cs.teammate_id IN ({tm_marks})",
        list(by_id),
    ).fetchall()
    for task_id, owner_id, instruction, updated_at in rows:
        tid = str(task_id)
        if tid not in tasks_by_id and (member := by_id.get(str(owner_id))) is not None:
            tasks_by_id[tid] = (member, str(instruction or ""), float(updated_at))


def _pending_questions(
    database: sqlite3.Connection, members: list[Teammate]
) -> list[QuestionAttention]:
    by_session = {member.session_id: member for member in members}
    by_id = {member.id: member for member in members}
    session_marks = ",".join("?" for _ in by_session)
    tm_marks = ",".join("?" for _ in by_id)

    tasks_by_id: dict[str, tuple[Teammate, str, float]] = {}

    session_rows = database.execute(
        "SELECT t.id, t.session_id, t.instruction, t.updated_at "
        "FROM tasks t "
        "LEFT JOIN question_attention qa ON qa.task_id = t.id "
        "WHERE t.status = 'waiting' AND t.wait_reason = 'answer' AND t.superseded = 0 "
        f"AND qa.task_id IS NULL AND t.session_id IN ({session_marks})",
        list(by_session),
    ).fetchall()
    for task_id, session_id, instruction, updated_at in session_rows:
        member = by_session.get(str(session_id))
        if member is not None:
            tasks_by_id[str(task_id)] = (member, str(instruction or ""), float(updated_at))

    routine_rows = database.execute(
        "WITH RECURSIVE up(wait_task_id, id, parent_id) AS ("
        "SELECT t.id, t.id, t.parent_id FROM tasks t "
        "LEFT JOIN question_attention qa ON qa.task_id = t.id "
        "WHERE t.status = 'waiting' AND t.wait_reason = 'answer' AND t.superseded = 0 "
        "AND qa.task_id IS NULL "
        "UNION ALL "
        "SELECT u.wait_task_id, t.id, t.parent_id FROM tasks t JOIN up u ON t.id = u.parent_id) "
        "SELECT DISTINCT wt.id, r.teammate_id, wt.instruction, wt.updated_at "
        "FROM up u "
        "JOIN tasks wt ON wt.id = u.wait_task_id "
        "JOIN execution_cards ec ON ec.task_id = u.id "
        "JOIN routines r ON r.id = ec.routine_id "
        f"WHERE u.parent_id IS NULL AND r.deleted = 0 AND r.teammate_id IN ({tm_marks})",
        list(by_id),
    ).fetchall()
    for task_id, owner_id, instruction, updated_at in routine_rows:
        tid = str(task_id)
        if tid in tasks_by_id:
            continue
        member = by_id.get(str(owner_id))
        if member is not None:
            tasks_by_id[tid] = (member, str(instruction or ""), float(updated_at))

    _collect_code_session_questions(database, by_id, tasks_by_id)

    items: list[QuestionAttention] = []
    for task_id, (member, instruction, updated_at) in tasks_by_id.items():
        newest = question_steps.newest(database, task_id)
        question_id = newest[0] if newest else task_id
        asked = question_steps.questions_asked(newest[1]) if newest else None
        if asked:
            title = asked[0].question
            summary = "; ".join(q.question for q in asked)
        else:
            fallback = instruction.strip() or "Question waiting for your answer"
            title = fallback[:120]
            summary = fallback[:240]
        items.append(
            QuestionAttention(
                teammate=member,
                question_id=question_id,
                task_id=task_id,
                title=title,
                summary=summary,
                created_at=updated_at,
            )
        )
    return items


def _stuck_routines(
    database: sqlite3.Connection, members: list[Teammate]
) -> list[StuckRoutineAttention]:
    by_id = {member.id: member for member in members}
    tm_marks = ",".join("?" for _ in by_id)
    rows = database.execute(
        "SELECT rs.routine_id, rs.task_id, r.teammate_id, r.name, rs.reason, rs.fix, "
        "rs.connector, rs.question, rs.stuck_at "
        "FROM routine_stuck rs "
        "JOIN routines r ON r.id = rs.routine_id "
        f"WHERE r.deleted = 0 AND r.teammate_id IN ({tm_marks})",
        list(by_id),
    ).fetchall()
    items: list[StuckRoutineAttention] = []
    for (
        routine_id,
        task_id,
        owner_id,
        routine_name,
        reason,
        fix,
        connector,
        question,
        stuck_at,
    ) in rows:
        member = by_id.get(str(owner_id))
        if member is None:
            continue
        items.append(
            StuckRoutineAttention(
                teammate=member,
                routine_id=str(routine_id),
                task_id=str(task_id) if task_id is not None else None,
                title=str(routine_name or ""),
                summary=str(reason or ""),
                fix=cast(routine_stuck.Fix, str(fix)),
                connector=str(connector) if connector is not None else None,
                question=str(question) if question is not None else None,
                created_at=float(stuck_at),
            )
        )
    return items


def _pending_login_cards(
    database: sqlite3.Connection, members: list[Teammate]
) -> list[LoginAttention]:
    by_id = {member.id: member for member in members}
    tm_marks = ",".join("?" for _ in by_id)
    rows = database.execute(
        "SELECT l.task_id, l.routine, l.origin, l.address, l.left_at, ec.title, r.teammate_id "
        "FROM login_cards l "
        "JOIN tasks t ON t.id = l.task_id "
        "JOIN execution_cards ec ON ec.task_id = l.task_id "
        "JOIN routines r ON r.id = l.routine "
        "LEFT JOIN execution_attention ea ON ea.task_id = l.task_id AND ea.declined = 1 "
        "WHERE l.signed_in_at IS NULL AND ec.visible = 1 AND ea.task_id IS NULL "
        "AND t.status IN ('ready', 'running', 'waiting') AND r.deleted = 0 "
        f"AND r.teammate_id IN ({tm_marks})",
        list(by_id),
    ).fetchall()
    items: list[LoginAttention] = []
    for task_id, routine_id, origin, address, left_at, title, owner_id in rows:
        member = by_id.get(str(owner_id))
        if member is None:
            continue
        origin_text = str(origin)
        address_text = str(address)
        title_text = str(title or "").strip() or f"Sign in to {origin_text}"
        items.append(
            LoginAttention(
                teammate=member,
                task_id=str(task_id),
                routine_id=str(routine_id),
                origin=origin_text,
                address=address_text,
                title=title_text,
                summary=f"Sign in to {origin_text} ({address_text})",
                created_at=float(left_at),
            )
        )
    return items


def _pending_connect_cards(
    database: sqlite3.Connection, members: list[Teammate]
) -> list[ConnectAttention]:
    by_session = {member.session_id: member for member in members}
    by_id = {member.id: member for member in members}
    session_marks = ",".join("?" for _ in by_session)
    tm_marks = ",".join("?" for _ in by_id)

    cards_by_id: dict[str, tuple[Teammate, str, str | None, str, str, float]] = {}

    session_rows = database.execute(
        "SELECT id, session_id, task_id, connector, why, asked_at "
        "FROM connect_cards "
        f"WHERE state = 'waiting' AND session_id IN ({session_marks})",
        list(by_session),
    ).fetchall()
    for card_id, session_id, task_id, connector, why, asked_at in session_rows:
        member = by_session.get(str(session_id))
        if member is not None:
            cards_by_id[str(card_id)] = (
                member,
                str(session_id),
                str(task_id) if task_id is not None else None,
                str(connector),
                str(why or ""),
                float(asked_at),
            )

    routine_rows = database.execute(
        "WITH RECURSIVE family(teammate_id, id, session_id) AS ("
        "SELECT r.teammate_id, ec.task_id, t.session_id FROM execution_cards ec "
        "JOIN routines r ON r.id = ec.routine_id "
        "JOIN tasks t ON t.id = ec.task_id "
        f"WHERE r.deleted = 0 AND r.teammate_id IN ({tm_marks}) "
        "UNION ALL "
        "SELECT f.teammate_id, t.id, t.session_id "
        "FROM tasks t JOIN family f ON t.parent_id = f.id) "
        "SELECT DISTINCT cc.id, f.teammate_id, cc.session_id, cc.task_id, cc.connector, "
        "cc.why, cc.asked_at "
        "FROM connect_cards cc "
        "JOIN family f ON cc.task_id = f.id OR cc.session_id = f.session_id "
        "WHERE cc.state = 'waiting'",
        list(by_id),
    ).fetchall()
    for card_id, owner_id, session_id, task_id, connector, why, asked_at in routine_rows:
        cid = str(card_id)
        if cid in cards_by_id:
            continue
        member = by_id.get(str(owner_id))
        if member is not None:
            cards_by_id[cid] = (
                member,
                str(session_id),
                str(task_id) if task_id is not None else None,
                str(connector),
                str(why or ""),
                float(asked_at),
            )

    items: list[ConnectAttention] = []
    for cid, (member, session_id, task_id, connector, why, asked_at) in cards_by_id.items():
        app_name = connections.PROVIDER_NAMES.get(connector, connector)
        items.append(
            ConnectAttention(
                teammate=member,
                card_id=cid,
                session_id=session_id,
                task_id=task_id,
                connector=connector,
                title=f"Connect {app_name}",
                summary=why.strip() or f"Connect {app_name}",
                created_at=asked_at,
            )
        )
    return items


def list_items(
    database: sqlite3.Connection,
    *,
    teammate_id: str | None = None,
    include_hidden: bool = False,
) -> list[AttentionItem]:
    """Return every waiting approval, blocking question, stuck routine, login card, and connect
    card across active Teammates, newest first."""
    members = _target_teammates(database, teammate_id=teammate_id, include_hidden=include_hidden)
    if not members:
        return []
    combined: list[AttentionItem] = [
        *_pending_approvals(database, members),
        *_pending_questions(database, members),
        *_stuck_routines(database, members),
        *_pending_login_cards(database, members),
        *_pending_connect_cards(database, members),
    ]
    combined.sort(key=lambda item: (-item.created_at, item.kind))
    return combined


def waiting_counts(database: sqlite3.Connection) -> dict[str, int]:
    """Count waiting attention items per active Teammate id using the same rules as `list_items`."""
    counts = Counter(item.teammate.id for item in list_items(database, include_hidden=True))
    return dict(counts)
