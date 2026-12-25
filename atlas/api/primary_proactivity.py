"""Deliver curated ambient proactive findings (Wake-ups and built-in Briefs) into Primary's
persistent chat, while keeping their Home summary cards linked back to Primary's message."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

from atlas.api.contracts.events import MessagePostedPayload
from atlas.api.contracts.teammates import TeammateChangedPayload
from atlas.api.live_sessions import LiveSessions
from atlas.harness.agent import Agent
from atlas.store import (
    approvals,
    card_liveness,
    execution_cards,
    primary_deliveries,
    question_steps,
    sessions,
    stuck_cards,
    teammates,
)
from atlas.store.db import transaction

_RESULT_CHARS = 4000
MAX_DELIVERY_AGE = card_liveness.UNSEEN_CEILING

type _CandidateStatus = Literal["completed", "waiting"]

_FAMILY_CTE = (
    "WITH RECURSIVE family(id, session_id) AS ("
    "SELECT id, session_id FROM tasks WHERE id = ? "
    "OR id IN (SELECT task_id FROM execution_followups WHERE execution_id = ?) "
    "UNION ALL "
    "SELECT t.id, t.session_id FROM tasks t JOIN family f ON t.parent_id = f.id) "
)


@dataclass(frozen=True)
class _Candidate:
    task_id: str
    origin_kind: str
    routine_id: str | None
    title: str
    communication: str
    your_move: str
    status: _CandidateStatus
    brief_title: str
    brief_body: str


@dataclass(frozen=True)
class _DeliveryContext:
    live_sessions: LiveSessions
    database: sqlite3.Connection
    primary: teammates.Teammate


@dataclass(frozen=True)
class _DeliveryContent:
    summary: str
    approval_lines: list[str]
    question_lines: list[str]
    connect_lines: list[str]
    stuck_reason: str | None


def deliver(
    agent: Agent,
    live_sessions: LiveSessions,
    database: sqlite3.Connection,
    *,
    now: float,
) -> int:
    """Deliver surfaced ambient Wake-ups and built-in Briefs directly into the active Primary
    teammate's chat once each as visible posted assistant messages, recording a `primary_deliveries`
    pointer so Home cards jump directly to Primary's message.

    Non-brief routines owned by specialist teammates stay in `teammate_routines.deliver`; quiet
    or suppressed Wake-ups never reach Primary. Returns the number of cards delivered."""
    del agent
    primary = teammates.get_primary(database)
    if primary is None:
        return 0
    ctx = _DeliveryContext(live_sessions, database, primary)
    earliest_at = max(primary.created_at, now - MAX_DELIVERY_AGE)
    delivered = 0
    for candidate in _candidates(database, earliest_at=earliest_at):
        if _deliver_one(ctx, candidate, now=now):
            delivered += 1
    return delivered


def _candidates(database: sqlite3.Connection, *, earliest_at: float) -> list[_Candidate]:
    rows = database.execute(
        "SELECT c.task_id, c.origin_kind, c.routine_id, c.title, "
        "COALESCE(c.communication, ''), COALESCE(c.your_move, ''), "
        "t.status, COALESCE(b.title, ''), COALESCE(b.body, '') "
        "FROM execution_cards c "
        "JOIN tasks t ON t.id = c.task_id "
        "LEFT JOIN execution_attention ea ON ea.task_id = c.task_id "
        "LEFT JOIN coordinator_reports cr ON cr.task_id = c.task_id "
        "LEFT JOIN briefs b ON b.task_id = c.task_id "
        "WHERE c.visible = 1 "
        "AND c.shown_at IS NOT NULL "
        "AND c.shown_at >= ? "
        "AND COALESCE(ea.declined, 0) = 0 "
        "AND ea.until_at IS NULL "
        "AND NOT EXISTS ("
        "SELECT 1 FROM primary_deliveries pd "
        "JOIN messages m ON m.id = pd.message_id AND m.session_id = pd.session_id "
        f"WHERE pd.task_id = c.task_id AND {sessions.shown('m')} "
        "AND m.role = 'assistant' "
        "AND coalesce(json_extract(m.chat_display_metadata, '$.private'), 0) = 0"
        ") "
        "AND NOT EXISTS (SELECT 1 FROM status_cards sc WHERE sc.task_id = c.task_id) "
        "AND (cr.task_id IS NULL OR cr.decision = 'show') "
        "AND t.status IN ('completed', 'waiting') "
        "AND ("
        "(c.origin_kind IN ('event', 'check') AND c.routine_id IS NULL) "
        "OR (c.origin_kind = 'routine' AND c.routine_id LIKE 'brief:%')"
        ") "
        "ORDER BY c.shown_at ASC, c.rowid ASC",
        (earliest_at,),
    ).fetchall()
    return [
        _Candidate(
            task_id=str(row[0]),
            origin_kind=str(row[1]),
            routine_id=str(row[2]) if row[2] is not None else None,
            title=str(row[3] or ""),
            communication=str(row[4] or ""),
            your_move=str(row[5] or ""),
            status=cast(_CandidateStatus, str(row[6])),
            brief_title=str(row[7] or ""),
            brief_body=str(row[8] or ""),
        )
        for row in rows
    ]


def _pending_questions(database: sqlite3.Connection, task_id: str) -> list[str]:
    rows = database.execute(
        _FAMILY_CTE + "SELECT id, instruction FROM tasks "
        "WHERE id IN (SELECT id FROM family) AND status = 'waiting' "
        "AND wait_reason = 'answer' AND superseded = 0 ORDER BY updated_at ASC, rowid ASC",
        (task_id, task_id),
    ).fetchall()
    out: list[str] = []
    for q_task_id, instruction in rows:
        tid = str(q_task_id)
        newest = question_steps.newest(database, tid)
        asked = question_steps.questions_asked(newest[1]) if newest else None
        prompt = "; ".join(q.question for q in asked) if asked else str(instruction or "").strip()
        out.append(f"- {prompt or 'Question waiting'}")
    return out


def _pending_connects(database: sqlite3.Connection, task_id: str) -> list[str]:
    rows = database.execute(
        _FAMILY_CTE + "SELECT connector, why FROM connect_cards "
        "WHERE state = 'waiting' AND (task_id IN (SELECT id FROM family) "
        "OR session_id IN (SELECT session_id FROM family)) "
        "ORDER BY asked_at ASC, rowid ASC",
        (task_id, task_id),
    ).fetchall()
    lines: list[str] = []
    for connector, why in rows:
        reason = str(why or "").strip()
        lines.append(f"- Connect {connector}: {reason}" if reason else f"- Connect {connector}")
    return lines


def _pending_approval_summaries(database: sqlite3.Connection, approval_ids: list[str]) -> list[str]:
    summaries: list[str] = []
    for card_id in approval_ids:
        card = approvals.find_card(database, card_id)
        if card is None:
            continue
        summaries.append(f"- {card.summary}")
    return summaries


def _is_brief(candidate: _Candidate) -> bool:
    return bool(candidate.routine_id and candidate.routine_id.startswith("brief:"))


def _body_text(candidate: _Candidate) -> str:
    if candidate.communication.strip():
        return candidate.communication.strip()
    if _is_brief(candidate) and candidate.brief_body.strip():
        return candidate.brief_body.strip()
    return ""


def _deliver_one(ctx: _DeliveryContext, candidate: _Candidate, *, now: float) -> bool:
    database, primary = ctx.database, ctx.primary
    approval_ids = execution_cards.waiting_cards(database, candidate.task_id)
    question_lines = _pending_questions(database, candidate.task_id)
    connect_lines = _pending_connects(database, candidate.task_id)
    stuck = stuck_cards.find(database, candidate.task_id)
    waits_on_user = bool(approval_ids or question_lines or connect_lines or stuck is not None)
    summary = _body_text(candidate)
    if candidate.status == "waiting" and not waits_on_user:
        return False
    if candidate.status == "completed" and not summary and not waits_on_user:
        return False

    with transaction(database):
        if primary_deliveries.find(database, candidate.task_id) is not None:
            return False
        if primary_deliveries.has_live_wake(database, candidate.task_id):
            return False
        approval_lines = _pending_approval_summaries(database, approval_ids)
        content = _DeliveryContent(
            summary=summary,
            approval_lines=approval_lines,
            question_lines=question_lines,
            connect_lines=connect_lines,
            stuck_reason=stuck.reason if stuck is not None else None,
        )
        body = _posted_message(candidate, content)
        posted_message_id = sessions.add_message(
            database,
            primary.session_id,
            sessions.Message(
                role="assistant",
                content=body,
                display_metadata=sessions.DisplayMetadata(posted=True),
            ),
            now=now,
        )
        recorded = primary_deliveries.upsert(
            database,
            primary_deliveries.PrimaryDelivery(
                task_id=candidate.task_id,
                teammate_id=primary.id,
                session_id=primary.session_id,
                message_id=posted_message_id,
                delivered_at=now,
            ),
        )
        if not recorded:
            return False

    ctx.live_sessions.publish(
        primary.session_id, MessagePostedPayload(message_id=posted_message_id)
    )
    ctx.live_sessions.invalidate_pages("chats", "cards", "documents")
    ctx.live_sessions.tell_every_client(TeammateChangedPayload(teammate_id=primary.id))
    return True


def _posted_message(candidate: _Candidate, content: _DeliveryContent) -> str:
    sections: list[str] = []
    heading = candidate.title.strip() or candidate.brief_title.strip()
    if heading:
        sections.append(f"**{heading}**")
    summary = content.summary.strip()
    if summary and summary != heading:
        clipped = (
            summary[:_RESULT_CHARS].rstrip() + "…" if len(summary) > _RESULT_CHARS else summary
        )
        sections.append(clipped)
    your_move = candidate.your_move.strip()
    if your_move and your_move != summary:
        sections.append(f"**Next move:** {your_move}")
    if content.stuck_reason and content.stuck_reason.strip():
        sections.append(f"**Blocked on you:** {content.stuck_reason.strip()}")
    if content.approval_lines:
        sections.append("**Needs your review:**\n" + "\n".join(content.approval_lines))
    if content.question_lines:
        sections.append("**Needs your answer:**\n" + "\n".join(content.question_lines))
    if content.connect_lines:
        sections.append("**Needs connection:**\n" + "\n".join(content.connect_lines))
    return "\n\n".join(sections)
