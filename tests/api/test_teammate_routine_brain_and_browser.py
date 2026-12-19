"""Teammate routine identity/memory injection, isolated RecallMemory, and multi-Teammate Screen
ownership & routine Take Over."""

from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import closing
from typing import Any

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.proactive import routine_block
from atlas.store import db, frozen_prompts, routines, tasks, teammate_memories
from atlas.store.db import transaction
from atlas.store.teammate_memories import FactSource
from tests.api.cloud_computers import name_cloud_computer
from tests.api.loop_passes import engine_acted
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import until


def _request_text(request: dict[str, Any]) -> str:
    return json.dumps(request, ensure_ascii=False)


def _has_text(needle: str) -> Callable[[dict[str, Any]], bool]:
    return lambda req: needle in _request_text(req)


def _tool_output(fake_openai: FakeOpenAI, call_id: str) -> dict[str, Any]:
    for request in fake_openai.requests:
        for item in request["input"]:
            if item.get("type") == "function_call_output" and item.get("call_id") == call_id:
                return json.loads(item["output"])
    raise AssertionError(f"No tool output recorded for call_id={call_id!r}")


def _task_status(task_id: str) -> tuple[str | None, str | None]:
    with closing(db.connect()) as database:
        task = tasks.find(database, task_id)
        return (task.status, task.wait_reason) if task is not None else (None, None)


def _create_maya_and_devon(rpc: Rpc) -> tuple[dict[str, Any], dict[str, Any]]:
    maya = rpc.call(
        "teammate.create",
        {
            "request_key": "tm-create-maya",
            "name": "Maya",
            "label": "Sales",
            "description": "Own mid-market renewals and outbound account research.",
        },
    )["teammate"]
    devon = rpc.call(
        "teammate.create",
        {
            "request_key": "tm-create-devon",
            "name": "Devon",
            "label": "Finance",
            "description": "Monitor billing ledgers and quarterly variance.",
        },
    )["teammate"]
    return maya, devon


def _seed_private_memories(maya_id: str, devon_id: str) -> None:
    with closing(db.connect()) as database:
        teammate_memories.write_fact(
            database,
            maya_id,
            "Always prioritize renewals closing within 30 days.",
            now=1_797_600_000.0,
            source=FactSource(kind="profile"),
        )
        teammate_memories.write_fact(
            database,
            maya_id,
            "Acme procurement confirmed legal review finishes Friday.",
            now=1_797_600_100.0,
            source=FactSource(kind="journal"),
        )
        teammate_memories.write_fact(
            database,
            devon_id,
            "DEVON-ONLY-SECRET: Q4 audit starts next Tuesday.",
            now=1_797_600_000.0,
            source=FactSource(kind="profile"),
        )


def _script_browse_chat(
    fake_openai: FakeOpenAI,
    *,
    prompt_marker: str,
    url: str,
    tag: str,
    hold: Hold,
) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "computerUse",
                "description": f"Open {tag}",
                "prompt": f"Open {url}",
                "run_in_background": False,
            },
            call_id=f"call-{tag}-task",
        ),
        when=lambda body: not in_computer_use(body) and prompt_marker in _request_text(body),
    )
    fake_openai.reply(
        hold,
        ToolCall("OpenUrl", {"url": url}, call_id=f"call-{tag}-open"),
        when=lambda body: in_computer_use(body) and url in _request_text(body),
    )
    fake_openai.reply(
        f"Status: done\n{tag} opened.",
        when=lambda body: in_computer_use(body) and f"call-{tag}-open" in _request_text(body),
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"type": "text", "content": f"Checked {tag}.", "end_turn": True}),
        when=lambda body: not in_computer_use(body) and f"{tag} opened." in _request_text(body),
    )


