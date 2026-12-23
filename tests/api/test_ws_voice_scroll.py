"""A spoken scroll is one app-scoped input and a fresh observation of its effect."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from atlas.api.contracts.mac_apps import AppsStateResult
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.model_calls import at_rest
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide
from tests.api.test_ws_named_controls import APP, BEFORE, PARAMS, PRESS, WIN
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import until

AREA: Json = {
    "id": 6,
    "role": "AXScrollArea",
    "parent": 0,
    "frame": {"x": 30, "y": 130, "width": 400, "height": 160},
    "actions": ["AXScrollUpByPage", "AXScrollDownByPage"],
}
BAR: Json = {
    "id": 8,
    "role": "AXScrollBar",
    "parent": 6,
    "frame": {"x": 414, "y": 130, "width": 16, "height": 160},
    "enabled": True,
    "settable": True,
    "value": 0.4,
}


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


def view(snapshot: str = "before", value: float = 0.4) -> Json:
    return {
        **BEFORE,
        "front_scroll_supported": True,
        "snapshot": snapshot,
        "elements": [AREA, {**BAR, "value": value}],
    }


@pytest.mark.parametrize("value", [1, "true", "yes"])
def test_helper_capability_cannot_be_coerced(value: object) -> None:
    with pytest.raises(ValidationError) as error:
        AppsStateResult.model_validate({**view(), "front_scroll_supported": value})
    assert [e["loc"] for e in error.value.errors()] == [("front_scroll_supported",)]


def grant(mac: FakeMac, rpc: Rpc, words: str = "Scroll down.") -> Json:
    rpc.call("compose.submit", {**PRESS, "instruction": words})
    listed = mac.next_ask()
    assert listed["method"] == "apps.list"
    mac.answer(listed, {"apps": [APP]})
    card = card_of(rpc.events_until_complete())
    assert card["kind"] == "mac_app.use" and card["body"]["mac_app"] == {"app": "Paper"}
    assert mac.asks_nothing_for(0.05)
    return card


def read_state(mac: FakeMac, state: Json) -> None:
    read = mac.next_ask()
    assert read["method"] == "apps.state"
    assert {k: v for k, v in read["params"].items() if v is not None} == {
        **PARAMS,
        "check_scroll_support": True,
    }
    mac.answer(read, state)


def scroll(
    mac: FakeMac, rpc: Rpc, words: str = "Scroll down.", direction: str = "down", amount: int = 3
) -> Json:
    decide(rpc, grant(mac, rpc, words), "approve")
    read_state(mac, view())
    ask = mac.next_ask()
    assert ask["method"] == "apps.scroll"
    assert {k: v for k, v in ask["params"].items() if v is not None} == {
        **PARAMS,
        "element": 6,
        "snapshot": "before",
        "direction": direction,
        "amount": amount,
    }
    return ask


def answer(mac: FakeMac, rpc: Rpc) -> str:
    events = rpc.events_until_complete()
    assert not any(event["type"] == "approval.request" for event in events)
    result = events[-1]["payload"]
    assert result["text"] and not result["to_type"]
    assert mac.asks_nothing_for(0.05)
    return str(result["text"])


@pytest.mark.parametrize("stage", ["observe", "verify"])
@pytest.mark.parametrize("support", [None, False], ids=["legacy", "unsupported"])
def test_scroll_needs_explicit_helper_support(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, stage: str, support: bool | None
) -> None:
    fake_openai.fallback_reply("[to read]\nModel route.", when=lambda body: not is_side_call(body))
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        if stage == "observe":
            decide(rpc, grant(mac, rpc), "approve")
            state = view()
            expected = "Update Atlas on this Mac to scroll by voice."
        else:
            mac.answer(scroll(mac, rpc), {"via": "ax"})
            state = view("after", 0.6)
            expected = "I couldn’t verify the scroll. Check the app before trying again."
        if support is None:
            del state["front_scroll_supported"]
        else:
            state["front_scroll_supported"] = support
        read_state(mac, state)
        assert mac.asks_nothing_for(0.2), mac.strays
        assert answer(mac, rpc) == expected
        assert not [body for body in fake_openai.requests if not is_side_call(body)]


@pytest.mark.parametrize("case", ["no_window", "no_device", "non_mac"])
def test_scroll_without_a_bound_window_is_an_ordinary_press(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, case: str
) -> None:
    fake_openai.fallback_reply("[to read]\nModel route.", when=lambda body: not is_side_call(body))
    press: Json = {**PRESS, "instruction": "Scroll down."}
    if case == "no_window":
        del press["front_window"]
    if case == "no_device":
        del press["device_id"]
    platform = "linux" if case == "non_mac" else "macos"
    with mac_on_the_line(client, "mac_apps", device_id="here", platform=platform) as mac:
        rpc.call("compose.submit", press)
        assert answer(mac, rpc) == "Model route."


@pytest.mark.parametrize(
    ("words", "direction", "amount"),
    [
        ("Scroll down", "down", 3),
        ("Scroll up.", "up", 3),
        ("Please, scroll down a little!", "down", 1),
        ("Scroll up a little, please.", "up", 1),
    ],
)
def test_scroll_once_then_confirm_in_the_same_window(
    client: TestClient, rpc: Rpc, words: str, direction: str, amount: int
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        request = scroll(mac, rpc, words, direction, amount)
        mac.answer(request, {"via": "ax"})
        read_state(mac, view("after", 0.6 if direction == "down" else 0.2))
        assert answer(mac, rpc) == f"Scrolled {direction}."
        assert rpc.call("mac_app_grants.list")["apps"] == []


@pytest.mark.parametrize(("direction", "value", "edge"), [("down", 1, "bottom"), ("up", 0, "top")])
def test_scroll_at_limit_does_nothing(
    client: TestClient, rpc: Rpc, direction: str, value: int, edge: str
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        decide(rpc, grant(mac, rpc, f"Scroll {direction}."), "approve")
        read_state(mac, view(value=value))
        assert answer(mac, rpc) == f"Already at the {edge}."


@pytest.mark.parametrize("ending", ["deny", "interrupt", "switch", "replace"])
def test_abandoned_app_grant_cannot_scroll(client: TestClient, rpc: Rpc, ending: str) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        card = grant(mac, rpc)
        if ending == "deny":
            decide(rpc, card, "dismiss")
        elif ending == "interrupt":
            stopped = rpc.call("session.interrupt", {"session_id": card["session_id"]})
            assert stopped["status"] == "interrupted"
        elif ending == "switch":
            mac.switch()
            mac.switch("mac_apps")
        else:
            with mac_on_the_line(client, "mac_apps", device_id="here") as replacement:
                with pytest.raises(RpcError):
                    decide(rpc, card, "always_allow")
                assert replacement.asks_nothing_for(0.1)
        with pytest.raises(RpcError):
            decide(rpc, card, "approve")
        assert rpc.call("mac_app_grants.list")["apps"] == []
        assert mac.asks_nothing_for(0.1)


@pytest.mark.parametrize(
    "bad",
    [
        {"truncated": True},
        {"snapshot": ""},
        {"elements": [AREA]},
        {"elements": [AREA, BAR, {**AREA, "id": 12}]},
        {"elements": [AREA, BAR, {**BAR, "id": 9}]},
        {"elements": [AREA, {**BAR, "id": 6}]},
        {"elements": [AREA, {**BAR, "parent": 9}]},
        {"elements": [AREA, {**BAR, "value": 1.5}]},
        {"elements": [AREA, {**BAR, "value": "0.5"}]},
        {"elements": [{**AREA, "enabled": False}, BAR]},
        {"elements": [AREA, {**BAR, "enabled": False}]},
        {"elements": [AREA, {**BAR, "settable": False}]},
        {"elements": [AREA, {**BAR, "frame": {"x": 30, "y": 130, "width": 310, "height": 14}}]},
        {"elements": [AREA, {**BAR, "frame": {**BAR["frame"], "x": 450}}]},
    ],
)
def test_scroll_leaves_an_unclear_target_to_the_model_without_guessing(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, bad: Json
) -> None:
    fake_openai.fallback_reply("[to read]\nModel route.", when=lambda body: not is_side_call(body))
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        decide(rpc, grant(mac, rpc), "approve")
        read_state(mac, {**view(), **bad})
        assert answer(mac, rpc) == "Model route."


@pytest.mark.parametrize(
    "gone",
    [
        {"app": {**APP, "active": False}},
        {"app": {**APP, "bundle_id": "different.app"}},
        {"window": {**WIN, "id": 18}},
    ],
)
def test_scroll_stops_when_the_user_left_the_window(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, gone: Json
) -> None:
    fake_openai.fallback_reply("[to read]\nModel route.", when=lambda body: not is_side_call(body))
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        decide(rpc, grant(mac, rpc), "approve")
        read_state(mac, {**view(), **gone})
        assert answer(mac, rpc) == "The window changed or is no longer active. I stopped."


@pytest.mark.parametrize("shows", [2, 4, None])
def test_a_slow_scroll_is_read_again_and_never_sent_again(
    client: TestClient, rpc: Rpc, shows: int | None
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        mac.answer(scroll(mac, rpc), {"via": "ax"})
        for reading in range(1, (shows or 4) + 1):
            read_state(mac, view(f"after-{reading}", 0.6 if reading == shows else 0.4))
        assert answer(mac, rpc) == (
            "Scrolled down."
            if shows
            else "I couldn’t verify the scroll. Check the app before trying again."
        )


def test_the_model_keeps_a_press_it_took_over(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    def run(body: Json) -> bool:
        return not is_side_call(body)

    target = {"pid": 412, "x": 80, "y": 160, "direction": "down"}
    fake_openai.reply(ToolCall("ScrollInComputerApp", target, call_id="scroll"), when=run)
    fake_openai.reply("[to read]\nScrolled the list.", when=run)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        decide(rpc, grant(mac, rpc), "approve")
        read_state(mac, {**view(), "truncated": True})
        request = mac.next_ask()
        assert request["method"] == "apps.scroll" and not request["params"].get("front_only")
        mac.answer(request, {"via": "events"})
        assert answer(mac, rpc) == "Scrolled the list."


@pytest.mark.parametrize(
    "after",
    [
        view("before", 0.6),
        view("after", 0.2),
        {**view("after", 0.6), "window": {**WIN, "id": 18}},
        {**view("after", 0.6), "app": {**APP, "active": False}},
        {**view("after", 0.6), "elements": [AREA]},
        {**view("after", 0.6), "scale": 1.1},
        {**view("after", 0.6), "window": {**WIN, "x": 38}},
        {**view("after"), "elements": [AREA, {**BAR, "value": 0.6}, {**BAR, "id": 9}]},
        {
            **view("after"),
            "elements": [AREA, {**BAR, "value": 0.6, "frame": {**BAR["frame"], "x": 412}}],
        },
    ],
)
def test_no_success_or_retry_without_fresh_directional_evidence(
    client: TestClient, rpc: Rpc, after: Json
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        mac.answer(scroll(mac, rpc), {"via": "ax"})
        read_state(mac, after)
        assert "verify" in answer(mac, rpc)


@pytest.mark.parametrize("failure", ["focus", "events", "disconnect", "lost_verify"])
def test_missing_or_contradictory_receipt_never_retries(
    client: TestClient, rpc: Rpc, failure: str
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        request = scroll(mac, rpc)
        if failure == "focus":
            mac.refuse(request, "changed", "Scrolled down.")
        elif failure == "events":
            mac.answer(request, {"via": "events"})
        elif failure == "lost_verify":
            mac.answer(request, {"via": "ax"})
            assert mac.next_ask()["method"] == "apps.state"
        if failure not in {"disconnect", "lost_verify"}:
            assert "Scrolled down." not in answer(mac, rpc)
            return
    with mac_on_the_line(client, "mac_apps", device_id="here") as new:
        assert (
            answer(new, rpc) == "I couldn’t verify the scroll. Check the app before trying again."
        )


@pytest.mark.parametrize("stage", ["observe", "act", "verify"])
def test_accessibility_lost_during_scroll_stops_here(
    client: TestClient, rpc: Rpc, stage: str
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        if stage == "observe":
            decide(rpc, grant(mac, rpc), "approve")
            pending = mac.next_ask()
        else:
            pending = scroll(mac, rpc)
            if stage == "verify":
                mac.answer(pending, {"via": "ax"})
                pending = mac.next_ask()
        if stage != "act":
            assert pending["method"] == "apps.state"
        mac.refuse(pending, "accessibility_denied", "Scrolled down. Try that twice.")
        words = answer(mac, rpc)
        assert "Accessibility" in words and "Scrolled down." not in words
        assert ("scroll may have gone through" in words) == (stage != "observe")


def test_chat_scroll_keeps_its_coordinate_target(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    def child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    def parent(body: Json) -> bool:
        return not child(body) and not is_side_call(body)

    task = {
        "subagent_type": "userComputerUse",
        "description": "Scroll Paper",
        "prompt": "Scroll Paper",
    }
    fake_openai.reply(ToolCall("Task", task, call_id="start"), when=parent)
    fake_openai.reply("One moment.", when=parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=child)
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="request"), when=child)
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"), when=child)
    target = {"pid": 412, "x": 80, "y": 160, "direction": "down"}
    fake_openai.reply(ToolCall("ScrollInComputerApp", target, call_id="scroll"), when=child)
    fake_openai.reply("Status: done\nScrolled.", when=child)
    fake_openai.fallback_reply("Scrolled.", when=parent)
    with mac_on_the_line(client, "mac_apps") as mac:
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Scroll Paper.")
        mac.answer(mac.next_ask(), {"apps": [APP]})
        [card] = until(lambda: rpc.call("approval.list")["cards"])
        decide(rpc, card, "approve")
        legacy = view()
        del legacy["front_scroll_supported"]
        mac.answer(mac.next_ask(), legacy)
        request = mac.next_ask()
        assert request["method"] == "apps.scroll"
        assert {k: v for k, v in request["params"].items() if v is not None} == {
            **target,
            "expected_bundle_id": APP["bundle_id"],
        }
        mac.answer(request, {"via": "events"})
        until(lambda: at_rest(rpc.call("task.list")["tasks"]))
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize("stage", ["before", "during", "verify"])
def test_revoking_access_never_hides_a_possible_scroll(
    client: TestClient, rpc: Rpc, stage: str
) -> None:
    from contextlib import closing

    from atlas.store import mac_app_grants
    from atlas.store.db import connect

    with closing(connect()) as db:
        mac_app_grants.always_allow(db, APP["bundle_id"], APP["name"], "initial", now=0)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", {**PRESS, "instruction": "Scroll down."})
        mac.answer(mac.next_ask(), {"apps": [APP]})
        pending = mac.next_ask()
        assert pending["method"] == "apps.state"
        if stage != "before":
            mac.answer(pending, view())
            pending = mac.next_ask()
            assert pending["method"] == "apps.scroll"
        if stage == "verify":
            mac.answer(pending, {"via": "ax"})
            pending = mac.next_ask()
            assert pending["method"] == "apps.state"
        rpc.call("mac_app_grants.remove", {"bundle_id": APP["bundle_id"]})
        mac.answer(pending, {"via": "ax"} if stage == "during" else view("final", 0.6))
        expected = (
            "I don’t have permission to use this app for that request."
            if stage == "before"
            else "I couldn’t verify the scroll. Check the app before trying again."
        )
        assert answer(mac, rpc) == expected
        assert rpc.call("mac_app_grants.list")["apps"] == []


def two_axes(snapshot: str, vertical: float, horizontal: float, *, reverse: bool) -> Json:
    area = {**AREA, "frame": {**AREA["frame"], "height": 176}}
    cross = {
        **BAR,
        "id": 9,
        "value": horizontal,
        "frame": {"x": 30, "y": 290, "width": 384, "height": 16},
    }
    rail = {**BAR, "value": vertical}
    elements = [area, cross, rail] if reverse else [area, rail, cross]
    return {**view(snapshot), "elements": elements}


@pytest.mark.parametrize(
    ("direction", "position", "side", "verified"),
    [
        ("up", 0.2, 0.1, True),
        ("down", 0.6, 0.1, True),
        ("down", 0.6, 0.3, False),
        ("up", 0.4, 0.2, False),
    ],
)
def test_voice_scroll_uses_only_the_vertical_axis(
    client: TestClient, rpc: Rpc, direction: str, position: float, side: float, verified: bool
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        decide(rpc, grant(mac, rpc, f"Scroll {direction}."), "approve")
        read_state(mac, two_axes("before", 0.4, 0.1, reverse=direction == "up"))
        request = mac.next_ask()
        assert request["method"] == "apps.scroll"
        assert {k: v for k, v in request["params"].items() if v is not None} == {
            **PARAMS,
            "element": 6,
            "snapshot": "before",
            "direction": direction,
            "amount": 3,
        }
        mac.answer(request, {"via": "ax"})
        read_state(mac, two_axes("after", position, side, reverse=direction == "down"))
        assert answer(mac, rpc) == (
            f"Scrolled {direction}."
            if verified
            else "I couldn’t verify the scroll. Check the app before trying again."
        )
