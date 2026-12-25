"""Hot-path SQLite index query plans, `financial.placed` equivalence, and single-query `in_play`."""

import sqlite3
from collections.abc import Callable
from typing import Any, get_args

from atlas.store import (
    approvals,
    chat_areas,
    execution_cards,
    financial,
    financial_accounting,
    session_search,
    sessions,
    tasks,
)
from atlas.store.money_lifecycles import FINANCIAL_CARDS
from atlas.work_areas import WorkArea

_NOW = 1_800_000_000.0
_WORK_AREAS: tuple[WorkArea, ...] = get_args(WorkArea.__value__)
_LEGACY_BENEFIT_SESSIONS = (
    "SELECT f.outcome_id, a.area, COALESCE(a.session_id, t.session_id) FROM financial_cards f"
    " LEFT JOIN approvals a ON f.card_key = 'approval:' || a.id"
    " LEFT JOIN tasks t ON f.card_key = 'execution:' || t.id"
    " WHERE f.outcome_id IS NOT NULL"
)


def _plan(database: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[str]:
    return [row[3] for row in database.execute(f"EXPLAIN QUERY PLAN {sql}", params)]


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


def test_benefit_sessions_uses_indexed_lookups(database_in_memory: sqlite3.Connection) -> None:
    statements = _traced_sql(database_in_memory, lambda: financial.placed(database_in_memory))
    join_sql = next(sql for sql in statements if "FROM financial_cards" in sql)
    plan = _plan(database_in_memory, join_sql)
    joined = "\n".join(plan)

    assert "SEARCH f USING INDEX financial_cards_outcome" in joined
    assert "SEARCH a USING INDEX sqlite_autoindex_approvals_1 (id=?)" in joined
    assert "SEARCH t USING INDEX sqlite_autoindex_tasks_1 (id=?)" in joined
    assert not any(step.startswith("SCAN ") for step in plan), plan


def test_candidate_messages_uses_created_at_index_without_temp_sort(
    database_in_memory: sqlite3.Connection,
) -> None:
    statements = _traced_sql(
        database_in_memory,
        lambda: session_search.candidate_messages(
            database_in_memory, roles=("user", "assistant"), leave_out="current", limit=500
        ),
    )
    assert len(statements) == 1, statements
    plan = _plan(database_in_memory, statements[0])
    joined = "\n".join(plan)

    assert "messages_searchable_created_at" in joined
    assert "USE TEMP B-TREE FOR ORDER BY" not in joined


def test_approvals_waiting_and_dismissed_use_indexes_without_temp_sort(
    database_in_memory: sqlite3.Connection,
) -> None:
    waiting_sql = _traced_sql(
        database_in_memory, lambda: approvals.waiting_cards(database_in_memory)
    )[0]
    waiting_plan = _plan(database_in_memory, waiting_sql)
    assert any("approvals_status_created_at" in step for step in waiting_plan), waiting_plan
    assert not any("USE TEMP B-TREE FOR ORDER BY" in step for step in waiting_plan), waiting_plan

    dismissed_sql = _traced_sql(
        database_in_memory, lambda: approvals.dismissed_since(database_in_memory, since=0.0)
    )[0]
    dismissed_plan = _plan(database_in_memory, dismissed_sql)
    assert any("approvals_status_decided_at" in step for step in dismissed_plan), dismissed_plan
    assert not any("USE TEMP B-TREE FOR ORDER BY" in step for step in dismissed_plan), (
        dismissed_plan
    )


def test_looking_for_what_a_task_sent_never_reads_every_sent_card(
    database_in_memory: sqlite3.Connection,
) -> None:
    [sql] = _traced_sql(
        database_in_memory, lambda: execution_cards.has_deliverable(database_in_memory, "task-1")
    )
    plan = _plan(database_in_memory, sql)
    assert any("approvals USING INDEX approvals_by_session" in step for step in plan), plan


def test_hot_lookup_tables_use_new_indexes(database_in_memory: sqlite3.Connection) -> None:
    followup_plan = _plan(
        database_in_memory,
        "SELECT task_id FROM execution_followups WHERE execution_id = ?",
        ("task-1",),
    )
    assert any("execution_followups_execution" in step for step in followup_plan), followup_plan

    wake_plan = _plan(
        database_in_memory,
        "SELECT MIN(lease_until) FROM task_notifications"
        " WHERE delivered = 0 AND lease_until IS NOT NULL AND lease_until > ?",
        (_NOW,),
    )
    assert any("task_notifications_delivered_lease" in step for step in wake_plan), wake_plan

    settle_plan = _plan(
        database_in_memory,
        "SELECT 1 FROM task_notifications WHERE settlement_checked = 0 LIMIT 1",
    )
    assert any("task_notifications_settlement_checked" in step for step in settle_plan), settle_plan

    due_plan = _plan(
        database_in_memory,
        "SELECT card_key, kind, card_id FROM financial_cards"
        f" WHERE state IN {FINANCIAL_CARDS.sql('due')} AND retry_at <= ?"
        " ORDER BY updated_at, card_key",
        (_NOW,),
    )
    assert any("financial_cards_state_retry" in step for step in due_plan), due_plan

    block_plan = _plan(
        database_in_memory,
        "SELECT id FROM auto_review_blocks WHERE card_id = ?",
        ("card-1",),
    )
    assert any("auto_review_blocks_card" in step for step in block_plan), block_plan

    notes_plan = _plan(
        database_in_memory,
        "SELECT line FROM open_item_notes WHERE item_id = ? AND kind = ? ORDER BY at, key",
        ("item-1", "asked"),
    )
    assert any("open_item_notes_item_kind_at" in step for step in notes_plan), notes_plan
    assert not any("USE TEMP B-TREE FOR ORDER BY" in step for step in notes_plan), notes_plan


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