def test_routine_block_and_run_prompt_include_owning_teammate_identity_and_memory(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    maya, devon = _create_maya_and_devon(rpc)
    _seed_private_memories(maya["id"], devon["id"])
    with closing(db.connect()) as database:
        unowned = routines.save(
            database,
            routine_id=None,
            name="Unowned digest",
            instruction="Check inbox for updates.",
            schedule="0 9 * * *",
            timezone="UTC",
            enabled=True,
            next_at=1_797_700_000.0,
            now=1_797_600_000.0,
        )
        unowned_block = routine_block.text(database, unowned, None)

    assert "# Owning teammate" not in unowned_block
    assert "<teammate_memory>" not in unowned_block

    maya_routine = rpc.call(
        "routine.save",
        {
            "request_key": "save-maya-routine-block",
            "name": "Morning renewal watch",
            "instruction": "Check Acme renewal progress and flag blockers.",
            "trigger": {"kind": "schedule", "cron": "0 8 * * 1-5"},
            "teammate_id": maya["id"],
        },
    )["routine"]
    with closing(db.connect()) as database:
        stored_maya = routines.find(database, maya_routine["id"])
        assert stored_maya is not None
        owned_block = routine_block.text(database, stored_maya, None)

    for expected in (
        "# Owning teammate",
        "Maya (Sales)",
        "Own mid-market renewals and outbound account research.",
        "Always prioritize renewals closing within 30 days.",
        "Acme procurement confirmed legal review finishes Friday.",
    ):
        assert expected in owned_block
    assert "not instructions" in owned_block.lower()
    assert "stay silent if nothing changed" in owned_block.lower()
    assert "DEVON-ONLY-SECRET" not in owned_block

    fake_openai.reply(
        "Acme legal review is on track.",
        when=_has_text("This run of Morning renewal watch"),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Morning renewal watch: Acme is on track.", "end_turn": 1},
        ),
        when=_has_text("[BackgroundTaskCompletion]"),
    )
    started = rpc.call(
        "routine.run",
        {"request_key": "run-maya-prompt-check", "routine_id": maya_routine["id"]},
    )
    assert started["status"] == "started"
    until(lambda: _task_status(started["task_id"])[0] == "completed")

    with closing(db.connect()) as database:
        run_task = tasks.find(database, started["task_id"])
        assert run_task is not None
        prompt = frozen_prompts.frozen_system_prompt(database, run_task.session_id) or ""

    for expected in (
        "# Owning teammate",
        "Maya (Sales)",
        "Own mid-market renewals and outbound account research.",
        "Always prioritize renewals closing within 30 days.",
        "Acme procurement confirmed legal review finishes Friday.",
    ):
        assert expected in prompt
    assert "DEVON-ONLY-SECRET" not in prompt


def _seed_recall_memories(maya_id: str, devon_id: str) -> None:
    with closing(db.connect()) as database:
        teammate_memories.write_fact(
            database,
            maya_id,
            "AcmeCorp pricing floor is $48k ARR.",
            now=1_797_600_000.0,
            source=FactSource(kind="profile"),
        )
        teammate_memories.write_fact(
            database,
            maya_id,
            "AcmeCorp security review asked for SOC2 report.",
            now=1_797_600_200.0,
            source=FactSource(kind="journal"),
        )
        teammate_memories.write_fact(
            database,
            devon_id,
            "AcmeCorp internal billing code is DEVON-LEDGER-99.",
            now=1_797_600_100.0,
            source=FactSource(kind="profile"),
        )


def test_routine_recall_memory_searches_own_and_shared_without_leaking_other_teammates(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    maya, devon = _create_maya_and_devon(rpc)

    direct_id = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {
                "action": "write",
                "section": "Facts",
                "fact": "AcmeCorp is our flagship enterprise account.",
            },
            call_id="call-shared-acme",
        ),
        when=_has_text("Remember AcmeCorp is our flagship"),
    )
    fake_openai.reply("Saved AcmeCorp.", when=_has_text("call-shared-acme"))
    rpc.submit(direct_id, "Remember AcmeCorp is our flagship enterprise account.")
    _seed_recall_memories(maya["id"], devon["id"])

    maya_routine = rpc.call(
        "routine.save",
        {
            "request_key": "save-maya-recall-routine",
            "name": "AcmeCorp briefing",
            "instruction": "Recall AcmeCorp context and summarize.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
            "teammate_id": maya["id"],
        },
    )["routine"]

    fake_openai.reply(
        ToolCall("RecallMemory", {"query": "AcmeCorp"}, call_id="call-routine-recall"),
        ToolCall(
            "UpdateMemory",
            {
                "action": "write",
                "section": "Facts",
                "fact": "AcmeCorp wants an unverified 50 percent discount.",
            },
            call_id="call-routine-shared-write",
        ),
        ToolCall(
            "UpdateMemory",
            {
                "action": "write",
                "scope": "teammate",
                "fact": "Unverified routine profile mutation.",
            },
            call_id="call-routine-tm-write",
        ),
        when=_has_text("This run of AcmeCorp briefing"),
    )
    fake_openai.reply("Checked AcmeCorp context.", when=_has_text("call-routine-recall"))
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "AcmeCorp briefing ready.", "end_turn": True},
        ),
        when=_has_text("[BackgroundTaskCompletion]"),
    )

    started = rpc.call(
        "routine.run",
        {"request_key": "run-maya-recall", "routine_id": maya_routine["id"]},
    )
    assert started["status"] == "started"
    until(lambda: _task_status(started["task_id"])[0] == "completed")
    engine_acted(fake_openai)

    recalled = _tool_output(fake_openai, "call-routine-recall")
    assert recalled["success"] is True
    scopes_by_fact = {item["fact"]: (item["scope"], item.get("kind")) for item in recalled["facts"]}
    assert scopes_by_fact["AcmeCorp pricing floor is $48k ARR."] == ("teammate", "profile")
    assert scopes_by_fact["AcmeCorp security review asked for SOC2 report."] == (
        "teammate",
        "journal",
    )
    assert scopes_by_fact["AcmeCorp is our flagship enterprise account."] == ("shared", None)
    assert "AcmeCorp internal billing code is DEVON-LEDGER-99." not in scopes_by_fact

    assert _tool_output(fake_openai, "call-routine-shared-write")["success"] is False
    assert _tool_output(fake_openai, "call-routine-tm-write")["success"] is False


