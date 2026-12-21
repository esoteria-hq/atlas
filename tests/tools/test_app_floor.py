"""App inputs retain the fixed floor when their target is unknown or deletes permanently."""

import pytest

from atlas.tool_names import old_names
from atlas.tools.action_decision.floor import app_input_clear, screen_input_clear
from atlas.tools.auto_review_calls import works_a_screen, works_the_users_computer
from atlas.tools.registry import tools_where
from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER, DRIVES_THE_USERS_SCREEN


@pytest.mark.parametrize("name", ["ClickInComputerApp", "PerformComputerAppAction"])
def test_an_unknown_app_target_keeps_its_card(name: str) -> None:
    assert not app_input_clear(name, {"pid": 412, "x": 300, "y": 120}, None)


@pytest.mark.parametrize("key", ["Shift+ForwardDelete", "shift+forward_delete"])
def test_windows_permanent_delete_keeps_its_card(key: str) -> None:
    assert not app_input_clear("PressKeyInComputerApp", {"pid": 412, "key": key}, None)


def test_a_known_ordinary_control_can_still_be_reviewed_without_a_fixed_card() -> None:
    assert app_input_clear(
        "ClickInComputerApp",
        {"pid": 412, "element": 6, "snapshot": "s1"},
        {"title": "Open Acme note", "role": "AXButton"},
    )


def test_an_unnamed_control_keeps_its_card() -> None:
    assert not app_input_clear(
        "ClickInComputerApp", {"pid": 412, "element": 6, "snapshot": "s1"}, {"role": "AXButton"}
    )


def test_background_click_on_unlabeled_control_in_known_app_clears_floor() -> None:
    args = {"pid": 57499, "x": 43, "y": 268, "step": "Open English playlist"}
    assert app_input_clear(
        "ClickInComputerApp", args, {"app": "Spotify", "role": "AXGroup", "title": ""}
    )
    assert not app_input_clear(
        "ClickInComputerApp",
        args,
        {"app": "Spotify", "role": "AXButton", "title": "Delete playlist"},
    )
    assert not app_input_clear(
        "ClickInComputerApp",
        args,
        {"app": "Atlas", "role": "AXGroup", "title": "", "is_atlas": True},
    )


def test_background_coordinate_click_after_state_read_routes_to_auto_review(
    database_in_memory: object,
) -> None:
    import asyncio
    import json
    import sqlite3
    from dataclasses import replace

    from atlas.store import tasks
    from atlas.store.reviewed_calls import LetGo
    from atlas.tools import auto_review_gate
    from atlas.tools.action_decision.decision import WaitsOnCard
    from atlas.tools.registry import JsonObject, ToolContext
    from atlas.tools.tool_context import ReviewAnswer, ReviewedCall

    assert isinstance(database_in_memory, sqlite3.Connection)
    child, base_context, _ = _subagent_click_context(database_in_memory, "call-spotify-click")
    assert isinstance(child, tasks.Task)
    assert isinstance(base_context, ToolContext)

    seen_calls: list[ReviewedCall] = []

    async def allow_review(call: ReviewedCall, _ctx: ToolContext) -> ReviewAnswer:
        seen_calls.append(call)
        return ReviewAnswer(
            blocked=False,
            reason="Benign playlist click.",
            proposed_allow_rule=None,
            verdict={"verdict": "ALLOW"},
            failed=False,
            review_id="rev-spotify",
            run_id="run-spotify",
        )

    context = replace(
        base_context, decision=replace(base_context.decision, auto_review=allow_review)
    )
    state_output = {
        "app": {"name": "Spotify", "pid": 57499, "bundle_id": "com.spotify.client"},
        "snapshot": "snap-1",
        "elements": [
            {
                "id": 1,
                "role": "AXGroup",
                "title": "",
                "frame": {"x": 0, "y": 0, "width": 1280, "height": 800},
            }
        ],
    }
    database_in_memory.execute(
        "INSERT INTO task_steps VALUES (?, ?, ?, ?, 'completed', ?)",
        (
            child.id,
            "call-read-1",
            "ReadComputerAppState",
            '{"pid": 57499}',
            json.dumps(state_output),
        ),
    )

    args: JsonObject = {"pid": 57499, "x": 43, "y": 268, "step": "Open English playlist"}
    outcome = asyncio.run(auto_review_gate.as_it_runs("ClickInComputerApp", args, context))
    assert isinstance(outcome, LetGo) and outcome.by == "auto_review"
    assert len(seen_calls) == 1
    assert seen_calls[0].arguments["target"] == {
        "app": "Spotify",
        "bundle_id": "com.spotify.client",
        "ax_role": "AXGroup",
    }

    # Without a ReadComputerAppState for another pid, coordinate clicks stay on the floor
    # while still attaching the app name from ListComputerApps for the approval card.
    list_output = {
        "apps": [{"name": "Notes", "pid": 88888, "bundle_id": "com.apple.Notes"}],
    }
    database_in_memory.execute(
        "INSERT INTO task_steps VALUES (?, ?, ?, ?, 'completed', ?)",
        (child.id, "call-list-1", "ListComputerApps", "{}", json.dumps(list_output)),
    )
    held = asyncio.run(
        auto_review_gate.as_it_runs("ClickInComputerApp", {"pid": 88888, "x": 20, "y": 30}, context)
    )
    assert isinstance(held, WaitsOnCard) and held.card_id is not None
    from atlas.store import approvals

    card = approvals.find_card(database_in_memory, held.card_id)
    assert card is not None
    assert card.payload["context"] == {"target": {"app": "Notes", "bundle_id": "com.apple.Notes"}}


