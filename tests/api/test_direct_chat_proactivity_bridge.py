"""Direct chat (`direct_chat`) proactivity bridge: `UpdateOpenItems` and `UpdateRoutine` tool
availability, Open-item Comeback routing to Primary (or WakeUp), and routine ownership binding to
Primary."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from typing import Any

from atlas.api import teammate_routines
from atlas.store import (
    comebacks,
    db,
    next_check_authority,
    open_items,
    routines,
    sessions,
    tasks,
    teammates,
)
from atlas.store.chat_options import ChatOptions
from atlas.store.comebacks import Comeback, Hold, WakeUp
from atlas.store.teammates import TeammateCreateOptions
from atlas.tools import discovery
from atlas.tools.offered_toolsets import DIRECT_CHAT_EXCLUDED
from atlas.tools.teammates import TEAMMATE_TOOLS
from atlas.tools.toolsets import TOOLSETS
from tests.api.open_item_writes import file_call
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.store.work_origins import NOW, saved_routine

_GOAL = {
    "goal_key": "vendor-contract-followup",
    "text": "Wait for legal redlines on the vendor contract.",
    "done_when": "Redlines arrive and the contract is signed or dropped.",
    "next": "Check if legal sent redlines.",
    "waiting_on": "them",
    "check_at": NOW + 3600.0,
}


def _tool_output(fake_openai: FakeOpenAI, call_id: str) -> dict[str, Any]:
    for request in fake_openai.requests:
        for item in request["input"]:
            if item.get("type") == "function_call_output" and item.get("call_id") == call_id:
                return json.loads(item["output"])
    raise AssertionError(f"No tool output recorded for call_id={call_id!r}")


def _begin_and_finish_chat_task(
    database: sqlite3.Connection,
    session_id: str,
    instruction: str,
    *,
    toolset: str,
) -> tasks.Task:
    message_id = sessions.add_message(
        database, session_id, sessions.Message("user", instruction), now=NOW
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=instruction,
        trigger="chat",
        toolset=toolset,
        owner="test-owner",
        now=NOW,
    )
    assert tasks.finish(database, task, "completed", now=NOW + 1.0)
    return task


def _open_item_for(database: sqlite3.Connection, root: tasks.Task, *, key: str) -> open_items.Item:
    item = open_items.add(
        database,
        {**_GOAL, "goal_key": key},
        evidence="User asked to track.",
        task_id=root.id,
        now=NOW,
    )
    next_check_authority.keep(database, item.id, root, limits=[], ends_at=None)
    stored = open_items.get(database, item.id)
    assert stored is not None
    return stored


def test_direct_chat_toolset_and_discovery_expose_open_items_and_routine_lazy() -> None:
    offered = set(TOOLSETS["direct_chat"])
    eager = discovery.defined("direct_chat")

    assert "UpdateOpenItems" in offered
    assert "UpdateOpenItems" not in discovery.DIRECT_CHAT_ALWAYS_SENT
    assert "UpdateOpenItems" not in eager

    assert "UpdateRoutine" in offered
    assert "UpdateRoutine" not in discovery.DIRECT_CHAT_ALWAYS_SENT
    assert "UpdateRoutine" not in eager

    must_stay_excluded = {
        "SendToUser",
        "ReactToMessage",
        "UpdateStandingChecks",
        "UpdateLessons",
        "SetWritingFirst",
        "ManagePlaybook",
        "ReadRoutineSource",
        "GenerateBrief",
        "ReadBrief",
        "UpdateBriefNotes",
        "CodingAgent",
        "FetchConnectedActivity",
        *TEAMMATE_TOOLS,
    }
    assert must_stay_excluded <= DIRECT_CHAT_EXCLUDED
    assert not (must_stay_excluded & offered)


def test_open_item_from_direct_chat_routes_to_primary_or_wakeup_never_back_to_direct_chat() -> None:
    with closing(db.connect()) as database:
        sessions.create_session(
            database,
            "direct-session-1",
            source="chat",
            model="gpt-5.4",
            now=NOW,
            chat_options=ChatOptions(chat_mode="direct"),
        )
        direct_task = _begin_and_finish_chat_task(
            database, "direct-session-1", "Keep track of vendor redlines.", toolset="direct_chat"
        )
        direct_item = _open_item_for(database, direct_task, key="direct-vendor-redlines")

        assert comebacks.opened_in(database, direct_item.id) is None
        assert comebacks.destination(database, direct_item) == WakeUp()

        primary = teammates.ensure_primary(database, now=NOW)
        assert comebacks.opened_in(database, direct_item.id) is None
        assert comebacks.destination(database, direct_item) == Comeback(primary.session_id)

        busy_msg = sessions.add_message(
            database, primary.session_id, sessions.Message("user", "Hold Primary"), now=NOW + 2.0
        )
        busy_task = tasks.begin(
            database,
            session_id=primary.session_id,
            message_id=busy_msg,
            instruction="Hold Primary",
            trigger="chat",
            toolset="chat",
            owner="test-owner",
            now=NOW + 2.0,
        )
        assert isinstance(comebacks.destination(database, direct_item), Hold)
        assert tasks.finish(database, busy_task, "completed", now=NOW + 3.0)
        assert comebacks.destination(database, direct_item) == Comeback(primary.session_id)

        maya = teammates.create_teammate(
            database, TeammateCreateOptions(name="Maya", label="Legal"), now=NOW + 4.0
        )
        maya_task = _begin_and_finish_chat_task(
            database, maya.session_id, "Track MSA signature.", toolset="chat"
        )
        maya_item = _open_item_for(database, maya_task, key="maya-msa-signature")
        assert comebacks.opened_in(database, maya_item.id) == maya.session_id
        assert comebacks.destination(database, maya_item) == Comeback(maya.session_id)


def test_direct_chat_update_open_items_is_eager_and_routes_check_to_primary_end_to_end(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    direct_id = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "text": "Follow up with Dana on Q3 pricing",
                    "done_when": "Dana sends the updated pricing sheet or drops the request.",
                    "waiting_on": "them",
                    "check_at": NOW + 7200.0,
                    "check_reason": "Check whether Dana sent the pricing sheet.",
                    "evidence": "User asked to track Dana's Q3 pricing reply.",
                }
            ),
            call_id="call-direct-open-item",
        )
    )
    fake_openai.reply("Tracked Dana's Q3 pricing follow-up.")

    rpc.submit(direct_id, "Keep track of Dana's Q3 pricing reply and check back later.")

    first_request_tools = {tool["name"] for tool in fake_openai.requests[0]["tools"]}
    assert "UpdateOpenItems" not in first_request_tools
    assert "GetDynamicTools" in first_request_tools
    assert "UpdateRoutine" not in first_request_tools

    written = _tool_output(fake_openai, "call-direct-open-item")
    item_id = written["item"]["id"]

    with closing(db.connect()) as database:
        stored = open_items.get(database, item_id)
        assert stored is not None
        assert comebacks.opened_in(database, stored.id) is None
        assert comebacks.destination(database, stored) == Comeback(primary["session_id"])


def test_direct_chat_update_routine_binds_to_primary_and_broadcasts_teammate_changed(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    direct_id = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    rpc.received()

    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "atlas",
                "toolName": "UpdateRoutine",
                "arguments": {
                    "action": "create",
                    "name": "Morning inbox digest",
                    "prompt": "Summarize urgent unread emails each weekday morning.",
                    "schedule": "0 8 * * 1-5",
                },
            },
            call_id="call-direct-create-routine",
        )
    )
    fake_openai.reply("Set up the weekday Morning inbox digest routine.")

    submit_events = rpc.submit(
        direct_id, "Every weekday at 8am, summarize my urgent unread emails."
    )

    created = _tool_output(fake_openai, "call-direct-create-routine")
    routine_id = created["routine"]["id"]

    with closing(db.connect()) as database:
        stored = routines.find(database, routine_id)
        assert stored is not None
        assert stored.teammate_id == primary["id"]
        assert routines.asked_in(database, routine_id) == primary["session_id"]
        assert routines.asked_in(database, routine_id) != direct_id
        assert any(r.id == routine_id for r in routines.of_teammate(database, primary["id"]))

    events = [*submit_events, *rpc.received()]
    changed_ids = [
        event["payload"]["teammate_id"]
        for event in events
        if event.get("type") == "teammate.changed"
    ]
    assert primary["id"] in changed_ids


def test_bind_from_tool_direct_chat_without_primary_never_sets_ask_in_to_direct_chat() -> None:
    with closing(db.connect()) as database:
        sessions.create_session(
            database,
            "direct-no-primary",
            source="chat",
            model="gpt-5.4",
            now=NOW,
            chat_options=ChatOptions(chat_mode="direct"),
        )
        sessions.create_session(
            database,
            "legacy-chat",
            source="chat",
            model="gpt-5.4",
            now=NOW,
            chat_options=ChatOptions(chat_mode="teammate"),
        )
        direct_routine = saved_routine(database, "Direct without primary")
        legacy_routine = saved_routine(database, "Legacy chat routine")

        teammate_routines.bind_from_tool(
            database, direct_routine.id, "direct-no-primary", has_goal=False
        )
        teammate_routines.bind_from_tool(database, legacy_routine.id, "legacy-chat", has_goal=False)

        direct_stored = routines.find(database, direct_routine.id)
        assert direct_stored is not None
        assert direct_stored.teammate_id is None
        assert routines.asked_in(database, direct_routine.id) is None

        assert routines.asked_in(database, legacy_routine.id) == "legacy-chat"
