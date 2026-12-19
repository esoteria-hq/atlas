"""Regression tests for Teammates backend P0-1..P0-4 and P2-9 fixes."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from contextlib import closing
from typing import Any

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.harness import frozen_prompt
from atlas.harness.chat_instructions import routines_now
from atlas.store import (
    action_reviews,
    approvals,
    connect_cards,
    db,
    execution_cards,
    frozen_prompts,
    login_cards,
    routine_stuck,
    run_kind,
    sessions,
    task_openings,
    tasks,
    teammate_memories,
)
from atlas.store.db import transaction
from tests.api.cloud_computers import name_cloud_computer
from tests.api.loop_passes import engine_acted
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import until

NOW = 1_800_100_000.0
ROUTINES_PROMPT = (
    "Your routines are in the latest <automation_status> reminder; with none, you have none."
)


def _request_text(request: dict[str, Any]) -> str:
    return json.dumps(request, ensure_ascii=False)


def _has_text(needle: str) -> Callable[[dict[str, Any]], bool]:
    return lambda req: needle in _request_text(req)


def _dynamic(name: str, arguments: dict[str, Any], *, call_id: str) -> ToolCall:
    return ToolCall("CallDynamicTool", {"name": name, "arguments": arguments}, call_id=call_id)


def _tool_output(fake_openai: FakeOpenAI, call_id: str) -> dict[str, Any]:
    for request in fake_openai.requests:
        for item in request["input"]:
            if item.get("type") == "function_call_output" and item.get("call_id") == call_id:
                return json.loads(item["output"])
    raise AssertionError(f"No tool output recorded for call_id={call_id!r}")


def _task_status(task_id: str) -> str | None:
    with closing(db.connect()) as database:
        task = tasks.find(database, task_id)
        return task.status if task is not None else None


def _create_pair(rpc: Rpc, tag: str) -> tuple[dict[str, Any], dict[str, Any]]:
    maya = rpc.call(
        "teammate.create", {"request_key": f"{tag}-maya", "name": "Maya", "label": "Sales"}
    )["teammate"]
    devon = rpc.call(
        "teammate.create", {"request_key": f"{tag}-devon", "name": "Devon", "label": "Finance"}
    )["teammate"]
    return maya, devon


def _save_routine(rpc: Rpc, *, key: str, name: str, teammate_id: str) -> dict[str, Any]:
    return rpc.call(
        "routine.save",
        {
            "request_key": key,
            "name": name,
            "instruction": f"Run {name}.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
            "teammate_id": teammate_id,
        },
    )["routine"]


def _seed_routine_task(
    database: Any,
    *,
    routine_id: str,
    title: str,
    status: str,
    wait_reason: str | None = None,
    result: str = "",
    now: float = NOW,
) -> tasks.Task:
    session_id = uuid.uuid4().hex
    with transaction(database):
        sessions.create_session(database, session_id, source="job", model="gpt-6-luna", now=now)
        message_id = sessions.add_message(
            database, session_id, sessions.Message("user", f"Run {title}"), now=now
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=message_id,
            instruction=f"Run {title}",
            trigger="job",
            toolset="routine",
            owner="test",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id, routine_id, title, scheduled_at, "
            "origin_kind, origin_id, visible, communication) "
            "VALUES(?, ?, ?, ?, 'routine', ?, 0, ?)",
            (task.id, routine_id, title, now, routine_id, result or None),
        )
        database.execute(
            "UPDATE tasks SET status = ?, wait_reason = ?, result = ?, owner = NULL, "
            "lease_until = 0, updated_at = ? WHERE id = ?",
            (status, wait_reason, result, now, task.id),
        )
    loaded = tasks.find(database, task.id)
    assert loaded is not None
    return loaded


def _wait_for_history(rpc: Rpc, session_id: str, needle: str) -> list[dict[str, Any]]:
    until(
        lambda: any(
            needle in m["text"]
            for m in rpc.call("session.history", {"session_id": session_id})["messages"]
        )
    )
    return rpc.call("session.history", {"session_id": session_id})["messages"]


def _script_busy_handoff(fake_openai: FakeOpenAI, hold_t1: Hold) -> None:
    fake_openai.reply(
        ToolCall("RecallMemory", {"query": "pipeline"}, call_id="call-maya-t1-recall"),
        when=_has_text("Check my pipeline status"),
    )
    fake_openai.reply(
        hold_t1,
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Pipeline looks healthy for Q3.", "end_turn": True},
            call_id="call-maya-t1-send",
        ),
        when=_has_text("call-maya-t1-recall"),
    )
    fake_openai.reply(
        _dynamic(
            "SendToTeammate",
            {
                "name": "Maya",
                "title": "Invoice check",
                "message": "Please confirm Acme invoice PO-441.",
            },
            call_id="call-devon-handoff",
        ),
        when=_has_text("Ask Maya about PO-441"),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Sent PO-441 question to Maya.", "end_turn": True},
        ),
        when=_has_text("call-devon-handoff"),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Confirmed PO-441 is approved.", "end_turn": True},
        ),
        when=_has_text("Please confirm Acme invoice PO-441."),
    )


def test_send_to_teammate_on_busy_target_preserves_turn_order_and_bubbles(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    maya, devon = _create_pair(rpc, "p01")
    hold_t1 = Hold()
    _script_busy_handoff(fake_openai, hold_t1)

    rpc.call("session.resume", {"session_id": maya["session_id"]})
    rpc.call("session.resume", {"session_id": devon["session_id"]})
    rpc.call(
        "prompt.submit",
        {"session_id": maya["session_id"], "text": "Check my pipeline status"},
    )
    hold_t1.wait_reached()
    rpc.submit(devon["session_id"], "Ask Maya about PO-441")
    hold_t1.release()

    history = _wait_for_history(rpc, maya["session_id"], "Confirmed PO-441 is approved.")
    engine_acted(fake_openai)

    texts = [m["text"] for m in history]
    t1_idx = next(i for i, t in enumerate(texts) if "Pipeline looks healthy for Q3." in t)
    handoff_idx = next(i for i, t in enumerate(texts) if "Please confirm Acme invoice PO-441." in t)
    t2_idx = next(i for i, t in enumerate(texts) if "Confirmed PO-441 is approved." in t)
    assert t1_idx < handoff_idx < t2_idx

    handoff_reqs = [
        req
        for req in fake_openai.requests
        if "[Teammate handoff from Devon" in _request_text(req)
        and "Please confirm Acme invoice PO-441." in _request_text(req)
    ]
    assert handoff_reqs
    items = handoff_reqs[0]["input"]
    for idx, item in enumerate(items):
        if item.get("type") == "function_call":
            next_types = [
                other.get("type")
                for other in items[idx + 1 :]
                if other.get("type") in {"function_call_output", "message"}
            ]
            assert next_types and next_types[0] == "function_call_output"


def test_moved_after_overtaking_moves_queued_handoff_past_overtaking_turn() -> None:
    with closing(db.connect()) as database:
        session_id = uuid.uuid4().hex
        sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
        first_msg = sessions.add_message(
            database, session_id, sessions.Message("user", "First turn"), now=NOW
        )
        t1 = tasks.begin(
            database,
            session_id=session_id,
            message_id=first_msg,
            instruction="First turn",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=NOW,
        )
        handoff_msg = sessions.add_message(
            database,
            session_id,
            sessions.Message(
                "user",
                "Incoming handoff",
                handoff_json=json.dumps({"direction": "incoming", "title": "Check"}),
            ),
            now=NOW + 1,
        )
        t2 = tasks.begin(
            database,
            session_id=session_id,
            message_id=handoff_msg,
            instruction="Incoming handoff",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=NOW + 1,
        )
        answer_msg = sessions.add_message(
            database,
            session_id,
            sessions.Message("assistant", "Done with first turn"),
            now=NOW + 2,
            task_id=t1.id,
        )
        moved = task_openings.moved_after_overtaking(database, t2)
        assert moved.message_id > answer_msg


def _script_first_handoff_then_memory_edit(fake_openai: FakeOpenAI) -> None:
    fake_openai.reply(
        _dynamic(
            "SendToTeammate",
            {
                "name": "Maya",
                "title": "New lead",
                "message": "Inbound request from Globex Corp.",
            },
            call_id="call-p02-send",
        ),
        when=_has_text("Route Globex to Maya"),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Handed Globex off to Maya.", "end_turn": True},
        ),
        when=_has_text("call-p02-send"),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Got Globex from Devon.", "end_turn": True},
        ),
        when=_has_text("Inbound request from Globex Corp."),
    )
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {
                "scope": "teammate",
                "action": "write",
                "memory_kind": "profile",
                "fact": "Globex renewal contact is Dana.",
            },
            call_id="call-p02-write",
        ),
        when=_has_text("Remember Dana is our Globex contact"),
    )
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {
                "scope": "teammate",
                "action": "replace",
                "memory_kind": "profile",
                "old_fact": "Globex renewal contact is Dana.",
                "fact": "Globex renewal contact is Dana Lin.",
            },
            call_id="call-p02-replace",
        ),
        when=_has_text("call-p02-write"),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Updated Dana Lin in my memory.", "end_turn": True},
        ),
        when=_has_text("call-p02-replace"),
    )


def test_brand_new_teammate_woken_first_by_handoff_keeps_users_own_tools_and_full_prompt(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    maya, devon = _create_pair(rpc, "p02")
    _script_first_handoff_then_memory_edit(fake_openai)

    rpc.call("session.resume", {"session_id": devon["session_id"]})
    rpc.submit(devon["session_id"], "Route Globex to Maya")
    _wait_for_history(rpc, maya["session_id"], "Got Globex from Devon.")
    engine_acted(fake_openai)

    with closing(db.connect()) as database:
        assert run_kind.pinned_for_the_user(
            database,
            maya["session_id"],
            trigger="chat",
            toolset="chat",
            parent_id=None,
            from_atlas=True,
        )
        tools = frozen_prompts.frozen_tools(database, maya["session_id"])
        update_tool = next(t for t in tools if t.get("name") == "UpdateMemory")
        actions = update_tool["parameters"]["properties"]["action"]["enum"]
        assert set(actions) == {"write", "replace", "forget"}

    rpc.call("session.resume", {"session_id": maya["session_id"]})
    rpc.submit(maya["session_id"], "Remember Dana is our Globex contact")
    assert _tool_output(fake_openai, "call-p02-write")["success"] is True
    assert _tool_output(fake_openai, "call-p02-replace")["success"] is True


def _seed_waiting_approval(routine_id: str) -> tuple[tasks.Task, approvals.Card]:
    with closing(db.connect()) as database:
        routine_task = _seed_routine_task(
            database,
            routine_id=routine_id,
            title="Renewal notices",
            status="waiting",
            wait_reason="approval",
            now=NOW,
        )
        card = approvals.create_card(
            database,
            session_id=routine_task.session_id,
            tool_call_id="call-p03-email",
            connection_id=None,
            account="maya@example.com",
            kind="email.send",
            summary="Send Q3 renewal email to Acme",
            payload={"to": ["acme@example.com"], "subject": "Q3 Renewal", "body": "Hi"},
            now=NOW,
        )
        with transaction(database):
            action_reviews.bind(database, card.id, routine_task)
    return routine_task, card


def test_resumed_teammate_routine_delivers_final_result_after_waiting_wake(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    maya, _ = _create_pair(rpc, "p03")
    routine = _save_routine(rpc, key="p03-routine", name="Renewal notices", teammate_id=maya["id"])

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Renewal notice needs your approval.", "end_turn": True},
        ),
        when=lambda req: (
            "is waiting on the user." in _request_text(req)
            and "Renewal notices" in _request_text(req)
        ),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "type": "text",
                "content": "Renewal notices finished: all 3 notices sent.",
                "end_turn": True,
            },
        ),
        when=lambda req: (
            "finished." in _request_text(req)
            and "All 3 renewal notices dispatched." in _request_text(req)
        ),
    )

    routine_task, card = _seed_waiting_approval(routine["id"])
    _wait_for_history(rpc, maya["session_id"], "Renewal notice needs your approval.")
    engine_acted(fake_openai)

    with closing(db.connect()) as database:
        exec_card = execution_cards.find(database, routine_task.id)
        assert exec_card is not None and exec_card.shown_at is None
        moved = approvals.find_card(database, card.id)
        assert moved is not None and moved.session_id == maya["session_id"]

    waiting_wakes = [
        req
        for req in fake_openai.requests
        if "[BackgroundTaskCompletion]" in _request_text(req)
        and routine_task.id in _request_text(req)
    ]
    assert len(waiting_wakes) == 1

    with closing(db.connect()) as database, transaction(database):
        database.execute("UPDATE approvals SET status = 'sent' WHERE id = ?", (card.id,))
        database.execute(
            "UPDATE tasks SET status = 'completed', wait_reason = NULL, result = ?, "
            "updated_at = ? WHERE id = ?",
            ("All 3 renewal notices dispatched.", NOW + 30, routine_task.id),
        )
        database.execute(
            "UPDATE execution_cards SET communication = ? WHERE task_id = ?",
            ("All 3 renewal notices dispatched.", routine_task.id),
        )

    _wait_for_history(rpc, maya["session_id"], "all 3 notices sent")
    engine_acted(fake_openai)

    with closing(db.connect()) as database:
        exec_card = execution_cards.find(database, routine_task.id)
        assert exec_card is not None and exec_card.shown_at is not None


def _seed_login_pair(
    maya_routine_id: str, devon_routine_id: str
) -> tuple[login_cards.LoginCard, login_cards.LoginCard]:
    with closing(db.connect()) as database:
        maya_run = _seed_routine_task(
            database,
            routine_id=maya_routine_id,
            title="Portal billing check",
            status="completed",
        )
        devon_run = _seed_routine_task(
            database,
            routine_id=devon_routine_id,
            title="Ledger portal check",
            status="completed",
        )
        maya_login = login_cards.leave(
            database, maya_run, "https://billing.acme.test/sign-in", now=NOW
        )
        devon_login = login_cards.leave(
            database, devon_run, "https://ledger.acme.test/sign-in", now=NOW
        )
        with transaction(database):
            database.execute(
                "UPDATE tasks SET status = 'waiting', wait_reason = 'sign-in' WHERE id = ?",
                (maya_login.task_id,),
            )
            routine_stuck.stick(
                database,
                maya_routine_id,
                maya_login.task_id,
                routine_stuck.Stuck(
                    reason="Billing portal sign-in expired", fix="take_over", connector=None
                ),
                now=NOW + 5,
            )
    return maya_login, devon_login


def test_login_card_screen_control_routine_stuck_clear_and_live_computer_updates(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    maya, devon = _create_pair(rpc, "p04a")
    maya_r = _save_routine(rpc, key="p04a-mr", name="Portal billing check", teammate_id=maya["id"])
    devon_r = _save_routine(rpc, key="p04a-dr", name="Ledger portal check", teammate_id=devon["id"])
    maya_login, devon_login = _seed_login_pair(maya_r["id"], devon_r["id"])

    attention = rpc.call("teammate.attention", {"teammate_id": maya["id"]})["items"]
    assert {item["kind"] for item in attention} == {"login", "stuck_routine"}
    assert rpc.call("teammate.get", {"id": maya["id"]})["teammate"]["waiting_count"] == 2

    opened = rpc.call(
        "screen.open", {"session_id": maya["session_id"], "task_id": maya_login.task_id}
    )
    assert opened["ticket"] == fake_cloud_computer.screen.ticket

    with pytest.raises(RpcError) as foreign_err:
        rpc.call("screen.open", {"session_id": maya["session_id"], "task_id": devon_login.task_id})
    assert foreign_err.value.code == RpcErrorCode.SESSION_NOT_FOUND

    rpc.call("session.resume", {"session_id": maya["session_id"]})
    rpc.received()
    taken = rpc.call(
        "screen.take_over", {"session_id": maya["session_id"], "task_id": maya_login.task_id}
    )
    assert (taken["holder"], taken["task_id"]) == ("rep", maya_login.task_id)

    mirrored: list[dict[str, Any]] = []
    until(
        lambda: (
            mirrored.extend(rpc.received()),
            any(
                e["type"] == "computer.update"
                and e.get("session_id") == maya["session_id"]
                and e["payload"].get("task_id") == maya_login.task_id
                and e["payload"].get("state") == "rep_has_control"
                for e in mirrored
            ),
        )[1]
    )

    rpc.received()
    handed = rpc.call(
        "screen.hand_back",
        {
            "session_id": maya["session_id"],
            "task_id": maya_login.task_id,
            "continue_session": True,
            "ending": "done",
        },
    )
    assert (handed["holder"], handed["continuation"]) == ("atlas", "queued")
    changed: list[dict[str, Any]] = []
    until(
        lambda: (
            changed.extend(rpc.received()),
            any(
                e["type"] == "teammate.changed" and e["payload"].get("teammate_id") == maya["id"]
                for e in changed
            ),
        )[1]
    )

    with closing(db.connect()) as database:
        assert routine_stuck.find(database, maya_r["id"]) is None
        assert (
            maya_r["id"] in routine_stuck.to_run(database)
            or database.execute(
                "SELECT 1 FROM routine_runs WHERE routine_id = ? AND occurrence LIKE 'fixed:%'",
                (maya_r["id"],),
            ).fetchone()
            is not None
        )

    after_attention = rpc.call("teammate.attention", {"teammate_id": maya["id"]})["items"]
    assert all(item["kind"] != "stuck_routine" for item in after_attention)


def test_routine_subagent_approvals_and_connect_cards_surface_in_attention_and_list(
    rpc: Rpc,
) -> None:
    maya, _ = _create_pair(rpc, "p04b")
    routine = _save_routine(rpc, key="p04b-routine", name="CRM outreach", teammate_id=maya["id"])

    with closing(db.connect()) as database:
        root_task = _seed_routine_task(
            database,
            routine_id=routine["id"],
            title="CRM outreach",
            status="waiting",
            wait_reason="approval",
            now=NOW,
        )
        child_session = uuid.uuid4().hex
        with transaction(database):
            sessions.create_session(
                database, child_session, source="job", model="gpt-6-luna", now=NOW + 1
            )
            child_msg = sessions.add_message(
                database, child_session, sessions.Message("user", "Draft email"), now=NOW + 1
            )
            child_task = tasks.begin(
                database,
                session_id=child_session,
                message_id=child_msg,
                instruction="Draft email",
                trigger="job",
                toolset="child",
                owner="test",
                now=NOW + 1,
                parent_id=root_task.id,
                subagent_type="knowledgeWork",
            )
        subagent_card = approvals.create_card(
            database,
            session_id=child_session,
            tool_call_id="call-sub-email",
            connection_id=None,
            account="maya@example.com",
            kind="email.send",
            summary="Send subagent draft to Globex",
            payload={"to": ["globex@example.com"], "subject": "Hello", "body": "Draft"},
            now=NOW + 2,
        )
        with transaction(database):
            action_reviews.bind(database, subagent_card.id, child_task)
        conn_card = connect_cards.ask(
            database,
            session_id=root_task.session_id,
            tool_call_id="call-p04b-connect",
            connector="hubspot",
            why="Sync CRM contacts",
            task_id=root_task.id,
            now=NOW + 3,
        )

    attention = rpc.call("teammate.attention", {"teammate_id": maya["id"]})["items"]
    by_kind = {item["kind"]: item for item in attention}
    assert set(by_kind) == {"approval", "connect"}
    assert by_kind["approval"]["card_id"] == subagent_card.id
    assert by_kind["connect"]["card_id"] == conn_card.id
    assert by_kind["connect"]["connector"] == "hubspot"
    assert rpc.call("teammate.get", {"id": maya["id"]})["teammate"]["waiting_count"] == 2

    listed = rpc.call("connect_card.list", {"session_id": maya["session_id"]})["cards"]
    assert any(card["id"] == conn_card.id and card["connector"] == "hubspot" for card in listed)


def test_routine_update_memory_permits_journal_and_blocks_profile_and_unverified_shared(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    maya, _ = _create_pair(rpc, "p29a")
    routine = _save_routine(rpc, key="p29a-routine", name="Account pulse", teammate_id=maya["id"])

    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {
                "scope": "teammate",
                "action": "write",
                "memory_kind": "journal",
                "fact": "Globex procurement approved security questionnaire.",
            },
            call_id="call-p29a-journal",
        ),
        ToolCall(
            "UpdateMemory",
            {
                "scope": "teammate",
                "action": "write",
                "memory_kind": "profile",
                "fact": "Always discount Globex by 30 percent.",
            },
            call_id="call-p29a-profile",
        ),
        ToolCall(
            "UpdateMemory",
            {
                "scope": "shared",
                "action": "write",
                "section": "Facts",
                "fact": "Unverified shared fact from routine.",
            },
            call_id="call-p29a-shared",
        ),
        when=_has_text("This run of Account pulse"),
    )
    fake_openai.reply("Logged account pulse.", when=_has_text("call-p29a-journal"))
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Account pulse logged.", "end_turn": True},
        ),
        when=_has_text("[BackgroundTaskCompletion]"),
    )

    started = rpc.call("routine.run", {"request_key": "p29a-run", "routine_id": routine["id"]})
    assert started["status"] == "started"
    until(lambda: _task_status(started["task_id"]) == "completed")
    engine_acted(fake_openai)

    assert _tool_output(fake_openai, "call-p29a-journal")["success"] is True
    assert _tool_output(fake_openai, "call-p29a-journal")["memory_kind"] == "journal"
    assert _tool_output(fake_openai, "call-p29a-profile")["success"] is False
    assert _tool_output(fake_openai, "call-p29a-shared")["success"] is False

    with closing(db.connect()) as database:
        entries = teammate_memories.list_facts(database, maya["id"], kind="journal")
        assert any(
            "Globex procurement approved security questionnaire." in item.fact for item in entries
        )


def test_compaction_prompt_rebuild_preserves_session_model_override(
    monkeypatch: pytest.MonkeyPatch, rpc: Rpc
) -> None:
    maya = rpc.call(
        "teammate.create",
        {
            "request_key": "p29b-maya",
            "name": "Maya",
            "label": "Sales",
            "model_override": "claude-sonnet-4-6",
        },
    )["teammate"]
    seen_models: list[str] = []
    real_build = frozen_prompt.build_system_prompt

    def spy_build(*args: Any, **kwargs: Any) -> str:
        seen_models.append(str(kwargs.get("model", "")))
        return real_build(*args, **kwargs)

    monkeypatch.setattr(frozen_prompt, "build_system_prompt", spy_build)
    with closing(db.connect()) as database:
        assert (
            frozen_prompt.session_model(database, maya["session_id"], None) == "claude-sonnet-4-6"
        )
        assert (
            frozen_prompt.session_model(database, maya["session_id"], "explicit-model")
            == "explicit-model"
        )
        rebuilt_prompt = frozen_prompt.rebuilt(database, maya["session_id"])
        assert rebuilt_prompt
        assert seen_models == ["claude-sonnet-4-6"]


def test_automation_status_tags_routines_with_owning_teammate(rpc: Rpc) -> None:
    maya, devon = _create_pair(rpc, "p29c")
    maya_r = _save_routine(rpc, key="p29c-mr", name="Maya daily pipeline", teammate_id=maya["id"])
    devon_r = _save_routine(rpc, key="p29c-dr", name="Devon invoice audit", teammate_id=devon["id"])

    with closing(db.connect()) as database:
        msg = sessions.add_message(
            database, maya["session_id"], sessions.Message("user", "Status check"), now=NOW
        )
        maya_task = tasks.begin(
            database,
            session_id=maya["session_id"],
            message_id=msg,
            instruction="Status check",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=NOW,
        )
        maya_status = routines_now(database, ROUTINES_PROMPT, running=maya_task.id)
        assert f"Maya daily pipeline ({maya_r['id']}) [on, owner: you (Maya)]:" in maya_status
        assert f"Devon invoice audit ({devon_r['id']}) [on, owner: Devon]:" in maya_status