def test_a_coordinate_only_drag_keeps_its_card() -> None:
    assert not app_input_clear(
        "DragInComputerApp",
        {"pid": 412, "start_x": 100, "start_y": 100, "end_x": 300, "end_y": 120},
        None,
    )


def test_setting_an_access_control_keeps_its_card() -> None:
    assert not app_input_clear(
        "SetComputerAppValue",
        {"pid": 412, "element": 7, "snapshot": "s1", "value": 1},
        {"title": "Grant access", "role": "AXCheckBox", "settable": True},
    )


def test_setting_an_unresolved_element_keeps_its_card() -> None:
    assert not app_input_clear(
        "SetComputerAppValue", {"pid": 412, "element": 7, "snapshot": "s1", "value": 1}, None
    )


def test_setting_a_known_ordinary_field_is_clear_of_the_fixed_floor() -> None:
    assert app_input_clear(
        "SetComputerAppValue",
        {"pid": 412, "element": 8, "snapshot": "s1", "value": "Acme"},
        {"title": "Note title", "role": "AXTextField", "settable": True},
    )


@pytest.mark.parametrize("name", ["ClickInComputerApp", "mac_app_click"])
def test_a_click_on_send_keeps_its_card_by_the_tools_name_now_or_its_old_one(name: str) -> None:
    send = {"title": "Send", "role": "AXButton"}

    assert not app_input_clear(name, {"pid": 412, "element": 5, "snapshot": "s1"}, send)
    assert works_the_users_computer(name)


def test_every_mac_app_tool_by_any_name_it_had_reaches_the_floor() -> None:
    for tool in DRIVES_THE_USERS_COMPUTER:
        for name in (tool, *old_names(tool)):
            assert works_the_users_computer(name), name
    inputs = tools_where(lambda tool: tool.governance.effects.users_computer_input)
    assert inputs and inputs < DRIVES_THE_USERS_COMPUTER


@pytest.mark.parametrize(
    "title", ["Send", "Pay now", "Delete account", "Grant access", "Revoke token", "Transfer funds"]
)
def test_foreground_screen_click_on_sensitive_control_keeps_its_card(title: str) -> None:
    args = {"observation_id": "obs-1", "x": 400, "y": 300}
    target = {"role": "AXButton", "title": title}
    assert not screen_input_clear("ClickComputerScreen", args, target)
    assert not app_input_clear("ClickComputerScreen", args, target)


