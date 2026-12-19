"""Teammate routine failure/stuck/question delivery, approval attribution, `teammate.attention`,
live `TeammateView` status fields, and Primary Atlas proactive routing."""

from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas.store import (
    action_reviews,
    approvals,
    comebacks,
    connect_cards,
    db,
    execution_cards,
    login_cards,
    open_items,
    routine_stuck,
    sessions,
    tasks,
    teammates,
)
from atlas.store.comebacks import Comeback, Hold, WakeUp
from atlas.store.db import transaction
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import engine_acted
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until

NOW = 1_797_600_000.0


def _request_text(request: dict[str, Any]) -> str:
    return json.dumps(request, ensure_ascii=False)


def _has_text(needle: str) -> Callable[[dict[str, Any]], bool]:
    return lambda req: needle in _request_text(req)


def _seed_routine_task(
    database: Any,
    *,
    routine_id: str,
    title: str,
    status: str,
    now: float,
    result: str = "",
    wait_reason: str | None = None,
) -> tasks.Task:
    session_id = f"sess-{routine_id}-{int(now)}"
    sessions.create_session(database, session_id, source="event", model="gpt-5.6-luna", now=now)
    msg_id = sessions.add_message(
        database, session_id, sessions.Message("user", f"Run {title}"), now=now
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction=f"Run {title}",
        trigger="event",
        toolset="routine",
        owner="test-owner",
        now=now,
    )
    with transaction(database):
        database.execute(
            "INSERT INTO execution_cards(task_id, routine_id, title, scheduled_at, origin_kind) "
            "VALUES(?, ?, ?, ?, 'routine')",
            (task.id, routine_id, title, now),
        )
        if status == "failed":
            tasks.fail(database, task.id, result, now=now)
        elif status != "running":
            database.execute(
                "UPDATE tasks SET status = ?, wait_reason = ?, result = ?, owner = NULL, "
                "lease_until = 0, updated_at = ? WHERE id = ?",
                (status, wait_reason, result, now, task.id),
            )
    found = tasks.find(database, task.id)
    assert found is not None
    return found


def _create_maya_routines(rpc: Rpc) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    maya = rpc.call(
        "teammate.create",
        {"request_key": "tm-maya-fail-stuck", "name": "Maya", "label": "Sales"},
    )["teammate"]
    failing = rpc.call(
        "routine.save",
        {
            "request_key": "save-fail-routine",
            "name": "Pipeline sync",
            "instruction": "Sync deals from CRM.",
            "trigger": {"kind": "schedule", "cron": "0 8 * * *"},
            "teammate_id": maya["id"],
        },
    )["routine"]
    portal = rpc.call(
        "routine.save",
        {
            "request_key": "save-stuck-routine",
            "name": "Portal export",
            "instruction": "Export renewals from customer portal.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
            "teammate_id": maya["id"],
        },
    )["routine"]
    return maya, failing, portal


def _assert_stuck_attention_and_clear(
    rpc: Rpc,
    maya: dict[str, Any],
    portal: dict[str, Any],
    stuck_task_id: str,
) -> None:
    attention = rpc.call("teammate.attention")["items"]
    assert len(attention) == 1
    item = attention[0]
    assert item["kind"] == "stuck_routine"
    assert item["teammate_id"] == maya["id"]
    assert item["teammate_name"] == "Maya"
    assert item["teammate_label"] == "Sales"
    assert item["teammate_session_id"] == maya["session_id"]
    assert item["routine_id"] == portal["id"]
    assert item["task_id"] == stuck_task_id
    assert item["title"] == "Portal export"
    assert item["summary"] == "Portal session expired"
    assert item["fix"] == "take_over"
    assert rpc.call("teammate.get", {"id": maya["id"]})["teammate"]["waiting_count"] == 1

    with closing(db.connect()) as database, transaction(database):
        assert routine_stuck.clear(database, portal["id"])

    assert rpc.call("teammate.attention", {"teammate_id": maya["id"]})["items"] == []
    assert rpc.call("teammate.get", {"id": maya["id"]})["teammate"]["waiting_count"] == 0


