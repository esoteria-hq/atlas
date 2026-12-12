"""The first time a request has Atlas use an app on the user's Mac, a chat card asks first ("Let
Atlas use Notes on your Mac?")."""

import json
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import files_computer
from atlas.store import approvals
from atlas.store.db import connect
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.model_calls import at_rest
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.reviewer import allowed, proposed, review, reviewed
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

NOTES = {
    "name": "Notes",
    "pid": 412,
    "bundle_id": "com.apple.Notes",
    "checks_bundle_id": True,
    "active": False,
}
WINDOW = {"id": 7, "title": "Acme call", "x": 100.0, "y": 80.0, "width": 900.0, "height": 600.0}
STATE = {
    "app": {**NOTES, "hidden": False},
    "window": WINDOW,
    "scale": 1.4,
    "windows": [WINDOW],
    "snapshot": "s1",
    "elements": [
        {
            "id": 6,
            "role": "AXButton",
            "title": "Open Acme note",
            "frame": {"x": 280, "y": 100, "width": 80, "height": 40},
        }
    ],
    "truncated": False,
}
NOT_ALLOWED = (
    "The user didn't allow Atlas to use Notes on their computer. Don't retry it; do the job"
    " another way or ask what they'd like."
)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"look_every": 0.01}


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _start(prompt: str) -> ToolCall:
    return ToolCall(
        "subagent_start",
        {"subagent_type": "userComputerUse", "description": "Acme note", "prompt": prompt},
        call_id="start",
    )


def _until(rpc: Rpc, done: Any, what: str) -> Any:
    deadline = time.monotonic() + HANG_GUARD
    while not (found := done()):
        assert time.monotonic() < deadline, what
        time.sleep(0.05)
    return found


def _card(rpc: Rpc) -> Json:
    def asked() -> list[Json]:
        return [c for c in rpc.call("approval.list")["cards"] if c["kind"] == "mac_app.use"]

    return _until(rpc, asked, "no app card")[-1]


def _card_now(card_id: str) -> approvals.Card:
    with closing(connect()) as database:
        card = approvals.find_card(database, card_id)
    assert card is not None
    return card


def _asked_in(session: str) -> int:
    with closing(connect()) as database:
        return database.execute(
            "SELECT COUNT(*) FROM approvals WHERE session_id=? AND kind='mac_app.use'", (session,)
        ).fetchone()[0]


def _settled(rpc: Rpc) -> None:
    _until(
        rpc,
        lambda: at_rest(rpc.call("task.list")["tasks"]),
        "tasks still running",
    )


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for body in fake_openai.requests
            for item in conversation(body)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def _lists_notes(mac: FakeMac) -> None:
    listed = mac.next_ask()
    assert listed["method"] == "apps.list"
    mac.answer(listed, {"apps": [{**NOTES, "hidden": False}]})


def _asks_for_notes(fake_openai: FakeOpenAI, *after: ToolCall | str) -> None:
    fake_openai.reply(_start("In Notes, open the Acme call note."), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("mac_app_list", {}, call_id="list"), when=_child)
    fake_openai.reply(ToolCall("mac_app_state", {"pid": 412}, call_id="state"), when=_child)
    for each in after:
        fake_openai.reply(each, when=_child)
    fake_openai.fallback_reply("The Acme note is open.", when=_parent)


