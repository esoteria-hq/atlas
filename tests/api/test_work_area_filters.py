"""Server-side area filtering on approval.list, execution.list, trail.list and open_item_list,
plus structured TaskProgressView on task.list for Work Under way cards."""

import json
import uuid
from contextlib import closing

from atlas.api.contracts.tasks import TaskStepView, TaskTodoItemView, TaskTodoPageView
from atlas.api.task_views import progress_of
from atlas.store import (
    approvals,
    chat_areas,
    checkpoints,
    open_item_list,
    open_items,
    sessions,
    task_todos,
    tasks,
)
from atlas.store.db import connect, transaction
from atlas.work_areas import WorkArea
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock


def _session(now: float, area: WorkArea | None, *, source: sessions.Source = "chat") -> str:
    session_id = uuid.uuid4().hex
    with closing(connect()) as database, transaction(database):
        sessions.create_session(database, session_id, source=source, model="gpt", now=now)
        if area is not None:
            chat_areas.place(database, session_id, area)
    return session_id


def _pending_email_card(now: float, session_id: str, subject: str) -> str:
    with closing(connect()) as database, transaction(database):
        card = approvals.create_card(
            database,
            session_id=session_id,
            tool_call_id=f"call-{uuid.uuid4().hex[:8]}",
            kind="email.send",
            connection_id="conn-google",
            account="user@example.com",
            summary=subject,
            payload={
                "to": ["buyer@example.com"],
                "subject": subject,
                "body": "Checking in.",
                "provider": "google",
            },
            now=now,
        )
        return card.id


def _execution_card(
    now: float, session_id: str, title: str, *, open_item_id: str | None = None
) -> str:
    with closing(connect()) as database, transaction(database):
        msg = sessions.add_message(database, session_id, sessions.Message("user", title), now=now)
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=msg,
            instruction=title,
            trigger="event",
            toolset="proactive",
            owner="atlas",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,open_item_id,visible,communication,shown_at)"
            " VALUES(?,NULL,?,?,'event','obs',?,1,?,?)",
            (task.id, title, now, open_item_id, f"{title} summary.", now),
        )
        tasks.finish(database, task, "completed", now=now, result=f"{title} done.")
        return task.id


def test_approval_list_filters_by_area(rpc: Rpc, clock: MovableClock) -> None:
    now = clock().timestamp()
    sales_session = _session(now, "sales")
    finance_session = _session(now, "finance")
    sales_card = _pending_email_card(now, sales_session, "Send Claire the pilot SOW")
    finance_card = _pending_email_card(now + 1, finance_session, "Claim duplicate freight credit")

    all_ids = [c["id"] for c in rpc.call("approval.list")["cards"]]
    assert {sales_card, finance_card}.issubset(all_ids)
    sales_ids = [c["id"] for c in rpc.call("approval.list", {"area": "sales"})["cards"]]
    finance_ids = [c["id"] for c in rpc.call("approval.list", {"area": "finance"})["cards"]]
    assert sales_ids == [sales_card]
    assert finance_ids == [finance_card]


def test_execution_list_filters_by_area(rpc: Rpc, clock: MovableClock) -> None:
    now = clock().timestamp()
    sales_session = _session(now, "sales", source="event")
    ops_session = _session(now, "operations", source="event")
    sales_task = _execution_card(now, sales_session, "Stalled renewal check")
    ops_task = _execution_card(now + 1, ops_session, "Idle seat audit")

    sales_ids = [c["id"] for c in rpc.call("execution.list", {"area": "sales"})["cards"]]
    ops_ids = [c["id"] for c in rpc.call("execution.list", {"area": "operations"})["cards"]]
    assert sales_ids == [sales_task]
    assert ops_ids == [ops_task]


def test_trail_list_filters_by_area_before_pagination(rpc: Rpc, clock: MovableClock) -> None:
    now = clock().timestamp()
    sales_session = _session(now - 500, "sales", source="event")
    ops_session = _session(now, "operations", source="event")
    _execution_card(now - 500, sales_session, "Older sales win")
    for idx in range(5):
        _execution_card(now + idx, ops_session, f"Newer ops check {idx}")

    unfiltered = rpc.call("trail.list", {"limit": 3})
    assert len(unfiltered["records"]) == 3
    assert all(r["area"] == "operations" for r in unfiltered["records"])

    sales_only = rpc.call("trail.list", {"area": "sales", "limit": 3})
    assert len(sales_only["records"]) == 1
    assert sales_only["records"][0]["area"] == "sales"
    assert "Older sales win" in sales_only["records"][0]["text"]