def test_failed_and_stuck_teammate_routines_wake_once_and_appear_in_attention(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    maya, failing, portal = _create_maya_routines(rpc)
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "type": "text",
                "content": "Pipeline sync failed because CRM returned 503.",
                "end_turn": True,
            },
        ),
        when=_has_text("Pipeline sync"),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "type": "text",
                "content": "Portal export is stuck; please take over sign-in.",
                "end_turn": True,
            },
        ),
        when=_has_text("Portal export"),
    )

    with closing(db.connect()) as database:
        failed_task = _seed_routine_task(
            database,
            routine_id=failing["id"],
            title="Pipeline sync",
            status="failed",
            result="CRM API returned 503",
            now=NOW,
        )

    until(
        lambda: any(
            "CRM returned 503" in m["text"]
            for m in rpc.call("session.history", {"session_id": maya["session_id"]})["messages"]
        )
    )
    engine_acted(fake_openai)
    assert rpc.call("execution.list")["cards"] == []

    fail_wakes = [
        req
        for req in fake_openai.requests
        if "[BackgroundTaskCompletion]" in _request_text(req)
        and failed_task.id in _request_text(req)
    ]
    assert len(fail_wakes) == 1
    assert "CRM API returned 503" in _request_text(fail_wakes[0])

    with closing(db.connect()) as database:
        card = execution_cards.find(database, failed_task.id)
        assert card is not None and card.shown_at is not None
        stuck_task = _seed_routine_task(
            database,
            routine_id=portal["id"],
            title="Portal export",
            status="waiting",
            wait_reason="sign-in",
            now=NOW + 10,
        )
        with transaction(database):
            routine_stuck.stick(
                database,
                portal["id"],
                stuck_task.id,
                routine_stuck.Stuck(
                    reason="Portal session expired",
                    fix="take_over",
                    connector=None,
                ),
                now=NOW + 15,
            )

    until(
        lambda: any(
            "Portal export is stuck" in m["text"]
            for m in rpc.call("session.history", {"session_id": maya["session_id"]})["messages"]
        )
    )
    engine_acted(fake_openai)

    stuck_wakes = [
        req
        for req in fake_openai.requests
        if "[BackgroundTaskCompletion]" in _request_text(req)
        and stuck_task.id in _request_text(req)
    ]
    assert len(stuck_wakes) == 1
    stuck_prompt = _request_text(stuck_wakes[0])
    assert "Portal session expired" in stuck_prompt
    assert "take_over" in stuck_prompt
    assert stuck_task.id in stuck_prompt
    _assert_stuck_attention_and_clear(rpc, maya, portal, stuck_task.id)