def test_the_first_use_of_an_app_asks_and_allow_lets_the_call_run_with_changes_still_reviewed(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    click = {"pid": 412, "x": 300, "y": 120}
    review(fake_openai, allowed())
    _asks_for_notes(
        fake_openai,
        ToolCall("mac_app_state", {"pid": 412}, call_id="again"),
        ToolCall("mac_app_click", click, call_id="click"),
        "Status: done\nThe note is open.",
    )
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Open my Acme call note in Notes")
        _lists_notes(mac)
        card = _card(rpc)
        assert (card["session_id"], card["place"], card["status"]) == (session, "chat", "pending")
        assert card["heading"] == "Let Atlas use Notes on your Mac?"
        assert card["summary"] == "Atlas can see Notes and click and type in it"
        assert (card["no_word"], card["yes_word"], card["always_allow"]) == (
            "Don't allow",
            "Allow",
            True,
        )
        assert card["body"]["mac_app"] == {"app": "Notes"}

        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
        read = mac.next_ask()
        mac.answer(read, STATE)
        clicked = mac.next_ask()
        mac.answer(clicked, {"via": "ax_press"})
        _settled(rpc)

    assert (read["method"], clicked["method"]) == ("apps.state", "apps.click")
    assert _output(fake_openai, "state")["approval_id"] == card["id"]
    assert _card_now(card["id"]).status == "sent"
    assert [proposed(body)["tool"] for body in reviewed(fake_openai)] == ["ClickInComputerApp"]
    assert _asked_in(session) == 1


def test_always_allow_keeps_the_app_allowed_listed_in_settings_until_the_user_removes_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _asks_for_notes(
        fake_openai,
        ToolCall("mac_app_state", {"pid": 412}, call_id="again"),
        "Status: done\nRead it.",
    )
    first = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(first, "Read my Acme call note in Notes")
        _lists_notes(mac)
        card = _card(rpc)
        spoken = {"approval_id": card["id"], "decision": "always_allow", "by": "spoken"}
        with pytest.raises(RpcError, match="needs a click"):
            rpc.call("approval.decide", spoken)
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "always_allow"})
        mac.answer(mac.next_ask(), STATE)
        _settled(rpc)

        listed = rpc.call("mac_app_grants.list")["apps"]
        assert [(each["app"], each["bundle_id"]) for each in listed] == [
            ("Notes", "com.apple.Notes")
        ]
        assert _card_now(card["id"]).outcome == {
            "said": "The user allowed Atlas to use Notes on their computer from now on. Nothing"
            " has run yet: make the exact same ReadComputerAppState call again now, with the same"
            " arguments."
            " Auto Review still checks each change.",
            "always": True,
        }

        _asks_for_notes(fake_openai, "Status: done\nRead it.")
        second = rpc.call("session.create")["session_id"]
        rpc.submit(second, "Read my Acme call note in Notes again")
        _lists_notes(mac)
        read = mac.next_ask()
        assert read["method"] == "apps.state"
        mac.answer(read, STATE)
        _settled(rpc)
        assert _asked_in(second) == 0

        rpc.call("mac_app_grants.remove", {"bundle_id": "com.apple.Notes"})
        assert rpc.call("mac_app_grants.list")["apps"] == []
        _asks_for_notes(fake_openai, "Status: blocked\nWaiting for the user.")
        third = rpc.call("session.create")["session_id"]
        rpc.submit(third, "And once more")
        _lists_notes(mac)
        _until(rpc, lambda: _asked_in(third) == 1, "removed, it asks again")


def test_dont_allow_is_the_calls_refusal_and_the_request_never_asks_for_that_app_again(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _asks_for_notes(
        fake_openai,
        ToolCall("mac_app_state", {"pid": 412}, call_id="again"),
        "Status: blocked\nThe user didn't allow Notes.",
    )
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Open my Acme call note in Notes")
        _lists_notes(mac)
        card = _card(rpc)
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
        _settled(rpc)

    resumed = [body for body in fake_openai.requests if _child(body)][-2]
    assert NOT_ALLOWED in json.dumps(resumed)
    assert _output(fake_openai, "again") == {"error": NOT_ALLOWED, "category": "denied"}
    assert _card_now(card["id"]).status == "dismissed"
    assert _asked_in(session) == 1


def test_a_pid_no_app_call_named_is_refused_before_anything_is_asked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_start("In Notes, open the Acme call note."), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("mac_app_state", {"pid": 412}, call_id="state"), when=_child)
    fake_openai.reply("Status: blocked\nI don't know the app.", when=_child)
    fake_openai.fallback_reply("I couldn't tell which app.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps"):
        rpc.submit(session, "Open my Acme call note in Notes")
        _settled(rpc)

    assert "ListComputerApps or FindComputerApp first" in _output(fake_openai, "state")["error"]
    assert _asked_in(session) == 0


