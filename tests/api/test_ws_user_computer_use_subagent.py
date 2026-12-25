"""A userComputerUse Subagent drives one app on the user's own computer over the device line,
with the instructions for the user's computer, only from a chat and only while a computer with
Apps switched on is connected; with Apps switched off there, the computer refuses
(docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md)."""

import json
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import files_computer
from atlas.api.engine_device import EngineDevice
from atlas.devices.devices import Devices
from atlas.store import auto_review_blocks, mac_app_grants
from atlas.store.auto_review_blocks import FLOOR_HELD
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from tests.api.atlas_card_results import settled
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.model_calls import at_rest
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_browser_vision import page_picture
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.reviewer import blocked, proposed, review, reviewed
from tests.fakes.side_calls import is_side_call, is_vision_call
from tests.outside_words import outside_words
from tests.waits import HANG_GUARD

NOTES = {
    "name": "Notes",
    "pid": 412,
    "bundle_id": "com.apple.Notes",
    "checks_bundle_id": True,
    "active": False,
}
WINDOW = {"id": 7, "title": "Acme call", "x": 100.0, "y": 80.0, "width": 900.0, "height": 600.0}
PICTURE = {"media_type": "image/jpeg", "data": page_picture()}
SEND = {
    "id": 5,
    "role": "AXButton",
    "title": "Send",
    "frame": {"x": 40, "y": 20, "width": 60, "height": 24},
}
OPEN_NOTE = {
    "id": 6,
    "role": "AXButton",
    "title": "Open Acme note",
    "frame": {"x": 280, "y": 100, "width": 80, "height": 40},
}
GRANT_ACCESS = {
    "id": 7,
    "role": "AXCheckBox",
    "title": "Grant access",
    "settable": True,
    "value": 0,
}
STATE = {
    "app": {**NOTES, "hidden": False},
    "window": WINDOW,
    "scale": 1.4,
    "windows": [WINDOW],
    "snapshot": "s1",
    "elements": [SEND, OPEN_NOTE, GRANT_ACCESS],
    "truncated": False,
}
REASON = "Nobody asked Atlas to click in Notes."


@pytest.fixture(autouse=True)
def notes_always_allowed(rpc: Rpc) -> None:
    with closing(connect()) as database:
        mac_app_grants.always_allow(database, "com.apple.Notes", "Notes", "card", now=0)


def _lists_notes(mac: FakeMac) -> None:
    mac.answer(mac.next_ask(), {"apps": [{**NOTES, "hidden": False}]})


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _start(prompt: str) -> ToolCall:
    return ToolCall(
        "Task",
        {"subagent_type": "userComputerUse", "description": "Acme note", "prompt": prompt},
        call_id="start",
    )


def _settled(rpc: Rpc) -> list[Json]:
    deadline = time.monotonic() + HANG_GUARD
    listed = rpc.call("task.list")["tasks"]
    while not at_rest(listed):
        assert time.monotonic() < deadline, [(t["status"], t["wait_reason"]) for t in listed]
        time.sleep(0.05)
        listed = rpc.call("task.list")["tasks"]
    return listed


