"""Route finished, failed, waiting, and stuck Teammate-owned routine runs to their Teammate."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial
from typing import Literal, cast

from atlas.api import chat_wakes, primary_proactivity, teammate_code_sessions
from atlas.api.contracts.routines import RoutineSaveParams
from atlas.api.contracts.teammates import TeammateChangedPayload
from atlas.api.live_sessions import LiveSessions
from atlas.api.method_answers import after_the_answer
from atlas.harness import frozen_prompt
from atlas.harness.agent import Agent
from atlas.store import (
    approvals,
    execution_cards,
    question_steps,
    routine_memory,
    routine_stuck,
    routines,
    sessions,
    teammate_outcomes,
    teammates,
)
from atlas.store.db import transaction

_RESULT_CHARS = 4000

type _CandidateStatus = Literal["completed", "waiting", "failed"]

_FAMILY_CTE = (
    "WITH RECURSIVE family(id, session_id) AS ("
    "SELECT id, session_id FROM tasks WHERE id = ? "
    "OR id IN (SELECT task_id FROM execution_followups WHERE execution_id = ?) "
    "UNION ALL "
    "SELECT t.id, t.session_id FROM tasks t JOIN family f ON t.parent_id = f.id) "
)

# Every card `_collect_pending` could find waiting on the user, read from what waits up to the cards
# whose family it is in. What makes a card wait there must also be here, or its run goes unheard.
# The teammates' chats are here because a pass moves the approvals it delivers into them. A turn
# that is no card, follow-up or Subagent is in no card's family, and long chats hold thousands.
_WAITING_CARDS = (
    "WITH RECURSIVE up(id) AS ("
    "SELECT id FROM tasks WHERE status = 'waiting' AND wait_reason = 'answer' "
    "UNION SELECT task_id FROM action_reviews "
    "WHERE card_id IN (SELECT id FROM approvals WHERE status = 'pending') "
    "UNION SELECT task_id FROM connect_cards WHERE state = 'waiting' AND task_id IS NOT NULL "
    "UNION SELECT id FROM tasks WHERE session_id IN ("
    "SELECT session_id FROM approvals WHERE status = 'pending' "
    "UNION SELECT session_id FROM connect_cards WHERE state = 'waiting' "
    "UNION SELECT session_id FROM teammates) "
    "AND (parent_id IS NOT NULL OR id IN (SELECT task_id FROM execution_followups) "
    "OR id IN (SELECT task_id FROM execution_cards)) "
    "UNION SELECT t.parent_id FROM tasks t JOIN up ON t.id = up.id WHERE t.parent_id IS NOT NULL) "
    "SELECT id FROM up "
    "UNION SELECT f.execution_id FROM execution_followups f JOIN up ON f.task_id = up.id"
)


@dataclass(frozen=True)
class _StuckInfo:
    routine_id: str
    routine_name: str
    teammate_id: str
    task_id: str | None
    reason: str
    fix: routine_stuck.Fix
    connector: str | None
    question: str | None
    stuck_at: float


@dataclass(frozen=True)
class _Candidate:
    task_id: str
    routine_id: str
    routine_name: str
    teammate_id: str
    muted: bool
    status: _CandidateStatus
    result: str
    title: str
    communication: str | None
    your_move: str
    stuck: _StuckInfo | None = None


@dataclass(frozen=True)
class _WaitingContext:
    pending_approvals: list[str]
    pending_questions: list[str]
    pending_logins: list[str]
    pending_connects: list[str]


def bind_from_save(
    database: sqlite3.Connection, routine_id: str, params: RoutineSaveParams
) -> None:
    """Bind `routine_id` to `params.teammate_id` and its chat session when requested on save."""
    if "teammate_id" not in params.model_fields_set or params.teammate_id is None:
        return
    owner = teammates.get_teammate(database, params.teammate_id)
    if owner is None:
        raise ValueError(f"No teammate {params.teammate_id!r}.")
    routines.bind_teammate(database, routine_id, owner.id, owner.session_id)


def bind_from_tool(
    database: sqlite3.Connection, routine_id: str, session_id: str, *, has_goal: bool
) -> None:
    """Bind a routine created via `UpdateRoutine` to the owning Teammate, to Primary when created
    from a direct chat, or to the originating chat."""
    owner = teammates.find_by_session(database, session_id)
    if owner is not None:
        routines.bind_teammate(database, routine_id, owner.id, owner.session_id)
        return
    session = sessions.find_session(database, session_id)
    if session is not None and session.chat_mode == "direct":
        primary = teammates.get_primary(database)
        if primary is not None:
            routines.bind_teammate(database, routine_id, primary.id, primary.session_id)
        return
    if not has_goal:
        routines.ask_in(database, routine_id, session_id)


def notify_routine_changed(
    connection: object,
    database: sqlite3.Connection,
    routine_id: str,
    *,
    teammate_ids: Iterable[str | None] = (),
) -> None:
    """Broadcast `teammate.changed` for every Teammate affected by a routine mutation."""
    sessions = getattr(connection, "sessions", None)
    if not isinstance(sessions, LiveSessions):
        return
    ids = [tid for tid in teammate_ids if tid]
    if not ids:
        found = routines.find(database, routine_id)
        if found is not None and found.teammate_id:
            ids.append(found.teammate_id)
    immediate = bool(getattr(connection, "immediate_broadcast", False))
    for teammate_id in dict.fromkeys(ids):
        payload = TeammateChangedPayload(teammate_id=teammate_id)
        if immediate:
            sessions.tell_every_client(payload)
        else:
            after_the_answer(partial(sessions.tell_every_client, payload))


def pass_for(
    agent: Agent, live_sessions: LiveSessions, database: sqlite3.Connection
) -> Callable[[float], int]:
    """Build a pass callback for `own_work._recovery_upkeep`: delivers Teammate-owned routine runs,
    curated ambient Primary findings/briefs, and Teammate-delegated Atlas Code outcomes."""
    return lambda now: (
        deliver(agent, live_sessions, database, now=now)
        + primary_proactivity.deliver(agent, live_sessions, database, now=now)
        + teammate_code_sessions.deliver(agent, live_sessions, database, now=now)
    )


def deliver(
    agent: Agent,
    live_sessions: LiveSessions,
    database: sqlite3.Connection,
    *,
    now: float,
) -> int:
    """Deliver non-silent, failed, waiting, and stuck Teammate-owned routine runs into the owning
    Teammate's persistent chat.

    Silent runs (`quiet=1` or empty output with no deliverables or waiting items) stay quiet and
    never wake the Teammate. Non-silent, failed, waiting, and stuck runs move pending approval
    cards onto the owning Teammate's chat session and wake that Teammate once with a
    `[BackgroundTaskCompletion]` note. Returns the number of runs delivered."""
    delivered = 0
    for candidate in _candidates(database):
        if _deliver_one(agent, live_sessions, database, candidate, now=now):
            delivered += 1
    for stuck in _stuck_candidates(database):
        if _deliver_stuck(agent, live_sessions, database, stuck, now=now):
            delivered += 1
    return delivered


def _candidates(database: sqlite3.Connection) -> list[_Candidate]:
    """The runs to look at, oldest first. A finished quiet or muted run with nothing waiting on the
    user has nothing to say, and a month of them is kept, so the query leaves those out."""
    rows = database.execute(
        "SELECT c.task_id, c.routine_id, r.name, r.teammate_id, COALESCE(r.muted, 0), "
        "t.status, t.result, c.title, c.communication, c.your_move, "
        "rs.reason, rs.fix, rs.connector, rs.question, rs.stuck_at "
        "FROM execution_cards c "
        "JOIN tasks t ON t.id = c.task_id "
        "JOIN routines r ON r.id = c.routine_id "
        "LEFT JOIN routine_progress p ON p.task_id = c.task_id "
        "LEFT JOIN routine_stuck rs ON rs.routine_id = c.routine_id "
        "AND (rs.task_id = c.task_id OR rs.task_id IS NULL) "
        "WHERE c.origin_kind = 'routine' "
        "AND c.shown_at IS NULL "
        "AND r.teammate_id IS NOT NULL "
        "AND r.deleted = 0 "
        "AND r.id NOT LIKE 'brief:%' "
        "AND t.toolset != 'routine_dry_run' "
        "AND t.status IN ('completed', 'waiting', 'failed') "
        "AND (t.status != 'completed' "
        "OR (COALESCE(p.quiet, 0) = 0 AND COALESCE(r.muted, 0) = 0) "
        "OR rs.routine_id IS NOT NULL "
        "OR c.routine_id IN (SELECT routine FROM login_cards WHERE signed_in_at IS NULL) "
        f"OR c.task_id IN ({_WAITING_CARDS})) "
        "ORDER BY c.scheduled_at ASC, c.rowid ASC"
    ).fetchall()
    out: list[_Candidate] = []
    for row in rows:
        task_id = str(row[0])
        routine_id = str(row[1])
        routine_name = str(row[2])
        teammate_id = str(row[3])
        stuck = (
            _StuckInfo(
                routine_id=routine_id,
                routine_name=routine_name,
                teammate_id=teammate_id,
                task_id=task_id,
                reason=str(row[10]),
                fix=cast(routine_stuck.Fix, str(row[11])),
                connector=str(row[12]) if row[12] is not None else None,
                question=str(row[13]) if row[13] is not None else None,
                stuck_at=float(row[14]),
            )
            if row[10] is not None and row[11] is not None and row[14] is not None
            else None
        )
        out.append(
            _Candidate(
                task_id=task_id,
                routine_id=routine_id,
                routine_name=routine_name,
                teammate_id=teammate_id,
                muted=bool(row[4]),
                status=cast(_CandidateStatus, str(row[5])),
                result=str(row[6] or ""),
                title=str(row[7] or ""),
                communication=str(row[8]) if row[8] is not None else None,
                your_move=str(row[9] or ""),
                stuck=stuck,
            )
        )
    return out


def _stuck_candidates(database: sqlite3.Connection) -> list[_StuckInfo]:
    rows = database.execute(
        "SELECT rs.routine_id, r.name, r.teammate_id, rs.task_id, rs.reason, rs.fix, "
        "rs.connector, rs.question, rs.stuck_at "
        "FROM routine_stuck rs "
        "JOIN routines r ON r.id = rs.routine_id "
        "WHERE r.teammate_id IS NOT NULL "
        "AND r.deleted = 0 "
        "AND r.id NOT LIKE 'brief:%' "
        "ORDER BY rs.stuck_at ASC, rs.rowid ASC"
    ).fetchall()
    return [
        _StuckInfo(
            routine_id=str(row[0]),
            routine_name=str(row[1]),
            teammate_id=str(row[2]),
            task_id=str(row[3]) if row[3] is not None else None,
            reason=str(row[4] or ""),
            fix=cast(routine_stuck.Fix, str(row[5])),
            connector=str(row[6]) if row[6] is not None else None,
            question=str(row[7]) if row[7] is not None else None,
            stuck_at=float(row[8]),
        )
        for row in rows
    ]


def _pending_questions(database: sqlite3.Connection, task_id: str) -> list[tuple[str, str]]:
    rows = database.execute(
        _FAMILY_CTE + "SELECT id, instruction FROM tasks "
        "WHERE id IN (SELECT id FROM family) AND status = 'waiting' "
        "AND wait_reason = 'answer' AND superseded = 0 ORDER BY updated_at ASC, rowid ASC",
        (task_id, task_id),
    ).fetchall()
    out: list[tuple[str, str]] = []
    for q_task_id, instruction in rows:
        tid = str(q_task_id)
        newest = question_steps.newest(database, tid)
        asked = question_steps.questions_asked(newest[1]) if newest else None
        q_id = newest[0] if newest else tid
        prompt = "; ".join(q.question for q in asked) if asked else str(instruction or "").strip()
        token = f"(task_id: {tid}, id: {q_id})"
        out.append((token, f"- [question] {prompt or 'Question waiting'} {token}"))
    return out


def _pending_login_cards(database: sqlite3.Connection, routine_id: str) -> list[tuple[str, str]]:
    rows = database.execute(
        "SELECT l.task_id, l.origin, l.address FROM login_cards l "
        "JOIN tasks t ON t.id = l.task_id "
        "JOIN execution_cards ec ON ec.task_id = l.task_id "
        "WHERE l.routine = ? AND l.signed_in_at IS NULL AND ec.visible = 1 "
        "AND t.status IN ('ready', 'running', 'waiting') "
        "ORDER BY l.left_at ASC, l.rowid ASC",
        (routine_id,),
    ).fetchall()
    return [
        (f"(task_id: {row[0]})", f"- [login] Sign in to {row[1]} ({row[2]}) (task_id: {row[0]})")
        for row in rows
    ]


def _pending_connect_cards(database: sqlite3.Connection, task_id: str) -> list[tuple[str, str]]:
    rows = database.execute(
        _FAMILY_CTE + "SELECT id, connector, why FROM connect_cards "
        "WHERE state = 'waiting' AND (task_id IN (SELECT id FROM family) "
        "OR session_id IN (SELECT session_id FROM family)) "
        "ORDER BY asked_at ASC, rowid ASC",
        (task_id, task_id),
    ).fetchall()
    return [
        (f"(card_id: {row[0]})", f"- [connect] Connect {row[1]}: {row[2]} (card_id: {row[0]})")
        for row in rows
    ]


def _waiting_already_woken(
    database: sqlite3.Connection, session_id: str, task_id: str, tokens: list[str]
) -> bool:
    if not tokens:
        return False
    rows = database.execute(
        "SELECT content FROM messages WHERE session_id = ? AND role = 'user' "
        "AND instr(content, '[BackgroundTaskCompletion]') > 0 "
        "AND instr(content, ?) > 0",
        (session_id, f"task_id: {task_id}"),
    ).fetchall()
    if not rows:
        return False
    prior = "\n".join(str(row[0]) for row in rows)
    return all(token in prior for token in tokens)


def _stuck_marker(stuck: _StuckInfo) -> str:
    return (
        f"Stuck (routine_id: {stuck.routine_id}, "
        f"task_id: {stuck.task_id or 'none'}, fix: {stuck.fix})"
    )


def _stuck_already_woken(database: sqlite3.Connection, session_id: str, stuck: _StuckInfo) -> bool:
    marker = _stuck_marker(stuck)
    return (
        database.execute(
            "SELECT 1 FROM messages WHERE session_id = ? AND role = 'user' "
            "AND instr(content, ?) > 0 LIMIT 1",
            (session_id, marker),
        ).fetchone()
        is not None
    )


@dataclass(frozen=True)
class _PendingState:
    approval_ids: list[str]
    question_lines: list[str]
    login_lines: list[str]
    connect_lines: list[str]
    waits_on_user: bool
    waiting_tokens: list[str]


def _collect_pending(database: sqlite3.Connection, candidate: _Candidate) -> _PendingState:
    approval_ids = execution_cards.waiting_cards(database, candidate.task_id)
    question_items = _pending_questions(database, candidate.task_id)
    login_items = _pending_login_cards(database, candidate.routine_id)
    connect_items = _pending_connect_cards(database, candidate.task_id)
    question_lines = [line for _, line in question_items]
    login_lines = [line for _, line in login_items]
    connect_lines = [line for _, line in connect_items]
    waits_on_user = (
        execution_cards.waits_on_rep(database, candidate.task_id)
        or bool(approval_ids)
        or bool(question_lines)
        or bool(login_lines)
        or bool(connect_lines)
        or candidate.stuck is not None
    )
    tokens: list[str] = []
    if candidate.status == "waiting":
        tokens = [
            *(f"(id: {cid})" for cid in approval_ids),
            *(token for token, _ in question_items),
            *(token for token, _ in login_items),
            *(token for token, _ in connect_items),
        ]
        if candidate.stuck is not None:
            tokens.append(_stuck_marker(candidate.stuck))
        if not tokens:
            tokens.append("is waiting on the user.")
    return _PendingState(
        approval_ids=approval_ids,
        question_lines=question_lines,
        login_lines=login_lines,
        connect_lines=connect_lines,
        waits_on_user=waits_on_user,
        waiting_tokens=tokens,
    )


def _claim_delivery(
    database: sqlite3.Connection,
    candidate: _Candidate,
    owner_session_id: str,
    waiting_tokens: list[str],
    now: float,
) -> bool:
    if candidate.status == "waiting":
        return not _waiting_already_woken(
            database, owner_session_id, candidate.task_id, waiting_tokens
        )
    return (
        database.execute(
            "UPDATE execution_cards SET shown_at = ? WHERE task_id = ? AND shown_at IS NULL",
            (now, candidate.task_id),
        ).rowcount
        > 0
    )


def _move_pending_approvals(
    database: sqlite3.Connection, approval_ids: list[str], owner_session_id: str
) -> tuple[list[str], list[str]]:
    moved_ids: list[str] = []
    summaries: list[str] = []
    for card_id in approval_ids:
        card = approvals.find_card(database, card_id)
        if card is None:
            continue
        if card.session_id != owner_session_id:
            approvals.move_to_session(database, card_id, owner_session_id)
            moved_ids.append(card_id)
        summaries.append(f"- [{card.kind}] {card.summary} (id: {card.id})")
    return moved_ids, summaries


def _deliver_one(
    agent: Agent,
    live_sessions: LiveSessions,
    database: sqlite3.Connection,
    candidate: _Candidate,
    *,
    now: float,
) -> bool:
    owner = teammates.get_teammate(database, candidate.teammate_id)
    if owner is None:
        return False

    pending = _collect_pending(database, candidate)
    if candidate.status == "waiting" and (
        not pending.waits_on_user
        or _waiting_already_woken(
            database, owner.session_id, candidate.task_id, pending.waiting_tokens
        )
    ):
        return False

    quiet = routine_memory.is_quiet(database, candidate.task_id)
    has_deliverable = execution_cards.has_deliverable(database, candidate.task_id)
    summary = (candidate.communication or candidate.result or "").strip()
    if (
        candidate.status != "failed"
        and not pending.waits_on_user
        and (quiet or candidate.muted or (not summary and not has_deliverable))
    ):
        return False

    paused_outcome = teammate_outcomes.check_budget_pause(database, owner.id, now=now)
    if paused_outcome is not None:
        frozen_prompt.refresh_if_frozen(database, owner.session_id)
    outcome_line = _outcome_loop_line(database, owner.id)

    with transaction(database):
        if not _claim_delivery(database, candidate, owner.session_id, pending.waiting_tokens, now):
            return False
        routines.bind_teammate(database, candidate.routine_id, owner.id, owner.session_id)
        moved_ids, pending_summaries = _move_pending_approvals(
            database, pending.approval_ids, owner.session_id
        )
        waiting = _WaitingContext(
            pending_approvals=pending_summaries,
            pending_questions=pending.question_lines,
            pending_logins=pending.login_lines,
            pending_connects=pending.connect_lines,
        )
        note = _completion_note(
            candidate,
            summary=summary,
            waiting=waiting,
            has_deliverable=has_deliverable,
            outcome_line=outcome_line,
        )
        chat_wakes.own_turn(agent, database, owner.session_id, note, now=now)

    _notify_clients(live_sessions, owner.id, moved_ids=moved_ids)
    return True


def _deliver_stuck(
    agent: Agent,
    live_sessions: LiveSessions,
    database: sqlite3.Connection,
    stuck: _StuckInfo,
    *,
    now: float,
) -> bool:
    owner = teammates.get_teammate(database, stuck.teammate_id)
    if owner is None or _stuck_already_woken(database, owner.session_id, stuck):
        return False

    with transaction(database):
        if _stuck_already_woken(database, owner.session_id, stuck):
            return False
        if stuck.task_id is not None:
            database.execute(
                "UPDATE execution_cards SET shown_at = COALESCE(shown_at, ?) "
                "WHERE task_id = ? AND task_id IN "
                "(SELECT id FROM tasks WHERE status IN ('completed', 'failed'))",
                (now, stuck.task_id),
            )
        routines.bind_teammate(database, stuck.routine_id, owner.id, owner.session_id)
        note = _stuck_note(stuck)
        chat_wakes.own_turn(agent, database, owner.session_id, note, now=now)

    _notify_clients(live_sessions, owner.id, moved_ids=[])
    return True


def _notify_clients(live_sessions: LiveSessions, teammate_id: str, *, moved_ids: list[str]) -> None:
    if moved_ids:
        live_sessions.approvals.updates(moved_ids)
        live_sessions.invalidate_pages("approvals")
    live_sessions.invalidate_pages("chats", "routines")
    live_sessions.tell_every_client(TeammateChangedPayload(teammate_id=teammate_id))


def _stuck_lines(stuck: _StuckInfo) -> list[str]:
    lines = [
        _stuck_marker(stuck),
        f"Reason: {stuck.reason or 'This routine needs your help to continue.'}",
    ]
    if stuck.connector:
        lines.append(f"Connector: {stuck.connector}")
    if stuck.question:
        lines.append(f"Question: {stuck.question}")
    if stuck.fix == "take_over" and stuck.task_id:
        lines.append(
            f"The user can Take Over this routine's browser directly from this chat "
            f"(task_id: {stuck.task_id})."
        )
    return lines


def _stuck_note(stuck: _StuckInfo) -> str:
    task_ref = f", task_id: {stuck.task_id}" if stuck.task_id else ""
    lines = [
        f"[BackgroundTaskCompletion] Your routine “{stuck.routine_name}” "
        f"(routine_id: {stuck.routine_id}{task_ref}) is stuck and needs the user.",
        *_stuck_lines(stuck),
        "Tell the user concisely in this chat what is stuck and how to fix it with "
        "SendToUser (end_turn: true).",
    ]
    return "\n".join(lines)


def _opening_line(candidate: _Candidate) -> str:
    prefix = (
        f"[BackgroundTaskCompletion] Your routine “{candidate.routine_name}” "
        f"(routine_id: {candidate.routine_id}, task_id: {candidate.task_id})"
    )
    if candidate.status == "failed":
        return f"{prefix} failed."
    if candidate.stuck is not None:
        return f"{prefix} is stuck and needs the user."
    if candidate.status == "waiting":
        return f"{prefix} is waiting on the user."
    return f"{prefix} finished."


def _waiting_lines(waiting: _WaitingContext) -> list[str]:
    sections = (
        (
            "Pending approval/draft cards created by this routine are attached directly to this "
            "chat for the user to review:",
            waiting.pending_approvals,
        ),
        ("Pending blocking questions waiting for the user's answer:", waiting.pending_questions),
        ("Pending site sign-in requests:", waiting.pending_logins),
        ("Pending app connection requests:", waiting.pending_connects),
    )
    lines: list[str] = []
    for heading, items in sections:
        if items:
            lines.append(heading)
            lines.extend(items)
    return lines


def _body_lines(candidate: _Candidate, *, summary: str, has_deliverable: bool) -> list[str]:
    lines: list[str] = []
    if candidate.title and candidate.title != candidate.routine_name:
        lines.append(f"Title: {candidate.title}")
    if candidate.status == "failed":
        reason = (summary or "The routine run failed without details.")[:_RESULT_CHARS]
        lines.append(f"Failure reason:\n{reason}")
    elif summary:
        lines.append(f"Result:\n{summary[:_RESULT_CHARS]}")
    elif has_deliverable:
        lines.append("Result: The routine produced a deliverable.")
    if candidate.stuck is not None:
        lines.extend(_stuck_lines(candidate.stuck))
    if candidate.your_move.strip():
        lines.append(f"Suggested next move: {candidate.your_move.strip()}")
    return lines


def _outcome_loop_line(database: sqlite3.Connection, teammate_id: str) -> str:
    active = teammate_outcomes.get_active(database, teammate_id)
    if active is None:
        return ""
    if active.status == "paused_budget":
        cap = f"${active.budget_usd:.2f} USD" if active.budget_usd is not None else "its cap"
        return (
            f"Active Outcome “{active.title}” reached its budget cap ({cap}) and is paused "
            "(paused_budget). Pause autonomous Outcome pushes until the user raises the budget, "
            "and mention the cap clearly in your update."
        )
    if active.status == "running":
        return (
            f"Active Outcome “{active.title}” ({active.metric_name}) is running: record a fresh "
            "reading with TeammateOutcome (action='record_readings') if you measured it, update "
            "ROI task states with set_tasks, and continue working the next highest-ROI task until "
            "the target or budget cap is reached."
        )
    return ""


def _completion_note(
    candidate: _Candidate,
    *,
    summary: str,
    waiting: _WaitingContext,
    has_deliverable: bool,
    outcome_line: str = "",
) -> str:
    closing = (
        "Tell the user concisely in this chat what failed with SendToUser (end_turn: true)."
        if candidate.status == "failed"
        else "Deliver this update concisely to the user in this chat with SendToUser "
        "(end_turn: true)."
    )
    return "\n".join(
        part
        for part in [
            _opening_line(candidate),
            *_body_lines(candidate, summary=summary, has_deliverable=has_deliverable),
            *_waiting_lines(waiting),
            outcome_line,
            closing,
        ]
        if part
    )
