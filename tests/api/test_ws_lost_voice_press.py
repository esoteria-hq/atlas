"""The exact Mac line that received a named press must still own its pending decision."""

from contextlib import ExitStack
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_ws_approvals import decide
from tests.api.test_ws_checkbox_pair import approve_one, click_card, grant_pair, screen
from tests.api.test_ws_named_controls import BEFORE, ITEM, PRESS, request_grant, state
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import until

_REASON = "The connection to this Mac changed. Check the app before starting a new request."


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


def _listed(rpc: Rpc, card_id: str) -> Json:
    recent = rpc.call("approval.list", {"include_recent": True})["cards"]
    return next(c for c in recent if c["id"] == card_id)


def _withdrawn(rpc: Rpc, card: Json) -> None:
    listed = _listed(rpc, card["id"])
    assert listed["status"] == "dismissed"
    assert listed["lifecycle"]["decided_by"] is None
    assert listed["lifecycle"]["problem"] == _REASON
    received = [
        event["payload"]["card"]
        for event in rpc.received()
        if event["type"] == "approval.update" and event["payload"]["card"]["id"] == card["id"]
    ]
    assert [(c["status"], c["lifecycle"]["problem"]) for c in received] == [("dismissed", _REASON)]
    with pytest.raises(RpcError):
        decide(rpc, card, "approve")
    with pytest.raises(RpcError):
        rpc.call("approval.bring_back", {"approval_id": card["id"]})
    if card["kind"] == "mac_app.use":
        with pytest.raises(RpcError):
            decide(rpc, card, "always_allow")
    assert rpc.call("mac_app_grants.list")["apps"] == []


def _awaiting(mac: FakeMac, rpc: Rpc, kind: str) -> Json:
    if kind == "app":
        return request_grant(mac, rpc)
    if kind == "click":
        state(mac, rpc, BEFORE)
        return click_card(mac, rpc, "Dark theme", "before")
    grant_pair(mac, rpc, screen("start", 0, 1))
    first_id = approve_one(mac, rpc, "Dark theme", "start", 6, screen("middle", 1, 1))
    second = click_card(mac, rpc, "Music", "middle")
    return {**second, "first_id": first_id}


def _finish_new_press(mac: FakeMac, rpc: Rpc, grant: Json) -> None:
    decide(rpc, grant, "approve")
    read = mac.next_ask()
    assert read["method"] == "apps.state"
    mac.answer(read, {**BEFORE, "elements": [{**ITEM, "value": 1}]})
    result = rpc.events_until_complete()[-1]["payload"]
    assert result["text"] == "Dark theme is already checked."
    assert not result["to_type"]
    assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize("kind", ["app", "click", "pair"])