def test_an_ask_left_unanswered_expires_in_ten_minutes(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    _asks_for_notes(fake_openai, "Status: blocked\nNo answer.")
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Open my Acme call note in Notes")
        _lists_notes(mac)
        card = _card(rpc)
        clock.now = clock.now + timedelta(minutes=9)
        time.sleep(0.2)
        assert _card_now(card["id"]).status == "pending"
        clock.now = clock.now + timedelta(minutes=2)
        _until(rpc, lambda: _card_now(card["id"]).status == "dismissed", "not expired")

    assert _card_now(card["id"]).problem == (
        "The request to use Notes on the user's computer went unanswered, so nothing ran."
    )


def test_the_users_next_message_cancels_the_ask(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _asks_for_notes(fake_openai, "Status: blocked\nNo answer.")
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Open my Acme call note in Notes")
        _lists_notes(mac)
        card = _card(rpc)
        rpc.submit(session, "Never mind")
        _until(rpc, lambda: _card_now(card["id"]).status == "dismissed", "not cancelled")

    assert "new message" in (_card_now(card["id"]).problem or "")


def test_on_a_windows_pc_the_card_asks_about_the_pc_and_the_run_hears_its_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    notepad = {**NOTES, "name": "Notepad", "pid": 4380, "bundle_id": "Notepad.exe"}
    fake_openai.reply(_start("In Notepad, type a line."), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 4380}, call_id="state"), when=_child)
    fake_openai.reply("Status: blocked\nWaiting for the user.", when=_child)
    fake_openai.fallback_reply("Waiting for you.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps", device_id="pc-1", platform="windows") as pc:
        rpc.submit(session, "Type a line in Notepad")
        listed = pc.next_ask()
        pc.answer(listed, {"apps": [{**notepad, "hidden": False}]})
        card = _card(rpc)
        _settled(rpc)

    assert card["heading"] == "Let Atlas use Notepad on your PC?"
    assert card["account"] == "Your PC", card


def test_on_a_linux_computer_the_card_asks_about_the_computer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    calc = {**NOTES, "name": "LibreOffice Calc", "pid": 5210, "bundle_id": "libreoffice-calc"}
    fake_openai.reply(_start("In LibreOffice Calc, check the Q4 sheet."), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 5210}, call_id="state"), when=_child)
    fake_openai.reply("Status: blocked\nWaiting for the user.", when=_child)
    fake_openai.fallback_reply("Waiting for you.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps", device_id="linux-1", platform="linux") as linux_box:
        rpc.submit(session, "Check the Q4 sheet in LibreOffice Calc")
        listed = linux_box.next_ask()
        linux_box.answer(listed, {"apps": [{**calc, "hidden": False}]})
        card = _card(rpc)
        _settled(rpc)

    assert card["heading"] == "Let Atlas use LibreOffice Calc on your computer?"
    assert card["account"] == "Your computer", card


@pytest.mark.parametrize(
    ("platform", "beside_a_mac", "beside_a_windows_app", "beside_a_linux_app", "computer"),
    [
        (None, True, False, False, "Mac"),
        ("windows", False, True, False, "PC"),
        ("windows", True, True, False, "computer"),
        ("linux", False, False, True, "computer"),
        ("linux", False, False, False, None),
    ],
    ids=["a Mac app", "a Windows app", "Mac and Windows", "a Linux app", "no desktop app"],
)
def test_settings_names_the_computer_whose_apps_are_always_allowed_and_none_off_both(
    rpc: Rpc,
    platform: str | None,
    beside_a_mac: bool,
    beside_a_windows_app: bool,
    beside_a_linux_app: bool,
    computer: str | None,
) -> None:
    files_computer.set_computers(
        files_computer.FilesComputers(
            engine=platform,
            mac=beside_a_mac,
            commands=beside_a_mac,
            windows_app=beside_a_windows_app,
            linux_app=beside_a_linux_app,
        )
    )

    assert rpc.call("mac_app_grants.list")["computer"] == computer


def test_focusing_an_unapproved_app_asks_on_its_card_before_sending_apps_focus(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(_start("Bring Notes forward."), when=_parent)
    fake_openai.reply("On it.", when=_parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=_child)
    fake_openai.reply(ToolCall("FocusComputerApp", {"pid": 412}, call_id="focus"), when=_child)
    fake_openai.reply("Status: blocked\nWaiting for the user.", when=_child)
    fake_openai.fallback_reply("Waiting for you.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    with mac_on_the_line(client, "mac_apps") as mac:
        rpc.submit(session, "Focus Notes")
        mac.answer(mac.next_ask(), {"apps": [{**NOTES, "hidden": False}]})
        card = _card(rpc)
        _settled(rpc)

    assert card["heading"] == "Let Atlas use Notes on your Mac?"
    assert _card_now(card["id"]).payload["tool"] == "FocusComputerApp"