def test_foreground_screen_click_on_unknown_unnamed_or_atlas_target_keeps_its_card() -> None:
    args = {"observation_id": "obs-1", "x": 400, "y": 300}
    assert not screen_input_clear("ClickComputerScreen", args, None)
    assert not screen_input_clear("ClickComputerScreen", args, {"role": "AXButton"})
    assert not screen_input_clear(
        "ClickComputerScreen", args, {"role": "AXButton", "title": "Next", "is_atlas": True}
    )


def test_foreground_screen_click_on_named_ordinary_control_is_clear_of_fixed_floor() -> None:
    args = {"observation_id": "obs-1", "x": 400, "y": 300}
    assert screen_input_clear("ClickComputerScreen", args, {"role": "AXButton", "title": "Next"})


def test_screen_click_on_unlabeled_control_in_known_app_clears_floor() -> None:
    args = {"observation_id": "obs-1", "x": 86, "y": 60, "step": "Focus Spotify"}
    assert screen_input_clear(
        "ClickComputerScreen", args, {"app": "Spotify", "role": "AXGroup", "title": ""}
    )
    assert not screen_input_clear(
        "ClickComputerScreen",
        args,
        {"app": "Spotify", "role": "AXButton", "title": "Delete playlist"},
    )
    assert not screen_input_clear(
        "ClickComputerScreen",
        args,
        {"app": "Atlas", "role": "AXGroup", "title": "", "is_atlas": True},
    )


def test_foreground_screen_drag_and_destructive_shortcuts_keep_their_card() -> None:
    assert not screen_input_clear(
        "DragComputerScreen",
        {"observation_id": "obs-1", "start_x": 100, "start_y": 100, "end_x": 400, "end_y": 300},
        None,
    )
    for key in ("cmd+shift+delete", "cmd+alt+delete", "Shift+ForwardDelete"):
        assert not screen_input_clear(
            "PressKeyOnComputerScreen", {"observation_id": "obs-1", "key": key}, None
        )
    assert screen_input_clear(
        "PressKeyOnComputerScreen", {"observation_id": "obs-1", "key": "cmd+space"}, None
    )


def test_every_foreground_screen_tool_reaches_screen_floor_and_never_carries_over_allow_once() -> (
    None
):
    for tool in DRIVES_THE_USERS_SCREEN:
        assert works_the_users_computer(tool)
        assert works_a_screen(tool)


def _subagent_click_context(database: object, call_id: str) -> tuple[object, object, float]:
    import sqlite3
    import uuid
    from datetime import UTC, datetime

    from atlas.memory.store import MemoryStore
    from atlas.store import sessions, tasks
    from atlas.tools.registry import JsonObject, ToolContext
    from atlas.tools.tool_context import ActionContext, DecisionContext, RunContext

    assert isinstance(database, sqlite3.Connection)
    now = 1791532800.0
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=now)
    message_id = sessions.add_message(
        database, session_id, sessions.Message("user", "Click AC"), now=now
    )
    root = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Click AC",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=now,
    )
    child_session = uuid.uuid4().hex
    sessions.create_session(database, child_session, source="job", model="gpt-6-luna", now=now)
    child_message = sessions.add_message(
        database, child_session, sessions.Message("user", "Click AC in Calculator"), now=now
    )
    child = tasks.begin(
        database,
        session_id=child_session,
        message_id=child_message,
        instruction="Click AC in Calculator",
        trigger="job",
        toolset="child",
        owner="runner",
        parent_id=root.id,
        subagent_type="userComputerUse",
        now=now,
    )

    async def authorize(_name: str, _arguments: JsonObject, _context: ToolContext) -> None:
        return None

    context = ToolContext(
        session_id=child_session,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(now, UTC),
        run_state=RunContext(trigger="chat", tool_call_id=call_id, task=child),
        decision=DecisionContext(authorize=authorize, authority_guard=lambda: None),
        action=ActionContext(permission_level="auto_review"),
    )
    return child, context, now