def test_waiting_question_login_and_connect_cards_wake_teammate_and_surface_attention(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    maya = rpc.call(
        "teammate.create",
        {"request_key": "tm-maya-q", "name": "Maya", "label": "Ops"},
    )["teammate"]
    routine = rpc.call(
        "routine.save",
        {
            "request_key": "save-maya-q-routine",
            "name": "Vendor onboarding",
            "instruction": "Onboard new vendor accounts.",
            "trigger": {"kind": "schedule", "cron": "0 10 * * *"},
            "teammate_id": maya["id"],
        },
    )["routine"]

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Vendor onboarding needs your input.", "end_turn": True},
        ),
        when=_has_text("Vendor onboarding"),
    )

    with closing(db.connect()) as database:
        waiting_task = _seed_routine_task(
            database,
            routine_id=routine["id"],
            title="Vendor onboarding",
            status="running",
            wait_reason=None,
            now=NOW,
        )
        with transaction(database):
            database.execute(
                "INSERT INTO task_steps(task_id, call_id, name, arguments, status, output) "
                "VALUES(?, 'call-q-1', 'AskUserQuestion', ?, 'completed', '')",
                (
                    waiting_task.id,
                    json.dumps(
                        {
                            "questions": [
                                {
                                    "question": "Which cost center should this vendor use?",
                                    "options": ["Engineering", "Operations"],
                                }
                            ]
                        }
                    ),
                ),
            )
        connect_cards.ask(
            database,
            session_id=waiting_task.session_id,
            tool_call_id="call-conn-1",
            connector="hubspot",
            why="Sync vendor record to HubSpot",
            task_id=waiting_task.id,
            now=NOW,
        )
        login_cards.leave(database, waiting_task, "https://vendors.acme.test/login", now=NOW)
        with transaction(database):
            database.execute(
                "UPDATE tasks SET status = 'waiting', wait_reason = 'answer' WHERE id = ?",
                (waiting_task.id,),
            )

    until(
        lambda: any(
            "Vendor onboarding needs your input" in m["text"]
            for m in rpc.call("session.history", {"session_id": maya["session_id"]})["messages"]
        )
    )
    engine_acted(fake_openai)

    wakes = [
        req
        for req in fake_openai.requests
        if "[BackgroundTaskCompletion]" in _request_text(req)
        and waiting_task.id in _request_text(req)
    ]
    assert len(wakes) == 1
    prompt = _request_text(wakes[0])
    assert "Which cost center should this vendor use?" in prompt
    assert "vendors.acme.test" in prompt
    assert "hubspot" in prompt

    attention = rpc.call("teammate.attention", {"teammate_id": maya["id"]})["items"]
    by_kind = {item["kind"]: item for item in attention}
    assert set(by_kind) == {"question", "connect", "login"}
    assert by_kind["question"]["question_id"] == "call-q-1"
    assert by_kind["question"]["task_id"] == waiting_task.id
    assert by_kind["question"]["title"] == "Which cost center should this vendor use?"
    assert by_kind["question"]["teammate_id"] == maya["id"]
    assert by_kind["connect"]["connector"] == "hubspot"
    assert by_kind["login"]["origin"] == "https://vendors.acme.test"
    assert rpc.call("teammate.get", {"id": maya["id"]})["teammate"]["waiting_count"] == 3


def _seed_unmoved_routine_card(routine_id: str) -> None:
    with closing(db.connect()) as database:
        routine_task = _seed_routine_task(
            database,
            routine_id=routine_id,
            title="Renewal follow-up",
            status="completed",
            now=NOW + 50,
        )
        with transaction(database):
            database.execute(
                "UPDATE execution_cards SET shown_at = ? WHERE task_id = ?",
                (NOW + 50, routine_task.id),
            )
        routine_card = approvals.create_card(
            database,
            session_id=routine_task.session_id,
            tool_call_id="call-routine-unmoved",
            connection_id=None,
            account="user@example.com",
            kind="email.send",
            payload={
                "to": ["pat@acme.example"],
                "subject": "Routine unmoved draft",
                "body": "Still on routine task session.",
            },
            summary="Email to pat@acme.example: Routine unmoved draft",
            now=NOW + 51,
        )
        with transaction(database):
            action_reviews.bind(database, routine_card.id, routine_task)


def _draft_email_cards(
    fake_openai: FakeOpenAI, rpc: Rpc, maya_session_id: str, direct_id: str
) -> None:
    fake_openai.reply(
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "to": ["alex@acme.example"],
                "subject": "Maya renewal check-in",
                "body": "Checking in on Q4 renewal.",
            },
            call_id="call-maya-draft",
        ),
        when=_has_text("Draft a renewal check-in to Alex"),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Prepared the email draft for Alex.", "end_turn": True},
        ),
        when=_has_text("call-maya-draft"),
    )
    rpc.call("session.resume", {"session_id": maya_session_id})
    rpc.submit(maya_session_id, "Draft a renewal check-in to Alex.")

    fake_openai.reply(
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "to": ["sam@example.com"],
                "subject": "Direct chat hello",
                "body": "Quick note from direct chat.",
            },
            call_id="call-direct-draft",
        ),
        when=_has_text("Draft a quick email to Sam"),
    )
    fake_openai.reply("Prepared draft to Sam.", when=_has_text("call-direct-draft"))
    rpc.submit(direct_id, "Draft a quick email to Sam.")


