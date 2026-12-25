"""An app permission belongs to the voice request that asked for it."""

from contextlib import ExitStack
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide
from tests.api.test_ws_named_controls import APP, BEFORE, ITEM, PRESS, request_grant
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


def _ordinary(mac: FakeMac, rpc: Rpc, fake_openai: FakeOpenAI) -> Json:
    fake_openai.reply(ToolCall("ListComputerApps", {}, call_id="list"))
    fake_openai.reply(ToolCall("ReadComputerAppState", {"pid": 412}, call_id="read"))
    press = {**PRESS, "instruction": "Open the contents of Paper here."}
    del press["front_window"]
    rpc.call("compose.submit", press)
    listed = mac.next_ask()
    assert listed["method"] == "apps.list"
    mac.answer(listed, {"apps": [APP]})
    grant = card_of(rpc.events_until_complete())
    assert grant["kind"] == "mac_app.use"
    return grant


def _stale(rpc: Rpc, first: Json) -> None:
    recent = rpc.call("approval.list", {"include_recent": True})["cards"]
    [card] = [c for c in recent if c["id"] == first["id"]]
    assert card["status"] == "dismissed"
    assert card["lifecycle"]["decided_by"] is None
    for decision in ("approve", "always_allow"):
        with pytest.raises(RpcError):
            decide(rpc, first, decision)
    with pytest.raises(RpcError):
        rpc.call("approval.bring_back", {"approval_id": first["id"]})
    assert not rpc.call("mac_app_grants.list")["apps"]


@pytest.mark.parametrize("named", [True, False])
@pytest.mark.parametrize("finish", ["stop", "approve", "answer"])
def test_a_new_press_retires_only_the_old_voice_app_permission(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, named: bool, finish: str
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        first = request_grant(mac, rpc) if named else _ordinary(mac, rpc, fake_openai)
        session = first["session_id"]
        [old] = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
        if finish == "answer":
            fake_openai.reply("[to read]\nA meeting.")
            rpc.call("compose.submit", {"instruction": "What is this?", "screen": {}})
            assert rpc.events_until_complete()[-1]["payload"]["text"] == "A meeting."
        else:
            second = request_grant(mac, rpc)
            assert second["session_id"] == session and first["id"] != second["id"]
            if finish == "stop":
                result = rpc.call("session.interrupt", {"session_id": session})
                assert result["status"] == "interrupted"
                _stale(rpc, second)
            else:
                _stale(rpc, first)
                decide(rpc, second, "approve")
                read = mac.next_ask()
                assert read["method"] == "apps.state"
                mac.answer(read, {**BEFORE, "elements": [{**ITEM, "value": 1}]})
                result = rpc.events_until_complete()[-1]["payload"]
                assert result["text"] == "Dark theme is already checked."
        _stale(rpc, first)
        [ended] = rpc.call("task.list", {"task_id": old["id"]})["tasks"]
        assert ended["status"] == "stopped" and not ended.get("pending_approval_ids")
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize("loss", ["toggle", "replacement", "disconnect"])
def test_an_ordinary_press_loses_its_app_permission_with_its_device(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, loss: str
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        first = _ordinary(mac, rpc, fake_openai)
        if loss == "toggle":
            mac.switch()
            mac.switch("mac_apps")
            _stale(rpc, first)
            assert mac.asks_nothing_for(0.05)
        if loss == "replacement":
            with mac_on_the_line(client, "mac_apps", device_id="here") as replacement:
                _stale(rpc, first)
                assert replacement.asks_nothing_for(0.05)
    _stale(rpc, first)


@pytest.mark.parametrize("other_socket", [False, True])
def test_a_press_on_another_desktop_does_not_cancel_this_desktops_permission(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, other_socket: bool
) -> None:
    fake_openai.reply("[to read]\nA chart.")
    with (
        mac_on_the_line(client, "mac_apps", device_id="here") as here,
        mac_on_the_line(client, "mac_apps", device_id="elsewhere") as there,
        client.websocket_connect("/ws") as socket,
    ):
        first = request_grant(here, rpc)
        later = Rpc(socket) if other_socket else rpc
        press = {**PRESS, "instruction": "What is this?", "device_id": "elsewhere"}
        if other_socket:
            del press["device_id"]
        later.call("compose.submit", press)
        assert later.events_until_complete()[-1]["payload"]["text"] == "A chart."
        [pending] = rpc.call("approval.list")["cards"]
        assert pending["id"] == first["id"] and pending["status"] == "pending"
        assert here.asks_nothing_for(0.05) and there.asks_nothing_for(0.05)


@pytest.mark.parametrize("decision", ["approve", "always_allow"])
def test_an_expired_voice_permission_cannot_be_accepted(
    client: TestClient, rpc: Rpc, clock: MovableClock, decision: str
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        first = request_grant(mac, rpc)
        clock.now += timedelta(minutes=11)
        with pytest.raises(RpcError):
            decide(rpc, first, decision)
        assert not rpc.call("mac_app_grants.list")["apps"]
        assert mac.asks_nothing_for(0.05)


@pytest.mark.parametrize("named", [True, False])
def test_losing_just_the_pill_connection_withdraws_its_grant(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, named: bool
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        with client.websocket_connect("/ws") as socket:
            pill = Rpc(socket)
            pending = request_grant(mac, pill) if named else _ordinary(mac, pill, fake_openai)
        _stale(rpc, pending)
        assert mac.asks_nothing_for(0.05)


def test_a_late_disconnect_cannot_withdraw_a_replacement_on_the_same_mac(
    client: TestClient,
) -> None:
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac, ExitStack() as later:
        with client.websocket_connect("/ws") as socket:
            earlier = request_grant(mac, Rpc(socket))
            rpc = Rpc(later.enter_context(client.websocket_connect("/ws")))
            current = request_grant(mac, rpc)
            assert earlier["id"] != current["id"]
        decide(rpc, current, "approve")
        read = mac.next_ask()
        assert read["method"] == "apps.state"
        mac.answer(read, {**BEFORE, "elements": [{**ITEM, "value": 1}]})
        result = rpc.events_until_complete()[-1]["payload"]
        assert result["text"] == "Dark theme is already checked."
        assert mac.asks_nothing_for(0.05)