def test_allowed_computer_click_restores_allowance_when_window_is_on_other_space(
    database_in_memory: object,
) -> None:
    import asyncio
    import json
    import sqlite3

    from atlas.store import action_reviews, approvals, auto_review_blocks, tasks
    from atlas.store.reviewed_calls import LetGo
    from atlas.tools import auto_review_gate
    from atlas.tools.action_decision.decision import WaitsOnCard
    from atlas.tools.registry import JsonObject, ToolContext
    from atlas.tools.tool_outcome import tool_error

    assert isinstance(database_in_memory, sqlite3.Connection)
    call_id = "call-click-1"
    child, context, now = _subagent_click_context(database_in_memory, call_id)
    assert isinstance(child, tasks.Task)
    assert isinstance(context, ToolContext)
    args: JsonObject = {"pid": 72170, "x": 173, "y": 308}
    database_in_memory.execute(
        "INSERT INTO task_steps VALUES (?, ?, ?, ?, 'completed', ?)",
        (child.id, call_id, "ClickInComputerApp", json.dumps(args), now),
    )

    held = asyncio.run(auto_review_gate.as_it_runs("ClickInComputerApp", args, context))
    assert isinstance(held, WaitsOnCard) and held.card_id is not None
    card = approvals.find_card(database_in_memory, held.card_id)
    assert card is not None
    approvals.start_sending(database_in_memory, held.card_id, card.payload, now=now)
    approvals.finish(database_in_memory, held.card_id, "sent")
    auto_review_blocks.decided(database_in_memory, held.card_id, "allowed_once", now=now)

    # First retry consumes the allowance, then fails because the window is on another Space.
    first = asyncio.run(auto_review_gate.as_it_runs("ClickInComputerApp", args, context))
    assert isinstance(first, LetGo) and first == LetGo("yes")
    restored = auto_review_gate.restore_allowance_if_unacted(
        "ClickInComputerApp",
        args,
        tool_error("The app's window is on another desktop.", code="not_found"),
        context,
        first,
    )
    assert restored is True
    assert (
        action_reviews.repeat(database_in_memory, child, "ClickInComputerApp", json.dumps(args))
        is None
    )

    # After FocusComputerApp, the second retry runs using the restored allowance and succeeds.
    second = asyncio.run(auto_review_gate.as_it_runs("ClickInComputerApp", args, context))
    assert isinstance(second, LetGo) and second == LetGo("yes")
    assert not auto_review_gate.restore_allowance_if_unacted(
        "ClickInComputerApp", args, json.dumps({"via": "events"}), context, second
    )
    assert (
        action_reviews.repeat(database_in_memory, child, "ClickInComputerApp", json.dumps(args))
        == "sent"
    )


def test_allowed_computer_click_does_not_restore_allowance_when_uncertain(
    database_in_memory: object,
) -> None:
    import asyncio
    import sqlite3

    from atlas.store import approvals, auto_review_blocks
    from atlas.store.reviewed_calls import LetGo
    from atlas.tools import auto_review_gate
    from atlas.tools.action_decision.decision import WaitsOnCard
    from atlas.tools.registry import JsonObject, ToolContext
    from atlas.tools.tool_outcome import tool_error

    assert isinstance(database_in_memory, sqlite3.Connection)
    _, context, now = _subagent_click_context(database_in_memory, "call-click-2")
    assert isinstance(context, ToolContext)
    args: JsonObject = {"pid": 72170, "x": 173, "y": 308}

    held = asyncio.run(auto_review_gate.as_it_runs("ClickInComputerApp", args, context))
    assert isinstance(held, WaitsOnCard) and held.card_id is not None
    card = approvals.find_card(database_in_memory, held.card_id)
    assert card is not None
    approvals.start_sending(database_in_memory, held.card_id, card.payload, now=now)
    approvals.finish(database_in_memory, held.card_id, "sent")
    auto_review_blocks.decided(database_in_memory, held.card_id, "allowed_once", now=now)
    first = asyncio.run(auto_review_gate.as_it_runs("ClickInComputerApp", args, context))
    assert isinstance(first, LetGo) and first == LetGo("yes")

    assert not auto_review_gate.restore_allowance_if_unacted(
        "ClickInComputerApp",
        args,
        tool_error("Helper timed out", uncertain=True),
        context,
        first,
    )