@pytest.mark.parametrize("loss", ["disconnect", "replacement", "switch"])
def test_a_lost_mac_withdraws_only_the_outstanding_named_decision(
    client: TestClient, rpc: Rpc, kind: str, loss: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")
    with ExitStack() as lines, ExitStack() as old:
        mac = old.enter_context(mac_on_the_line(client, "mac_apps", device_id="here"))
        stale = _awaiting(mac, rpc, kind)
        if loss == "disconnect":
            old.close()
            _withdrawn(rpc, stale)
            here = lines.enter_context(mac_on_the_line(client, "mac_apps", device_id="here"))
        elif loss == "replacement":
            here = lines.enter_context(mac_on_the_line(client, "mac_apps", device_id="here"))
            _withdrawn(rpc, stale)
            assert mac.asks_nothing_for(0.05)
        else:
            mac.switch("mac_screen_control")
            mac.switch("mac_apps")
            _withdrawn(rpc, stale)
            here = mac
        if kind == "pair":
            assert _listed(rpc, stale["first_id"])["status"] == "sent"
        assert here.asks_nothing_for(0.05)
        new = request_grant(here, rpc)
        assert new["id"] != stale["id"]
        if loss == "replacement":
            mac.switch()
            mac.switch("mac_apps")
            old.close()
        with pytest.raises(RpcError):
            decide(rpc, stale, "approve")
        assert _listed(rpc, new["id"])["status"] == "pending"
        _finish_new_press(here, rpc, new)


def test_always_allow_after_a_redial_cannot_create_a_durable_grant(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        stale = request_grant(mac, rpc)
    with mac_on_the_line(client, "mac_apps", device_id="here") as replacement:
        with pytest.raises(RpcError):
            decide(rpc, stale, "always_allow")
        assert rpc.call("mac_app_grants.list")["apps"] == []
        assert replacement.asks_nothing_for(0.1)


def test_a_different_line_or_an_unrelated_switch_keeps_the_live_grant(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, "mac_apps", "mac_screen_control", device_id="here") as mac:
        grant = request_grant(mac, rpc)
        with mac_on_the_line(client, "mac_apps", device_id="other") as other:
            other.switch()
            assert other.asks_nothing_for(0.05)
        mac.switch("mac_apps")
        assert _listed(rpc, grant["id"])["status"] == "pending"
        _finish_new_press(mac, rpc, grant)


def test_removing_apps_does_not_withdraw_a_click_already_on_its_way(
    client: TestClient, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        held = _awaiting(mac, rpc, "click")
        decide(rpc, held, "approve")
        click = mac.next_ask()
        assert click["method"] == "apps.click"
        mac.switch()
        assert _listed(rpc, held["id"])["status"] == "sending"
        mac.answer(click, {"via": "ax_press"})
        until(lambda: _listed(rpc, held["id"])["status"] == "sent")
        assert mac.asks_nothing_for(0.1)


def test_losing_a_line_leaves_an_ordinary_chat_app_grant_alone(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    def child(body: Json) -> bool:
        return "Your assignment:" in prompt_sent(body)

    def parent(body: Json) -> bool:
        return not child(body) and not is_side_call(body)

    task = {"subagent_type": "userComputerUse", "description": "Read Paper", "prompt": "Read Paper"}
    fake_openai.reply(ToolCall("Task", task, call_id="start"), when=parent)
    fake_openai.reply("One moment.", when=parent)
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"), when=child)
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"), when=child)
    session = rpc.call("session.create")["session_id"]
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.submit(session, "Read Paper on my Mac")
        listed = mac.next_ask()
        assert listed["method"] == "apps.list"
        mac.answer(listed, {"apps": [BEFORE["app"]]})
        [grant] = until(
            lambda: [c for c in rpc.call("approval.list")["cards"] if c["kind"] == "mac_app.use"]
        )
        assert grant["session_id"] == session
    assert _listed(rpc, grant["id"])["status"] == "pending"


def _gone(rpc: Rpc, card: Json, why: str) -> None:
    listed = until(
        lambda: (found := _listed(rpc, card["id"]))["status"] == "dismissed" and found or None
    )
    assert listed["lifecycle"]["problem"] == why
    with pytest.raises(RpcError):
        decide(rpc, card, "approve")
    [task] = [
        t
        for t in rpc.call("task.list", {"session_id": card["session_id"]})["tasks"]
        if t["status"] == "stopped"
    ]
    assert not task.get("pending_approval_ids")


@pytest.mark.parametrize("device", ["elsewhere", None])
def test_a_press_elsewhere_leaves_this_macs_permission_one_that_still_works(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, device: str | None
) -> None:
    fake_openai.fallback_reply("[to read]\nA chart.", when=lambda body: not is_side_call(body))
    with (
        mac_on_the_line(client, "mac_apps", device_id="here") as here,
        mac_on_the_line(client, "mac_apps", device_id="elsewhere") as there,
        client.websocket_connect("/ws") as socket,
    ):
        first = request_grant(here, rpc)
        later = Rpc(socket)
        press: Json = {"instruction": "What is this?", "screen": {}}
        if device:
            press = {**PRESS, "instruction": "What is this?", "device_id": device}
        later.call("compose.submit", press)
        assert later.events_until_complete()[-1]["payload"]["text"] == "A chart."
        # One session holds both, so this client hears that answer too.
        assert rpc.events_until_complete()[-1]["payload"]["text"] == "A chart."
        assert _listed(rpc, first["id"])["status"] == "pending"
        _finish_new_press(here, rpc, first)
        assert there.asks_nothing_for(0.05)


def test_another_clients_press_on_this_mac_withdraws_the_first(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac, ExitStack() as sockets:
        first = request_grant(mac, rpc)
        later = Rpc(sockets.enter_context(client.websocket_connect("/ws")))
        second = request_grant(mac, later)
        assert second["id"] != first["id"]
        _gone(rpc, first, "You started another request before answering this one.")
        _finish_new_press(mac, later, second)


@pytest.mark.parametrize("kind", ["app", "click"])
def test_a_press_that_waited_too_long_stops_asking(
    client: TestClient, rpc: Rpc, clock: MovableClock, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        waiting = _awaiting(mac, rpc, kind)
        clock.now += timedelta(minutes=9)
        assert _listed(rpc, waiting["id"])["status"] == "pending"
        clock.now += timedelta(minutes=2)
        why = "This waited too long to still be about what was on the screen. Ask again."
        _gone(rpc, waiting, why)
        assert mac.asks_nothing_for(0.05)