def test_open_item_list_skips_round_session_and_falls_back_to_wakeup_area(
    clock: MovableClock,
) -> None:
    now = clock().timestamp()
    round_session = _session(now, "sales", source="event")
    wake_session = _session(now + 10, "finance", source="event")

    with closing(connect()) as database, transaction(database):
        msg = sessions.add_message(
            database, round_session, sessions.Message("user", "Round"), now=now
        )
        round_task = tasks.begin(
            database,
            session_id=round_session,
            message_id=msg,
            instruction="Hourly round",
            trigger="round",
            toolset="proactive",
            owner="atlas",
            now=now,
        )
        item = open_items.add(
            database,
            {
                "goal_key": "freight-audit-dup",
                "text": "Follow up on duplicate freight credit",
                "done_when": "Credit issued.",
                "waiting_on": "them",
                "people": ["David"],
                "check_at": now + 3600,
                "check_reason": "Check vendor reply",
            },
            evidence="Ramp #8814 vs QuickBooks INV-4092.",
            task_id=round_task.id,
            now=now,
        )

    _execution_card(now + 10, wake_session, "Freight audit wake-up", open_item_id=item.id)

    with closing(connect()) as database:
        finance_items, finance_total = open_item_list.page(
            database, area="finance", offset=0, limit=10
        )
        sales_items, sales_total = open_item_list.page(database, area="sales", offset=0, limit=10)
    assert finance_total == 1
    assert finance_items[0].item.id == item.id
    assert finance_items[0].area == "finance"
    assert sales_total == 0
    assert sales_items == []


def test_progress_of_extracts_connectors_counts_and_tone() -> None:
    todos = TaskTodoPageView(
        revision=1,
        total=6,
        counts={"completed": 4, "in_progress": 1, "pending": 1},
        items=[
            TaskTodoItemView(id="1", text="Draft remaining 2 notes", status="in_progress"),
        ],
        offset=0,
        next_offset=None,
    )
    steps = [
        TaskStepView(
            call_id="c1",
            name="HubSpotSearchDeals",
            doing="Checking HubSpot",
            did="Checked HubSpot",
            status="completed",
            summary="Found 6 deals.",
        ),
        TaskStepView(
            call_id="c2",
            name="GmailDraftEmail",
            doing="Drafting email in Gmail",
            did="Drafted email in Gmail",
            status="started",
            summary="",
        ),
    ]
    progress = progress_of(
        area="sales",
        todos=todos,
        campaigns_list=[],
        steps=steps,
        status_line=None,
    )
    assert progress is not None
    assert progress.done == 4
    assert progress.total == 6
    assert progress.metric_label == "4 of 6"
    assert progress.tone == "grow"
    assert progress.connectors == ["HubSpot", "Mail"]
    assert progress.step == "Drafting email in Gmail"


def test_task_list_returns_structured_progress(rpc: Rpc, clock: MovableClock) -> None:
    now = clock().timestamp()
    session_id = _session(now, "finance")
    with closing(connect()) as database:
        with transaction(database):
            msg = sessions.add_message(
                database, session_id, sessions.Message("user", "Audit duplicate invoices"), now=now
            )
            task = tasks.begin(
                database,
                session_id=session_id,
                message_id=msg,
                instruction="Audit duplicate invoices",
                trigger="chat",
                toolset="chat",
                owner="atlas",
                now=now,
            )
        tasks.start_step(database, task, "s1", "RunFinanceRead", json.dumps({"app": "ramp"}))
        task_todos.update(
            database,
            task,
            [
                {"id": "t1", "text": "Read Ramp receipts", "status": "completed"},
                {"id": "t2", "text": "Match QuickBooks lines", "status": "in_progress"},
            ],
            expected_revision=0,
            instruction_revision=checkpoints.revision(database, task),
            now=now,
            replace=True,
        )

    listed = rpc.call("task.list", {"session_id": session_id, "latest": True})
    assert len(listed["tasks"]) == 1
    progress = listed["tasks"][0]["progress"]
    assert progress is not None
    assert progress["done"] == 1
    assert progress["total"] == 2
    assert progress["tone"] == "save"
    assert progress["metric_label"] == "1 of 2"
    assert "Finance" in progress["connectors"]
