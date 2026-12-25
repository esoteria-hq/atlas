"""Hot-path SQLite index query plans, `financial.placed` equivalence, and single-query `in_play`."""

import sqlite3
from collections.abc import Callable
from typing import get_args

from atlas.store import (
    approvals,
    chat_areas,
    execution_cards,
    financial,
    financial_accounting,
    sessions,
    tasks,
)
from atlas.work_areas import WorkArea

_NOW = 1_800_000_000.0
_WORK_AREAS: tuple[WorkArea, ...] = get_args(WorkArea.__value__)
_LEGACY_BENEFIT_SESSIONS = (
    "SELECT f.outcome_id, a.area, COALESCE(a.session_id, t.session_id) FROM financial_cards f"
    " LEFT JOIN approvals a ON f.card_key = 'approval:' || a.id"
    " LEFT JOIN tasks t ON f.card_key = 'execution:' || t.id"
    " WHERE f.outcome_id IS NOT NULL"
)


def _traced_sql(database: sqlite3.Connection, call: Callable[[], object]) -> list[str]:
    statements: list[str] = []
    database.set_trace_callback(statements.append)
    try:
        call()
    finally:
        database.set_trace_callback(None)
    return statements


def _legacy_placed(database: sqlite3.Connection) -> dict[str, WorkArea]:
    rows = [
        (outcome, own, session)
        for outcome, own, session in database.execute(_LEGACY_BENEFIT_SESSIONS)
    ]
    areas = chat_areas.areas(database, (session for _, _, session in rows if session))
    found: dict[str, WorkArea] = {}
    for outcome, own, session in rows:
        area = own or areas.get(session)
        held = found.get(outcome)
        if area and (held is None or _WORK_AREAS.index(area) < _WORK_AREAS.index(held)):
            found[outcome] = area
    return found


def _make_execution_card(
    db: sqlite3.Connection, session_id: str, instruction: str, title: str
) -> str:
    msg_id = sessions.add_message(
        db, session_id, sessions.Message(role="user", content=instruction), now=_NOW
    )
    task = tasks.begin(
        db,
        session_id=session_id,
        message_id=msg_id,
        instruction=instruction,
        trigger="routine",
        toolset="work",
        owner="test",
        now=_NOW,
    )
    db.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id)"
        " VALUES(?,NULL,?,?,?,?)",
        (task.id, title, _NOW, "event", "observation"),
    )
    execution_cards.communicate(
        db, task.id, title=title, text="Ready", category="grow", reason="done", quiet=False
    )
    return task.id


def test_financial_placed_matches_legacy_join_across_approval_and_execution_cards(
    database_in_memory: sqlite3.Connection,
) -> None:
    db = database_in_memory
    session_areas: tuple[tuple[str, WorkArea], ...] = (
        ("s-sales", "sales"),
        ("s-finance", "finance"),
        ("s-ops", "operations"),
    )
    for session_id, area in session_areas:
        sessions.create_session(db, session_id, source="chat", model="test", now=_NOW)
        chat_areas.place(db, session_id, area)

    own_area_card = approvals.create_card(
        db,
        session_id="s-ops",
        tool_call_id="tc-1",
        connection_id=None,
        account="user@example.test",
        kind="email.send",
        payload={"to": ["a@example.test"], "subject": "Hi", "body": "Body"},
        summary="Send follow-up",
        now=_NOW,
    )
    db.execute("UPDATE approvals SET area='marketing' WHERE id=?", (own_area_card.id,))
    fallback_card = approvals.create_card(
        db,
        session_id="s-finance",
        tool_call_id="tc-2",
        connection_id=None,
        account="user@example.test",
        kind="email.send",
        payload={"to": ["b@example.test"], "subject": "Hi", "body": "Body"},
        summary="Send invoice",
        now=_NOW,
    )
    unlinked_card = approvals.create_card(
        db,
        session_id="s-ops",
        tool_call_id="tc-3",
        connection_id=None,
        account="user@example.test",
        kind="email.send",
        payload={"to": ["c@example.test"], "subject": "Hi", "body": "Body"},
        summary="Unvalued",
        now=_NOW,
    )
    task_id = _make_execution_card(db, "s-sales", "Close deal", "Close deal")

    for outcome_id in ("o-own", "o-fallback", "o-exec", "o-shared"):
        db.execute(
            "INSERT INTO financial_outcomes(id,identity,assessment,amount_cents,aggregate_cents,"
            "currency,book,updated_at) VALUES(?,?,'{}',10000,10000,'USD','grow',?)",
            (outcome_id, outcome_id, _NOW),
        )
    db.execute(
        "UPDATE financial_cards SET outcome_id='o-own' WHERE card_key=?",
        (f"approval:{own_area_card.id}",),
    )
    db.execute(
        "UPDATE financial_cards SET outcome_id='o-fallback' WHERE card_key=?",
        (f"approval:{fallback_card.id}",),
    )
    db.execute(
        "UPDATE financial_cards SET outcome_id='o-exec' WHERE card_key=?",
        (f"execution:{task_id}",),
    )
    # Multi-card outcome: operations + sales -> sales wins because it precedes operations.
    shared_approval = approvals.create_card(
        db,
        session_id="s-ops",
        tool_call_id="tc-4",
        connection_id=None,
        account="user@example.test",
        kind="email.send",
        payload={"to": ["d@example.test"], "subject": "Hi", "body": "Body"},
        summary="Ops card",
        now=_NOW,
    )
    db.execute("UPDATE approvals SET area='operations' WHERE id=?", (shared_approval.id,))
    shared_task_id = _make_execution_card(db, "s-sales", "Sales work", "Sales work")
    db.execute(
        "UPDATE financial_cards SET outcome_id='o-shared' WHERE card_key IN (?, ?)",
        (f"approval:{shared_approval.id}", f"execution:{shared_task_id}"),
    )
    assert db.execute(
        "SELECT outcome_id FROM financial_cards WHERE card_key=?",
        (f"approval:{unlinked_card.id}",),
    ).fetchone() == (None,)

    expected = {
        "o-own": "marketing",
        "o-fallback": "finance",
        "o-exec": "sales",
        "o-shared": "sales",
    }
    assert financial.placed(db) == expected
    assert financial.placed(db) == _legacy_placed(db)


def test_in_play_runs_in_one_sql_query(database_in_memory: sqlite3.Connection) -> None:
    db = database_in_memory
    sessions.create_session(db, "s1", source="chat", model="test", now=_NOW)
    card = approvals.create_card(
        db,
        session_id="s1",
        tool_call_id="tc-in-play",
        connection_id=None,
        account="user@example.test",
        kind="email.send",
        payload={"to": ["a@example.test"], "subject": "Hi", "body": "Body"},
        summary="Offer",
        now=_NOW,
    )
    db.execute(
        "INSERT INTO financial_outcomes(id,identity,assessment,amount_cents,aggregate_cents,"
        "currency,book,updated_at) VALUES('o-live','id-live','{}',50000,50000,'USD','grow',?)",
        (_NOW,),
    )
    db.execute(
        "UPDATE financial_cards SET state='assessed',outcome_id='o-live' WHERE card_key=?",
        (f"approval:{card.id}",),
    )

    result: dict[str, financial_accounting.InPlay] = {}

    def run() -> None:
        nonlocal result
        result = financial_accounting.in_play(db)

    executed = _traced_sql(db, run)
    assert len(executed) == 1, executed
    assert result == {"o-live": financial_accounting.InPlay("grow", "USD", 50_000)}
