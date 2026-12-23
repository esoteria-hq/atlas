"""A Compose press uses only the desktop that sent a readable window, with the usual grants."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER, DRIVES_THE_USERS_SCREEN
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.api.test_ws_compose_picture import PICTURE
from tests.api.test_ws_user_computer_use_subagent import NOTES, STATE
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_vision_call

SCREEN = {"app": "Notes", "image": PICTURE}
PRESS = {"device_id": "here", "instruction": "Open the Acme note here.", "screen": SCREEN}


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


def _tools(request: Json) -> set[str]:
    return {tool["name"] for tool in request["tools"]} & DRIVES_THE_USERS_COMPUTER


def test_a_press_asks_to_use_notes_then_checks_the_click_on_this_mac_and_answers_in_place(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read-again"))
    aim = {"pid": 412, "element": 6, "snapshot": "s1"}
    fake_openai.reply(ToolCall("ClickInComputerApp", aim, call_id="open"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="check"))
    fake_openai.reply("[to type]\nThe Acme note is open.")
    with (
        mac_on_the_line(client, "mac_apps", device_id="here") as mac,
        mac_on_the_line(client, "mac_apps", "mac_screen_control", device_id="other") as other,
    ):
        press = rpc.call("compose.submit", PRESS)
        listed = mac.next_ask()
        assert listed["method"] == "apps.list"
        mac.answer(listed, {"apps": [{**NOTES, "hidden": False}]})
        first = rpc.events_until_complete()
        grant = card_of(first)
        assert first[-1]["payload"]["text"] == ""
        assert "Leave the computer unchanged" in prompt_sent(fake_openai.requests[0])
        assert grant["kind"] == "mac_app.use"
        assert not _tools(fake_openai.requests[0]) & DRIVES_THE_USERS_SCREEN
        assert "ClickInComputerApp" in _tools(fake_openai.requests[0])
        assert mac.asks_nothing_for(0.05)
        decide(rpc, grant, "approve")
        state = mac.next_ask()
        assert state["method"] == "apps.state"
        mac.answer(state, STATE)
        click = mac.next_ask()
        assert click["method"] == "apps.click"
        assert click["params"]["expected_bundle_id"] == "com.apple.Notes"
        mac.answer(click, {"via": "ax_press"})
        checked = mac.next_ask()
        assert checked["method"] == "apps.state"
        mac.answer(checked, {**STATE, "snapshot": "s2"})
        result = rpc.events_until_complete()[-1]
        assert result["session_id"] == press["session_id"]
        assert result["payload"]["text"] == "The Acme note is open."
        assert result["payload"]["acted"] and not result["payload"]["to_type"]
        assert other.asks_nothing_for(0.05)


@pytest.mark.parametrize("body", ["[to read]", "[to type]\n   "])
def test_a_press_that_used_the_computer_but_ends_with_a_bare_marker_leaves_a_visible_answer(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, body: str
) -> None:
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
    fake_openai.reply(body)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", PRESS)
        mac.answer(mac.next_ask(), {"apps": [{**NOTES, "hidden": False}]})
        used = rpc.events_until_complete()[-1]["payload"]
        fake_openai.reply(body)
        rpc.call("compose.submit", {**PRESS, "instruction": "Thanks, that is all."})
        unused = rpc.events_until_complete()[-1]["payload"]

    assert used["text"] == "I couldn’t confirm a result. Check the app before trying again."
    assert used["to_type"] is False
    assert unused["text"].strip() == ""


@pytest.mark.parametrize(
    "overrides",
    [
        {"device_id": None},
        {"device_id": "missing"},
        {"screen": {"app": "Notes"}},
        {"screen": {"app": "Notes", "image": {**PICTURE, "data": "not-an-image"}}},
        {"screen": {**SCREEN, "unseen": "private"}},
        {"screen": {**SCREEN, "app": "1Password 8"}},
        {"screen": {**SCREEN, "url": "https://accounts.google.com/signin"}},
    ],
)
def test_a_later_unreadable_press_cannot_reuse_the_previous_desktop(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, overrides: Json
) -> None:
    fake_openai.reply("[to read]\nNotes.")
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
    fake_openai.reply("[to read]\nI couldn't see this window.")
    with mac_on_the_line(client, "mac_apps", "mac_screen_control", device_id="here") as mac:
        press = rpc.call("compose.submit", {**PRESS, "instruction": "Where am I?"})
        rpc.events_until_complete()
        assert "ListComputerApps" in _tools(fake_openai.requests[0])
        later = rpc.call("compose.submit", {**PRESS, **overrides})
        assert later["session_id"] == press["session_id"]
        rpc.events_until_complete()
        assert not _tools(fake_openai.requests[-1])
        assert mac.asks_nothing_for(0.05)


def test_the_screen_waits_for_a_click_on_its_lease_and_stop_cancels_the_observation(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="before"))
    fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="after"))
    fake_openai.fallback_reply("A window.", when=is_vision_call)
    with mac_on_the_line(client, "mac_screen_control", device_id="here") as mac:
        press = rpc.call("compose.submit", PRESS)
        grant = card_of(rpc.events_until_complete())
        assert grant["kind"] == "screen_control.lease" and grant["click_only"]
        assert _tools(fake_openai.requests[0]) == DRIVES_THE_USERS_SCREEN
        with pytest.raises(RpcError, match="needs a click"):
            rpc.call(
                "approval.decide",
                {"approval_id": grant["id"], "decision": "approve", "by": "spoken"},
            )
        assert mac.asks_nothing_for(0.05)
        decide(rpc, grant, "approve")
        started = mac.next_ask()
        assert started["method"] == "screen.lease_start"
        lease = started["params"]["lease_id"]
        mac.answer(
            started,
            {"lease_id": lease, "active": True, "suspended": False, "expires_at": 9999.0},
        )
        look = mac.next_ask()
        assert look["method"] == "screen.screenshot"
        assert look["params"]["lease_id"] == lease
        rpc.call("session.interrupt", {"session_id": press["session_id"]})
        ended = mac.next_ask()
        assert ended["method"] == "screen.lease_end"
        assert ended["params"] == {"lease_id": lease, "reason": "stopped"}
        mac.answer(ended, {"lease_id": lease, "ended": True})
        assert mac.next_cancel() == look["id"]
        assert rpc.events_until_complete()[-1]["payload"]["status"] == "interrupted"


def test_only_the_switches_on_the_desktop_that_pressed_count(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("[to read]\nSelect Acme.")
    fake_openai.reply("[to read]\nClick Acme in the list on the left.")
    with (
        mac_on_the_line(client, device_id="here") as here,
        mac_on_the_line(client, "mac_apps", "mac_screen_control", device_id="other") as other,
    ):
        press = {**PRESS, "instruction": "Show me where to find the Acme note."}
        rpc.call("compose.submit", press)
        rpc.events_until_complete()
        assert not _tools(fake_openai.requests[0])
        here.switch("mac_apps")
        rpc.call("compose.submit", press)
        rpc.events_until_complete()
        offered = _tools(fake_openai.requests[-1])
        assert offered == DRIVES_THE_USERS_COMPUTER - DRIVES_THE_USERS_SCREEN
        assert here.asks_nothing_for(0.05)
        assert other.asks_nothing_for(0.05)


@pytest.mark.parametrize("sender", ["desktop-a", "desktop-b", None])
def test_a_signed_in_desktop_can_only_name_its_own_line(
    client: TestClient, fake_openai: FakeOpenAI, sender: str | None
) -> None:
    headers = {"x-atlas-device": sender, "x-atlas-device-kind": "desktop"} if sender else {}
    fake_openai.reply("[to read]\nSelect Acme.")
    with (
        client.websocket_connect("/ws", headers=headers) as socket,
        mac_on_the_line(client, "mac_apps", device_id="here", signed_in_as="desktop-a"),
    ):
        rpc = Rpc(socket)
        rpc.call("compose.submit", PRESS)
        rpc.events_until_complete()
        assert bool(_tools(fake_openai.requests[0])) == (sender == "desktop-a")


def test_even_a_readable_press_cannot_follow_a_pid_into_a_password_manager(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"))
    fake_openai.reply("[to read]\nI can't use a password manager here.")
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", PRESS)
        listed = mac.next_ask()
        protected = {**NOTES, "name": "1Password 8", "bundle_id": "com.1password", "hidden": False}
        mac.answer(listed, {"apps": [protected]})
        events = rpc.events_until_complete()
        assert not any(event["type"] == "approval.request" for event in events)
        assert "password manager" in events[-1]["payload"]["text"]
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize("ending", ["redial", "expired", "switch_off"])
def test_a_grant_cannot_revive_control_after_the_press_loses_its_desktop(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, ending: str
) -> None:
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"))
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", PRESS)
        mac.answer(mac.next_ask(), {"apps": [{**NOTES, "hidden": False}]})
        grant = card_of(rpc.events_until_complete())
        if ending != "redial":
            if ending == "expired":
                clock.now += timedelta(minutes=11)
            else:
                mac.switch()
            with pytest.raises(RpcError):
                decide(rpc, grant, "approve")
            assert mac.asks_nothing_for(0.05)
            return
    with mac_on_the_line(client, "mac_apps", device_id="here") as reconnected:
        with pytest.raises(RpcError):
            decide(rpc, grant, "approve")
        assert reconnected.asks_nothing_for(0.05)


def test_a_screen_input_requires_a_new_look_before_another_input(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="before"))
    fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="after"))
    target = {"observation_id": "only-once", "x": 420, "y": 260}
    fake_openai.reply(ToolCall("MoveComputerScreen", target, call_id="point"))
    fake_openai.reply(ToolCall("MoveComputerScreen", {**target, "x": 500}, call_id="stale"))
    fake_openai.reply("[to read]\nThe pointer moved.")
    fake_openai.fallback_reply("Acme is at (420, 260).", when=is_vision_call)
    with mac_on_the_line(client, "mac_screen_control", device_id="here") as mac:
        rpc.call("compose.submit", {**PRESS, "instruction": "Move my pointer to Acme."})
        grant = card_of(rpc.events_until_complete())
        decide(rpc, grant, "approve")
        started = mac.next_ask()
        assert started["method"] == "screen.lease_start"
        lease = started["params"]["lease_id"]
        mac.answer(
            started,
            {"lease_id": lease, "active": True, "suspended": False, "expires_at": 9999.0},
        )
        look = mac.next_ask()
        assert look["method"] == "screen.screenshot"
        mac.answer(
            look,
            {
                "observation_id": "only-once",
                "image": PICTURE,
                "width": 140,
                "height": 90,
                "screen_bounds": {"x": 0, "y": 0, "width": 1400, "height": 900},
                "scale": 0.1,
                "excluded_rects": [],
            },
        )
        move = mac.next_ask()
        assert move["method"] == "screen.move"
        assert move["params"] == {"lease_id": lease, **target}
        mac.answer(move, {"via": "events"})
        result = rpc.events_until_complete()[-1]
        assert result["payload"]["text"] == "The pointer moved."
        assert result["payload"]["acted"]
        ended = mac.next_ask()
        assert ended["method"] == "screen.lease_end"
        assert ended["params"]["lease_id"] == lease
        mac.answer(ended, {"lease_id": lease, "ended": True})
        assert mac.asks_nothing_for(0.05)


def test_an_app_grant_does_not_approve_a_send_button(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read-again"))
    send = {"pid": 412, "element": 5, "snapshot": "s1"}
    fake_openai.reply(ToolCall("ClickInComputerApp", send, call_id="send"))
    fake_openai.reply("[to read]\nI need your approval before I can send this.")
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        press = rpc.call("compose.submit", {**PRESS, "instruction": "Send this note."})
        mac.answer(mac.next_ask(), {"apps": [{**NOTES, "hidden": False}]})
        grant = card_of(rpc.events_until_complete())
        assert grant["kind"] == "mac_app.use"
        decide(rpc, grant, "approve")
        state = mac.next_ask()
        assert state["method"] == "apps.state"
        mac.answer(state, STATE)
        held = card_of(rpc.events_until_complete())
        assert held["session_id"] == press["session_id"]
        assert held["kind"] == "auto_review.action"
        assert not held["always_allow"]
        assert mac.asks_nothing_for(0.05)


def test_finding_an_app_cannot_launch_it_from_a_press(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    launch = {"name": "Notes", "launch": True}
    fake_openai.reply(ToolCall("FindComputerApp", launch, call_id="launch"))
    fake_openai.reply("[to read]\nPlease open Notes first.")
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", PRESS)
        events = rpc.events_until_complete()
        assert events[-1]["payload"]["text"] == "Please open Notes first."
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize("status", [{"active": False}, {"lease_id": "old"}, {"suspended": True}])
def test_a_click_alone_does_not_start_screen_control_if_the_mac_did_not_confirm(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, status: Json
) -> None:
    fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="before"))
    fake_openai.reply("[to read]\nScreen control did not start.")
    with mac_on_the_line(client, "mac_screen_control", device_id="here") as mac:
        rpc.call("compose.submit", PRESS)
        grant = card_of(rpc.events_until_complete())
        decide(rpc, grant, "approve")
        started = mac.next_ask()
        assert started["method"] == "screen.lease_start"
        lease = started["params"]["lease_id"]
        mac.answer(started, {"lease_id": lease, "active": True, "suspended": False, **status})
        # Whatever it did start is given back.
        end = mac.next_ask()
        assert (end["method"], end["params"]["lease_id"]) == ("screen.lease_end", lease)
        mac.answer(end, {"lease_id": lease, "ended": True})
        assert updates_until_settled(rpc)[-1]["status"] == "failed"
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize(
    ("tool", "point"),
    [
        ("ClickComputerScreen", {"x": 0, "y": 50}),
        ("ClickComputerScreen", {"x": -1390, "y": -40}),
        ("MoveComputerScreen", {"x": -1400.5, "y": -50}),
        ("MoveComputerScreen", {"x": -20, "y": 850}),
        ("ScrollComputerScreen", {"x": -45, "y": -50.5, "direction": "up"}),
        ("DragComputerScreen", {"start_x": -5, "start_y": 0, "end_x": 1, "end_y": 0}),
        ("DragComputerScreen", {"start_x": -1390, "start_y": -40, "end_x": -12, "end_y": 12}),
    ],
)
def test_a_spoken_press_can_only_point_at_an_observed_unmasked_location(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, tool: str, point: Json
) -> None:
    fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="before"))
    fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id="after"))
    fake_openai.reply(ToolCall(tool, {"observation_id": "left", **point}, call_id="invalid"))
    edge = {"observation_id": "left", "x": -1400, "y": -50}
    fake_openai.reply(ToolCall("MoveComputerScreen", edge, call_id="safe"))
    fake_openai.reply("[to read]\nI moved to the top left.")
    fake_openai.fallback_reply("The top left is (-1400, -50).", when=is_vision_call)
    with mac_on_the_line(client, "mac_screen_control", device_id="here") as mac:
        rpc.call("compose.submit", {**PRESS, "instruction": "Move to the top left of the display."})
        grant = card_of(rpc.events_until_complete())
        decide(rpc, grant, "approve")
        started = mac.next_ask()
        lease = started["params"]["lease_id"]
        mac.answer(
            started,
            {"lease_id": lease, "active": True, "suspended": False, "expires_at": 9999.0},
        )
        look = mac.next_ask()
        assert look["method"] == "screen.screenshot"
        mac.answer(
            look,
            {
                "observation_id": "left",
                "image": PICTURE,
                "width": 140,
                "height": 90,
                "screen_bounds": {"x": -1400, "y": -50, "width": 1400, "height": 900},
                "scale": 0.1,
                "excluded_rects": [{"x": -1390, "y": -40, "width": 50, "height": 30}],
            },
        )
        move = mac.next_ask()
        assert move["method"] == "screen.move"
        assert move["params"] == {"lease_id": lease, **edge}
        mac.answer(move, {"via": "events"})
        ended = mac.next_ask()
        assert ended["method"] == "screen.lease_end"
        mac.answer(ended, {"lease_id": lease, "ended": True})
        assert rpc.events_until_complete()[-1]["payload"]["acted"]


def test_failed_new_capture_cannot_reuse_the_previous_display(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    for attempt in ("initial", "first", "failed"):
        fake_openai.reply(ToolCall("LookAtComputerScreen", {}, call_id=attempt))
    fake_openai.reply(
        ToolCall(
            "MoveComputerScreen", {"observation_id": "gone", "x": 10, "y": 20}, call_id="point"
        )
    )
    fake_openai.reply("[to read]\nI could not capture the display again.")
    fake_openai.fallback_reply("Top left.", when=is_vision_call)
    with mac_on_the_line(client, "mac_screen_control", device_id="here") as mac:
        rpc.call("compose.submit", {**PRESS, "instruction": "Move to the top left of the display."})
        grant = card_of(rpc.events_until_complete())
        decide(rpc, grant, "approve")
        started = mac.next_ask()
        lease = started["params"]["lease_id"]
        mac.answer(
            started, {"lease_id": lease, "active": True, "suspended": False, "expires_at": 9999.0}
        )
        look = mac.next_ask()
        assert look["method"] == "screen.screenshot"
        mac.answer(
            look,
            {
                "observation_id": "gone",
                "image": PICTURE,
                "width": 140,
                "height": 90,
                "screen_bounds": {"x": 0, "y": 0, "width": 1400, "height": 900},
                "scale": 0.1,
                "excluded_rects": [],
            },
        )
        retry = mac.next_ask()
        assert retry["method"] == "screen.screenshot"
        mac.refuse(retry, "screen_recording_denied", "Screen Recording is off.")
        ended = mac.next_ask()
        assert ended["method"] == "screen.lease_end"
        mac.answer(ended, {"lease_id": lease, "ended": True})
        rpc.events_until_complete()