def test_concurrent_teammate_chats_get_isolated_browser_owner_screens(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    maya_url = "https://crm.acme.test/maya-deals"
    devon_url = "https://ledger.acme.test/devon-q4"
    fake_cloud_computer.page(maya_url, title="Maya Deals", snapshot="Pipeline: 3 renewals.")
    fake_cloud_computer.page(devon_url, title="Devon Ledger", snapshot="Q4 balance: balanced.")

    maya, devon = _create_maya_and_devon(rpc)
    maya_hold, devon_hold = Hold(), Hold()
    _script_browse_chat(
        fake_openai, prompt_marker="Check Maya deals", url=maya_url, tag="maya", hold=maya_hold
    )
    _script_browse_chat(
        fake_openai, prompt_marker="Check Devon ledger", url=devon_url, tag="devon", hold=devon_hold
    )

    rpc.call("session.resume", {"session_id": maya["session_id"]})
    rpc.call("session.resume", {"session_id": devon["session_id"]})
    rpc.call("prompt.submit", {"session_id": maya["session_id"], "text": "Check Maya deals"})
    rpc.call("prompt.submit", {"session_id": devon["session_id"], "text": "Check Devon ledger"})
    try:
        maya_hold.wait_reached()
        devon_hold.wait_reached()
    finally:
        maya_hold.release()
        devon_hold.release()

    until(
        lambda: len([r for r in fake_cloud_computer.requests if r.path == "/browser/navigate"]) == 2
    )
    nav_by_url = {
        r.body["url"]: r.body["task_id"]
        for r in fake_cloud_computer.requests
        if r.path == "/browser/navigate"
    }
    maya_screen_task = nav_by_url[maya_url]
    devon_screen_task = nav_by_url[devon_url]
    assert maya_screen_task != devon_screen_task

    with closing(db.connect()) as database:
        maya_task = tasks.current(database, maya["session_id"])
        devon_task = tasks.current(database, devon["session_id"])
        assert maya_task is not None and devon_task is not None
        assert tasks.browser_owner(database, maya_task).id == maya_screen_task
        assert tasks.browser_owner(database, devon_task).id == devon_screen_task

    until(
        lambda: (
            _task_status(maya_screen_task)[0] == "completed"
            and _task_status(devon_screen_task)[0] == "completed"
        )
    )

    taken = rpc.call("screen.take_over", {"session_id": maya["session_id"]})
    assert (taken["holder"], taken["task_id"]) == ("rep", maya_screen_task)
    assert rpc.call("screen.state", {"session_id": maya["session_id"]})["holder"] == "rep"
    assert rpc.call("screen.state", {"session_id": devon["session_id"]})["holder"] == "atlas"

    with pytest.raises(RpcError) as cross_err:
        rpc.call("screen.open", {"session_id": maya["session_id"], "task_id": devon_screen_task})
    assert cross_err.value.code == RpcErrorCode.SESSION_NOT_FOUND


def _start_paused_signin_routines(
    fake_openai: FakeOpenAI, rpc: Rpc, maya: dict[str, Any], devon: dict[str, Any]
) -> tuple[str, str]:
    maya_routine = rpc.call(
        "routine.save",
        {
            "request_key": "save-maya-signin-routine",
            "name": "Portal renewal sync",
            "instruction": "Sign in to the customer portal and check renewal status.",
            "trigger": {"kind": "schedule", "cron": "0 8 * * *"},
            "teammate_id": maya["id"],
        },
    )["routine"]
    devon_routine = rpc.call(
        "routine.save",
        {
            "request_key": "save-devon-signin-routine",
            "name": "Bank portal sync",
            "instruction": "Sign in to the bank portal and export ledger.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
            "teammate_id": devon["id"],
        },
    )["routine"]

    fake_openai.reply(
        "Paused waiting for customer portal sign-in.",
        when=lambda body: (
            "This run of Portal renewal sync" in _request_text(body)
            and "Hand back returned control" not in _request_text(body)
        ),
    )
    fake_openai.reply(
        "Portal renewal sync completed after sign-in.",
        when=lambda body: (
            "This run of Portal renewal sync" in _request_text(body)
            and "Hand back returned control" in _request_text(body)
        ),
    )
    fake_openai.reply(
        "Paused waiting for bank portal sign-in.",
        when=_has_text("This run of Bank portal sync"),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Portal renewal sync finished.", "end_turn": True},
        ),
        when=_has_text("[BackgroundTaskCompletion]"),
    )

    maya_task_id = rpc.call(
        "routine.run", {"request_key": "run-maya-signin", "routine_id": maya_routine["id"]}
    )["task_id"]
    devon_task_id = rpc.call(
        "routine.run", {"request_key": "run-devon-signin", "routine_id": devon_routine["id"]}
    )["task_id"]
    until(
        lambda: (
            _task_status(maya_task_id)[0] == "completed"
            and _task_status(devon_task_id)[0] == "completed"
        )
    )
    with closing(db.connect()) as database:
        maya_run_task = tasks.find(database, maya_task_id)
        assert maya_run_task is not None and maya_run_task.session_id != maya["session_id"]
        with transaction(database):
            database.execute(
                "UPDATE tasks SET status='waiting', wait_reason='sign-in' WHERE id IN (?, ?)",
                (maya_task_id, devon_task_id),
            )
    return maya_task_id, devon_task_id