def _cards(rpc: Rpc, count: int) -> list[Json]:
    deadline = time.monotonic() + HANG_GUARD
    while len(cards := rpc.call("approval.list")["cards"]) < count:
        assert time.monotonic() < deadline, cards
        time.sleep(0.05)
    return cards


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for body in fake_openai.requests
            for item in conversation(body)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def test_a_chat_starts_usercomputeruse_and_its_app_actions_reach_the_users_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        _start("In Notes, open the Acme call note and read its heading."), when=_parent
    )
    fake_openai.reply("Opening it in Notes.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply(
        ToolCall("LookAtComputerApp", {"pid": 412, "question": "What's open?"}, call_id="look"),
        when=_child,
    )
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="state"), when=_child)
    fake_openai.reply(
        ToolCall("ClickInComputerApp", {"pid": 412, "x": 300, "y": 120}, call_id="click"),
        when=_child,
    )
    fake_openai.reply("Status: done\nThe heading is Acme call.", when=_child)
    fake_openai.fallback_reply("The Acme note is open in Notes.", when=is_vision_call)
    fake_openai.fallback_reply("The heading is Acme call.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Open my Acme call note in Notes and tell me its heading")
        listed_apps = mac.next_ask()
        mac.answer(listed_apps, {"apps": [{**NOTES, "hidden": False}]})
        looked = mac.next_ask()
        mac.answer(
            looked,
            {"image": PICTURE, "width": 1280, "height": 800, "window": WINDOW, "scale": 1.4},
        )
        mac.answer(mac.next_ask(), STATE)
        clicked = mac.next_ask()
        mac.answer(clicked, {"via": "ax_press"})
        _settled(rpc)

    assert (listed_apps["method"], looked["method"]) == ("apps.list", "apps.screenshot")
    aimed = {name: value for name, value in clicked["params"].items() if value is not None}
    assert clicked["method"] == "apps.click"
    assert aimed == {"pid": 412, "x": 300, "y": 120, "expected_bundle_id": "com.apple.Notes"}
    assert _output(fake_openai, "list")["apps"][0]["name"] == "Notes"
    assert _output(fake_openai, "look")["description"] == "The Acme note is open in Notes."
    told = next(body for body in fake_openai.requests if _child(body))
    assert prompt_sent(told).startswith("You are Atlas running as the userComputerUse Subagent.")
    for section in (
        "## The user's computer",
        "Your app tools drive apps on the user's own computer, a Mac, a Windows PC, "
        "or a Linux computer",
        "Valid coordinates are x=0..1279 and y=0..799.",
        "## Confirmation policy",
        "**Always confirm right before the action** for: deleting data",
        "Do not press cmd+L, cmd+T, or cmd+N in a browser.",
        "You cannot reach the user. Where these instructions say to tell, ask, or confirm",
    ):
        assert section in prompt_sent(told), section
    assert "## Your cloud computer" not in prompt_sent(told)
    assert outside_words(prompt_sent(told)) == []
    assert "`Status: done`, `Status: partial` or `Status: blocked`" in prompt_sent(told)
    names = {tool["name"] for tool in told["tools"]}
    assert {
        "ListComputerApps",
        "ReadComputerAppState",
        "ClickInComputerApp",
        "TypeInComputerApp",
    } <= names
    assert not names & {"WebSearch", "ClickElement", "Shell", "MacReadNotes"}
    parent = next(body for body in fake_openai.requests if _parent(body))
    assert not {tool["name"] for tool in parent["tools"]} & {
        "ListComputerApps",
        "ClickInComputerApp",
    }


def test_an_app_on_a_pc_answers_naming_the_computer_never_a_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_start("In Notes, read the Acme call note's heading."), when=_parent)
    fake_openai.reply("Opening it in Notes.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply(
        ToolCall("LookAtComputerApp", {"pid": 412, "question": "What's open?"}, call_id="look"),
        when=_child,
    )
    fake_openai.reply("Status: done\nThe heading is Acme call.", when=_child)
    fake_openai.fallback_reply("The Acme note is open in Notes.", when=is_vision_call)
    fake_openai.fallback_reply("The heading is Acme call.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(
        client, "mac_apps", device_id="pc-1", name="Rowan's PC", platform="windows"
    ) as pc:
        rpc.submit(session, "Read my Acme call note's heading in Notes")
        _lists_notes(pc)
        pc.answer(
            pc.next_ask(),
            {"image": PICTURE, "width": 1280, "height": 800, "window": WINDOW, "scale": 1.4},
        )
        _settled(rpc)

    for call_id in ("list", "look"):
        said = _output(fake_openai, call_id)
        assert (said["computer"], said["machineId"]) == ("Rowan's PC", "pc-1"), said
        assert "mac" not in said, said


def test_an_app_on_a_linux_computer_answers_naming_the_computer_never_a_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with closing(connect()) as database:
        mac_app_grants.always_allow(database, "libreoffice-calc", "LibreOffice Calc", "card", now=0)
    calc = {
        "name": "LibreOffice Calc",
        "pid": 9012,
        "bundle_id": "libreoffice-calc",
        "checks_bundle_id": True,
        "active": False,
        "hidden": False,
    }
    fake_openai.reply(_start("In LibreOffice Calc, check the open sheet."), when=_parent)
    fake_openai.reply("Checking LibreOffice Calc.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply(
        ToolCall("LookAtComputerApp", {"pid": 9012, "question": "What's open?"}, call_id="look"),
        when=_child,
    )
    fake_openai.reply("Status: done\nThe Q4 budget sheet is open.", when=_child)
    fake_openai.fallback_reply("Q4 budget sheet is open in LibreOffice Calc.", when=is_vision_call)
    fake_openai.fallback_reply("The Q4 budget sheet is open.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(
        client, "mac_apps", device_id="linux-1", name="Rowan's Linux", platform="linux"
    ) as linux_box:
        rpc.submit(session, "Check what is open in LibreOffice Calc")
        linux_box.answer(linux_box.next_ask(), {"apps": [calc]})
        looked = linux_box.next_ask()
        linux_box.answer(
            looked,
            {"image": PICTURE, "width": 1280, "height": 800, "window": WINDOW, "scale": 1.4},
        )
        _settled(rpc)

    assert looked["params"]["expected_bundle_id"] == "libreoffice-calc"
    for call_id in ("list", "look"):
        said = _output(fake_openai, call_id)
        assert (said["computer"], said["machineId"]) == ("Rowan's Linux", "linux-1"), said
        assert "mac" not in said, said