def test_approval_card_teammate_attribution_attention_and_live_clearing(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, browser: TestClient, rpc: Rpc
) -> None:
    connect_google(rpc, browser, fake_google, "user@example.com")
    maya = rpc.call(
        "teammate.create",
        {"request_key": "tm-maya-appr", "name": "Maya", "label": "Sales"},
    )["teammate"]
    direct_id = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    routine = rpc.call(
        "routine.save",
        {
            "request_key": "save-maya-appr-routine",
            "name": "Renewal follow-up",
            "instruction": "Draft follow-up emails.",
            "trigger": {"kind": "schedule", "cron": "0 8 * * *"},
            "teammate_id": maya["id"],
        },
    )["routine"]
    _draft_email_cards(fake_openai, rpc, maya["session_id"], direct_id)
    _seed_unmoved_routine_card(routine["id"])

    listed_cards = {c["summary"]: c for c in rpc.call("approval.list")["cards"]}
    maya_card = next(c for s, c in listed_cards.items() if "alex@acme.example" in s)
    direct_card = next(c for s, c in listed_cards.items() if "sam@example.com" in s)
    unmoved_card = next(c for s, c in listed_cards.items() if "pat@acme.example" in s)

    expected_tm = {
        "id": maya["id"],
        "name": "Maya",
        "label": "Sales",
        "session_id": maya["session_id"],
    }
    assert maya_card["place"] == "chat"
    assert maya_card["teammate"] == expected_tm
    assert direct_card["place"] == "chat"
    assert direct_card["teammate"] is None
    assert unmoved_card["teammate"] == expected_tm

    attention = rpc.call("teammate.attention", {"teammate_id": maya["id"]})["items"]
    assert {item["card_id"] for item in attention if item["kind"] == "approval"} == {
        maya_card["id"],
        unmoved_card["id"],
    }
    assert rpc.call("teammate.get", {"id": maya["id"]})["teammate"]["waiting_count"] == 2

    rpc.call(
        "approval.decide",
        {
            "approval_id": maya_card["id"],
            "expected_revision": maya_card["content_revision"],
            "decision": "dismiss",
        },
    )
    after_first = rpc.call("teammate.attention", {"teammate_id": maya["id"]})["items"]
    assert [item["card_id"] for item in after_first] == [unmoved_card["id"]]
    assert rpc.call("teammate.get", {"id": maya["id"]})["teammate"]["waiting_count"] == 1

    rpc.call(
        "approval.decide",
        {
            "approval_id": unmoved_card["id"],
            "expected_revision": unmoved_card["content_revision"],
            "decision": "dismiss",
        },
    )
    assert rpc.call("teammate.attention", {"teammate_id": maya["id"]})["items"] == []
    assert rpc.call("teammate.get", {"id": maya["id"]})["teammate"]["waiting_count"] == 0