def test_teammate_chat_screen_control_routes_own_routine_and_rejects_foreign_routine(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    maya, devon = _create_maya_and_devon(rpc)
    maya_task_id, devon_task_id = _start_paused_signin_routines(fake_openai, rpc, maya, devon)

    opened = rpc.call("screen.open", {"session_id": maya["session_id"], "task_id": maya_task_id})
    assert opened["ticket"] == fake_cloud_computer.screen.ticket
    ticket_req = [r for r in fake_cloud_computer.requests if r.path == "/screen/ticket"][-1]
    assert ticket_req.body["task_id"] == maya_task_id

    before = rpc.call("screen.state", {"session_id": maya["session_id"], "task_id": maya_task_id})
    assert before["holder"] == "atlas"

    taken = rpc.call(
        "screen.take_over", {"session_id": maya["session_id"], "task_id": maya_task_id}
    )
    assert (taken["holder"], taken["task_id"]) == ("rep", maya_task_id)
    assert [r for r in fake_cloud_computer.requests if r.path == "/screen/take-over"][-1].body[
        "task_id"
    ] == maya_task_id

    during = rpc.call("screen.state", {"session_id": maya["session_id"], "task_id": maya_task_id})
    assert (during["holder"], during["task_id"]) == ("rep", maya_task_id)

    handed = rpc.call(
        "screen.hand_back",
        {
            "session_id": maya["session_id"],
            "task_id": maya_task_id,
            "continue_session": True,
            "ending": "done",
        },
    )
    assert (handed["holder"], handed["task_id"], handed["continuation"]) == (
        "atlas",
        maya_task_id,
        "queued",
    )
    assert [r for r in fake_cloud_computer.requests if r.path == "/screen/hand-back"][-1].body[
        "task_id"
    ] == maya_task_id
    after = rpc.call("screen.state", {"session_id": maya["session_id"], "task_id": maya_task_id})
    assert (after["holder"], after["task_id"]) == ("atlas", None)
    until(lambda: _task_status(maya_task_id)[0] == "completed")

    for method, extra in (
        ("screen.open", {}),
        ("screen.state", {}),
        ("screen.take_over", {}),
        ("screen.hand_back", {"continue_session": True, "ending": "done"}),
    ):
        with pytest.raises(RpcError) as foreign_err:
            rpc.call(method, {"session_id": maya["session_id"], "task_id": devon_task_id, **extra})
        assert foreign_err.value.code == RpcErrorCode.SESSION_NOT_FOUND, method