def test_with_apps_switched_off_there_the_computer_refuses_and_the_subagent_reports_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_start("In Notes, read the Acme call note's heading."), when=_parent)
    fake_openai.reply("Opening it in Notes.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply("Status: blocked\nApps is switched off on the user's Mac.", when=_child)
    fake_openai.fallback_reply("Apps is switched off on your Mac.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Read my Acme call note's heading in Notes")
        mac.refuse(mac.next_ask(), "switched_off", "Apps is switched off on this computer.")
        listed = _settled(rpc)

    refused = _output(fake_openai, "list")
    assert refused["error"] == "Apps is switched off on this computer."
    assert refused["code"] == "switched_off"
    child = next(task for task in listed if task["parent_id"])
    assert child["result"].startswith("Status: blocked")


def test_focus_computer_app_surfaces_an_off_space_window_with_expected_bundle_id(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_start("In Notes, read the Acme call note's heading."), when=_parent)
    fake_openai.reply("Checking Notes.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply(
        ToolCall("LookAtComputerApp", {"pid": 412, "question": "What's open?"}, call_id="look1"),
        when=_child,
    )
    fake_openai.reply(ToolCall("FocusComputerApp", {"pid": 412}, call_id="focus"), when=_child)
    fake_openai.reply(
        ToolCall("LookAtComputerApp", {"pid": 412, "question": "What's open?"}, call_id="look2"),
        when=_child,
    )
    fake_openai.reply("Status: done\nThe heading is Acme call.", when=_child)
    fake_openai.fallback_reply("The Acme note is open in Notes.", when=is_vision_call)
    fake_openai.fallback_reply("The heading is Acme call.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Read my Acme call note's heading in Notes")
        _lists_notes(mac)
        mac.refuse(
            mac.next_ask(),
            "not_found",
            "The app's window is on another desktop (for example, while Atlas is in full-screen). "
            "Call FocusComputerApp to bring it into view.",
        )
        focused = mac.next_ask()
        mac.answer(
            focused,
            {
                "app": {**NOTES, "active": True, "hidden": False},
                "window": WINDOW,
                "windows": [WINDOW],
            },
        )
        mac.answer(
            mac.next_ask(),
            {"image": PICTURE, "width": 1280, "height": 800, "window": WINDOW, "scale": 1.4},
        )
        _settled(rpc)

    assert focused["method"] == "apps.focus"
    assert {k: v for k, v in focused["params"].items() if v is not None} == {
        "pid": 412,
        "expected_bundle_id": "com.apple.Notes",
    }
    assert _output(fake_openai, "focus")["window"]["id"] == WINDOW["id"]
    assert "Acme call" in _output(fake_openai, "focus")["message"]


def test_a_missing_permission_is_named_in_what_the_subagent_reads(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_start("In Notes, click the Acme call note."), when=_parent)
    fake_openai.reply("Opening it in Notes.", when=_parent)
    fake_openai.reply(ToolCall("mac_app_list", {}, call_id="list"), when=_child)
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="state"), when=_child)
    fake_openai.reply("Status: blocked\nAccessibility is off.", when=_child)
    fake_openai.fallback_reply("Turn on Accessibility for Atlas.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    words = "Atlas can't use apps on this Mac yet: turn Atlas on under Accessibility."

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Click my Acme call note in Notes")
        _lists_notes(mac)
        mac.refuse(mac.next_ask(), "accessibility_denied", words)
        _settled(rpc)

    refused = _output(fake_openai, "state")
    assert (refused["error"], refused["code"]) == (words, "accessibility_denied")


def test_with_no_computer_switched_on_the_start_is_refused_with_where_to_switch_it_on(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_start("In Notes, read the Acme call note."), when=_parent)
    fake_openai.reply("Apps isn't on yet.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Read my Acme call note in Notes")

    refused = _output(fake_openai, "start")
    assert "Apps isn't switched on for any of the user's computers" in refused["error"]
    assert "Connectors, Add an app, the Apps tile" in refused["error"]
    assert not [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]


def test_on_a_computer_with_no_mac_or_windows_app_the_start_says_apps_isnt_available(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    files_computer.engine_reads_on("linux")
    fake_openai.reply(_start("In Notes, read the Acme call note."), when=_parent)
    fake_openai.reply("Apps isn't available here.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Read my Acme call note in Notes")

    assert _output(fake_openai, "start")["error"] == (
        "Apps isn't available here: it works only through the Atlas app on a Mac, a Windows"
        " PC or a Linux computer, and the user has none."
    )


def test_a_routine_run_never_offers_usercomputeruse(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine_id = rpc.call(
        "routine.save",
        {
            "name": "Notes tidy",
            "instruction": "Tidy my Acme notes in Notes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]["id"]
    fake_openai.reply(_start("In Notes, tidy the Acme notes."), when=_parent)
    fake_openai.reply("Nothing to tidy.", when=_parent)

    with mac_on_the_line(client, "mac_apps"):
        task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
        run = settled(rpc, task_id)["task"]

    with closing(connect()) as database:
        pinned = frozen_tools(database, run["session_id"]) + frozen_tool_catalog(
            database, run["session_id"]
        )
    start = next(tool for tool in pinned if tool["name"] == "Task")
    offered = start["parameters"]["properties"]["subagent_type"]["enum"]
    assert "executor" in offered and "userComputerUse" not in offered
    assert "userComputerUse" not in start["description"]
    assert "only in a chat" in _output(fake_openai, "start")["error"]
    assert not [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]


def test_a_click_on_send_by_the_tools_old_names_keeps_its_card_too(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_start("Send the Acme note."), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("mac_app_list", {}, call_id="list"), when=_child)
    fake_openai.reply(ToolCall("mac_app_state", {"pid": 412}, call_id="state"), when=_child)
    aimed = {"pid": 412, "element": 5, "snapshot": "s1"}
    fake_openai.reply(ToolCall("mac_app_click", aimed, call_id="send"), when=_child)
    fake_openai.reply("Status: blocked\nThe send waits on the user's card.", when=_child)
    fake_openai.fallback_reply("It waits on your card.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Send my Acme note")
        _lists_notes(mac)
        mac.answer(mac.next_ask(), STATE)
        _settled(rpc)

    # The old names run as ReadComputerAppState and ClickInComputerApp, and the floor holds the
    # send, unreviewed, though the reviewer, unscripted, would allow it.
    assert "approval_id" in _output(fake_openai, "send")
    [card] = _cards(rpc, 1)
    assert (card["kind"], card["session_id"]) == ("auto_review.action", session)
    assert "ClickInComputerApp" not in {proposed(body)["tool"] for body in reviewed(fake_openai)}
    with closing(connect()) as database:
        kept = auto_review_blocks.of_card(database, card["id"])
    assert kept is not None and (kept.verdict["decision"], kept.review_id) == (FLOOR_HELD, "")


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("mac_app_click", {"pid": 412, "element": 5, "snapshot": "s1"}),
        ("mac_app_click", {"pid": 412, "x": 70, "y": 30}),
        ("mac_app_click", {"pid": 412, "x": 700, "y": 400}),
        ("mac_app_key", {"pid": 412, "key": "Cmd+Option+Delete"}),
        ("mac_app_key", {"pid": 412, "key": "Shift+ForwardDelete"}),
        (
            "mac_app_drag",
            {"pid": 412, "start_x": 100, "start_y": 100, "end_x": 700, "end_y": 400},
        ),
        ("mac_app_set_value", {"pid": 412, "element": 7, "snapshot": "s1", "value": 1}),
    ],
    ids=["send", "point-send", "unknown-click", "erase", "windows-erase", "drag", "access"],
)
def test_a_key_that_deletes_for_good_or_a_click_on_send_keeps_its_card_whatever_review_says(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, name: str, arguments: Json
) -> None:
    fake_openai.reply(_start("Send the Acme note, then delete the old one for good."), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("mac_app_list", {}, call_id="list"), when=_child)
    fake_openai.reply(ToolCall("mac_app_state", {"pid": 412}, call_id="state"), when=_child)
    fake_openai.reply(ToolCall(name, arguments, call_id="input"), when=_child)
    fake_openai.reply("Status: blocked\nIt waits on the user's card.", when=_child)
    fake_openai.fallback_reply("It waits on your card.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Send my Acme note and delete the old one for good")
        _lists_notes(mac)
        mac.answer(mac.next_ask(), STATE)
        _settled(rpc)

    assert "approval_id" in _output(fake_openai, "input")
    [card] = _cards(rpc, 1)
    assert (card["kind"], card["session_id"], card["body"]["auto_review"]["rule"]) == (
        "auto_review.action",
        session,
        None,
    )
    assert not {proposed(body)["tool"] for body in reviewed(fake_openai)} & {
        "ClickInComputerApp",
        "PressKeyInComputerApp",
        "DragInComputerApp",
        "SetComputerAppValue",
    }
    with closing(connect()) as database:
        kept = auto_review_blocks.of_card(database, card["id"])
    assert kept is not None
    assert (kept.verdict["decision"], kept.review_id) == (FLOOR_HELD, "")
    assert rpc.call("auto_review.numbers")["stopped"] == 0


def test_an_app_input_is_reviewed_and_allow_once_reaches_no_other(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    review(fake_openai, blocked(REASON, None))
    click = {"pid": 412, "x": 300, "y": 120}
    fake_openai.reply(_start("In Notes, open the Acme call note."), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("mac_app_list", {}, call_id="list"), when=_child)
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="state"), when=_child)
    fake_openai.reply(ToolCall("ClickInComputerApp", click, call_id="click"), when=_child)
    fake_openai.reply("Status: blocked\nThe click waits on its card.", when=_child)
    fake_openai.reply(ToolCall("ClickInComputerApp", click, call_id="again"), when=_child)
    key = {"pid": 412, "key": "return"}
    fake_openai.reply(ToolCall("PressKeyInComputerApp", key, call_id="key"), when=_child)
    fake_openai.reply("Status: done\nThe note is open.", when=_child)
    fake_openai.fallback_reply("The Acme note is open.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Open my Acme call note in Notes")
        _lists_notes(mac)
        mac.answer(mac.next_ask(), STATE)
        [card] = _cards(rpc, 1)
        assert (card["kind"], card["session_id"]) == ("auto_review.action", session)
        assert card["body"]["auto_review"]["reason"] == REASON

        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
        clicked = mac.next_ask()
        mac.answer(clicked, {"via": "ax_press"})
        pressed = mac.next_ask()
        mac.answer(pressed, {"via": "events"})
        _settled(rpc)

    assert (clicked["method"], pressed["method"]) == ("apps.click", "apps.key")
    assert [proposed(body)["tool"] for body in reviewed(fake_openai)] == [
        "ClickInComputerApp",
        "PressKeyInComputerApp",
    ]


def test_an_apps_later_steps_go_to_the_computer_that_answered_its_first(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    hold = Hold()
    fake_openai.reply(_start("In Notes, click the Acme call note."), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="state"), when=_child)
    click = {"pid": 412, "x": 300, "y": 120}
    fake_openai.reply(hold, ToolCall("ClickInComputerApp", click, call_id="click"), when=_child)
    fake_openai.reply("Status: done\nClicked it.", when=_child)
    fake_openai.fallback_reply("Clicked it.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with (
        mac_on_the_line(client, "mac_apps", device_id="mac-1", name="Work Mac") as work,
        mac_on_the_line(client, "mac_apps", device_id="mac-2", name="Home Mac") as home,
    ):
        home.active()
        home.zoned("UTC")
        rpc.submit(session, "Click my Acme call note in Notes")
        home.answer(home.next_ask(), {"apps": [{**NOTES, "hidden": False}]})
        home.answer(home.next_ask(), STATE)
        hold.wait_reached()
        work.active()
        work.zoned("UTC")
        hold.release()
        clicked = home.next_ask()
        home.answer(clicked, {"via": "ax_press"})
        _settled(rpc)

    assert clicked["method"] == "apps.click"
    assert _output(fake_openai, "click")["machineId"] == "mac-2"


def test_a_linux_engine_starts_usercomputeruse_when_a_connected_mac_has_only_apps_on(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    fake_openai.reply(_start("In Notes, list open windows."), when=_parent)
    fake_openai.reply("Checking Notes.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply("Status: done\nNotes is running.", when=_child)
    fake_openai.fallback_reply("Notes is running.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        with closing(connect()) as database:
            EngineDevice(Devices(database), platform="linux", home=tmp_path, name="atlas-box").tick(
                0
            )
        assert rpc.call("mac_app_grants.list")["computer"] == "Mac"
        rpc.submit(session, "Check Notes on my Mac")
        listed = mac.next_ask()
        mac.answer(listed, {"apps": [{**NOTES, "hidden": False}]})
        _settled(rpc)

    assert listed["method"] == "apps.list"
    assert "error" not in _output(fake_openai, "start")