def test_teammate_live_status_working_waiting_and_last_activity(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    maya = rpc.call(
        "teammate.create",
        {"request_key": "tm-maya-status", "name": "Maya", "label": "Finance"},
    )["teammate"]
    assert maya["working"] is False
    assert maya["waiting_count"] == 0
    assert maya["last_activity_at"] is not None

    routine = rpc.call(
        "routine.save",
        {
            "request_key": "save-maya-status-routine",
            "name": "Ledger monitor",
            "instruction": "Check billing variance.",
            "trigger": {"kind": "schedule", "cron": "0 7 * * *"},
            "teammate_id": maya["id"],
        },
    )["routine"]
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "type": "text",
                "content": "Ledger monitor needs Stripe reconnected.",
                "end_turn": True,
            },
        ),
        when=_has_text("Ledger monitor"),
    )

    later = maya["last_activity_at"] + 3600.0
    with closing(db.connect()) as database:
        running_task = _seed_routine_task(
            database,
            routine_id=routine["id"],
            title="Ledger monitor",
            status="running",
            now=later,
        )

    during_list = {m["id"]: m for m in rpc.call("teammate.list")["teammates"]}
    assert during_list[maya["id"]]["working"] is True
    assert rpc.call("teammate.get", {"id": maya["id"]})["teammate"]["working"] is True

    finished_at = later + 120.0
    with closing(db.connect()) as database, transaction(database):
        database.execute(
            "UPDATE tasks SET status = 'completed', owner = NULL, lease_until = 0, "
            "updated_at = ? WHERE id = ?",
            (finished_at, running_task.id),
        )
        database.execute(
            "UPDATE execution_cards SET shown_at = ? WHERE task_id = ?",
            (finished_at, running_task.id),
        )
        routine_stuck.stick(
            database,
            routine["id"],
            running_task.id,
            routine_stuck.Stuck(
                reason="Ledger connection expired", fix="connect", connector="stripe"
            ),
            now=finished_at,
        )

    until(
        lambda: any(
            "Stripe reconnected" in m["text"]
            for m in rpc.call("session.history", {"session_id": maya["session_id"]})["messages"]
        )
    )
    engine_acted(fake_openai)

    after_get = rpc.call("teammate.get", {"id": maya["id"]})["teammate"]
    assert after_get["working"] is False
    assert after_get["waiting_count"] == 1
    assert after_get["last_activity_at"] == finished_at
    assert len(rpc.call("teammate.attention", {"teammate_id": maya["id"]})["items"]) == 1


def test_unowned_open_item_preserves_wakeup_without_teammates_and_routes_to_primary() -> None:
    goal = {
        "goal_key": "q4-vendor-quote",
        "text": "Follow up on the Q4 vendor quote.",
        "done_when": "Vendor quote is approved or dropped.",
        "next": "Check if the vendor replied.",
        "waiting_on": "them",
        "check_at": NOW + 60.0,
    }
    with closing(db.connect()) as database:
        assert teammates.get_primary(database) is None
        item = open_items.add(database, dict(goal), evidence="Seen.", task_id="", now=NOW)
        assert comebacks.destination(database, item) == WakeUp()

        primary = teammates.ensure_primary(database, now=NOW)
        assert comebacks.destination(database, item) == Comeback(primary.session_id)

        msg_id = sessions.add_message(
            database, primary.session_id, sessions.Message("user", "Hold check"), now=NOW
        )
        busy_task = tasks.begin(
            database,
            session_id=primary.session_id,
            message_id=msg_id,
            instruction="Hold check",
            trigger="chat",
            toolset="chat",
            owner="test-owner",
            now=NOW,
        )
        assert isinstance(comebacks.destination(database, item), Hold)
        assert tasks.finish(database, busy_task, "completed", now=NOW + 1.0)
        assert comebacks.destination(database, item) == Comeback(primary.session_id)


def test_due_unowned_open_item_wakes_primary_atlas_session_end_to_end(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    assert primary["is_primary"] is True

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Checked the Q4 vendor quote.", "end_turn": True},
        ),
        when=_has_text("Follow up on the Q4 vendor quote"),
    )

    with closing(db.connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "q4-vendor-quote-e2e",
                "text": "Follow up on the Q4 vendor quote.",
                "done_when": "Vendor quote is approved or dropped.",
                "next": "Check if the vendor replied.",
                "waiting_on": "them",
                "check_at": 1.0,
            },
            evidence="Seen.",
            task_id="",
            now=1.0,
        )
        assert comebacks.destination(database, item) == Comeback(primary["session_id"])

    def _primary_received_comeback() -> bool:
        with closing(db.connect()) as database:
            return any(
                comebacks.item_of(database, t.id) == item.id
                for t in tasks.list_tasks(database, primary["session_id"])
            )

    until(_primary_received_comeback)
    engine_acted(fake_openai)
