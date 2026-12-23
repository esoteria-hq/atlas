"""A press can lose permission while its next device task is still queued."""

import asyncio
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.devices.devices import Answered, Devices
from atlas.store import mac_app_grants
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_named_controls import APP, BEFORE, PRESS
from tests.api.test_ws_voice_scroll import answer, view
from tests.waits import until


@pytest.fixture
def app_options() -> Json:
    return {"look_every": 0.01}


@pytest.mark.parametrize(
    ("method", "scroll", "verify"),
    [
        ("apps.state", True, False),
        ("apps.click", False, False),
        ("reviewed_click", False, False),
        ("apps.scroll", True, False),
        ("apps.state", True, True),
        ("apps.state", False, True),
    ],
)
def test_access_removed_in_the_queue(
    client: TestClient,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    scroll: bool,
    verify: bool,
) -> None:
    reviewed = method == "reviewed_click"
    if reviewed:
        monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")
        method = "apps.click"
    original = Devices.ask
    removed: list[bool] = []
    seen = 0

    def revoke() -> None:
        with closing(connect()) as db:
            removed.append(mac_app_grants.remove(db, APP["bundle_id"]))

    async def ask(
        self: Devices, connector: str, name: str, params: Json, **kwargs: Any
    ) -> Answered:
        nonlocal seen
        if name == method:
            seen += 1
            if seen == (2 if verify else 1):
                # Run between the tool's check and the scheduled device task.
                asyncio.get_running_loop().call_soon(revoke)
        return await original(self, connector, name, params, **kwargs)

    monkeypatch.setattr(Devices, "ask", ask)
    with closing(connect()) as db:
        mac_app_grants.always_allow(db, APP["bundle_id"], APP["name"], "initial", now=0)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        press = {**PRESS, "instruction": "Scroll down."} if scroll else PRESS
        rpc.call("compose.submit", press)
        listed = mac.next_ask()
        assert listed["method"] == "apps.list"
        mac.answer(listed, {"apps": [APP]})
        if method != "apps.state" or verify:
            read = mac.next_ask()
            assert read["method"] == "apps.state"
            mac.answer(read, view() if scroll else BEFORE)
        if reviewed:
            from tests.api.test_ws_approvals import decide
            from tests.api.test_ws_checkbox_pair import click_card

            decide(rpc, click_card(mac, rpc, "Dark theme", "before"), "approve")
        if verify:
            action = mac.next_ask()
            assert action["method"] == ("apps.scroll" if scroll else "apps.click")
            mac.answer(action, {"via": "ax" if scroll else "ax_press"})
        assert until(lambda: removed) == [True]
        assert mac.asks_nothing_for(0.15), [frame["method"] for frame in mac.strays]
        result = answer(mac, rpc)
        if verify:
            assert "Check the app before trying again." in result
        else:
            assert result == "I don’t have permission to use this app for that request."
        assert rpc.call("mac_app_grants.list")["apps"] == []
        cards = rpc.call("approval.list")["cards"]
        if reviewed:
            assert [(c["kind"], c["status"]) for c in cards] == [("auto_review.action", "failed")]
        else:
            assert cards == []


def test_removing_always_allow_also_stops_the_press_that_granted_it(
    client: TestClient, rpc: Rpc
) -> None:
    from tests.api.test_ws_approvals import decide
    from tests.api.test_ws_voice_scroll import grant

    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        decide(rpc, grant(mac, rpc), "always_allow")
        read = mac.next_ask()
        assert read["method"] == "apps.state"
        assert rpc.call("mac_app_grants.remove", {"bundle_id": APP["bundle_id"]})["apps"] == []
        mac.answer(read, view())
        if not mac.asks_nothing_for(0.3):
            mac.refuse(mac.strays[0], "changed", "The synthetic Mac refused the request.")
            pytest.fail(f"Unexpected dispatch {mac.strays[0]['method']}")
        assert answer(mac, rpc) == "I don’t have permission to use this app for that request."


def test_revocation_before_the_approval_worker_cannot_become_allow_once(
    client: TestClient, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    from atlas.api import mac_app_cards
    from atlas.store.approvals import Card
    from tests.api.test_ws_approvals import decide
    from tests.api.test_ws_voice_scroll import grant

    allowed = mac_app_cards.allowed

    def revoke_before_settlement(db: sqlite3.Connection, card: Card) -> Json | None:
        assert mac_app_grants.remove(db, APP["bundle_id"])
        return allowed(db, card)

    monkeypatch.setattr(mac_app_cards, "allowed", revoke_before_settlement)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        decide(rpc, grant(mac, rpc), "always_allow")
        if not mac.asks_nothing_for(0.3):
            mac.refuse(mac.strays[0], "changed", "The synthetic Mac refused the request.")
            pytest.fail(f"Unexpected dispatch {mac.strays[0]['method']}")
        assert answer(mac, rpc) == "I don’t have permission to use this app for that request."


@pytest.mark.parametrize("paired", [False, True])
def test_revoke_in_flight_never_hides_a_possible_click(
    client: TestClient, rpc: Rpc, monkeypatch: pytest.MonkeyPatch, paired: bool
) -> None:
    from tests.api.test_ws_approvals import decide
    from tests.api.test_ws_checkbox_pair import WORDS, click_card, screen

    monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")
    with closing(connect()) as db:
        mac_app_grants.always_allow(db, APP["bundle_id"], APP["name"], "initial", now=0)
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        rpc.call("compose.submit", {**PRESS, "instruction": WORDS} if paired else PRESS)
        mac.answer(mac.next_ask(), {"apps": [APP]})
        mac.answer(mac.next_ask(), screen("before", 0, 1) if paired else BEFORE)
        decide(rpc, click_card(mac, rpc, "Dark theme", "before"), "approve")
        click = mac.next_ask()
        assert click["method"] == "apps.click"
        rpc.call("mac_app_grants.remove", {"bundle_id": APP["bundle_id"]})
        mac.answer(click, {"via": "ax_press"})
        assert mac.asks_nothing_for(0.15)
        assert "Check the app before trying again." in answer(mac, rpc)
        assert rpc.call("approval.list")["cards"] == []


@pytest.mark.parametrize("paired", [False, True])
@pytest.mark.parametrize("loss", ["switch", "disconnect"])
def test_losing_the_mac_after_one_click_requires_checking_the_app(
    client: TestClient, rpc: Rpc, monkeypatch: pytest.MonkeyPatch, paired: bool, loss: str
) -> None:
    from tests.api.test_ws_approvals import decide
    from tests.api.test_ws_checkbox_pair import click_card, grant_pair, screen
    from tests.api.test_ws_named_controls import state

    monkeypatch.setenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS", "1")
    with mac_on_the_line(client, "mac_apps", device_id="here") as mac:
        if paired:
            grant_pair(mac, rpc, screen("before", 0, 1))
        else:
            state(mac, rpc, BEFORE)
        decide(rpc, click_card(mac, rpc, "Dark theme", "before"), "approve")
        click = mac.next_ask()
        assert click["method"] == "apps.click"
        if loss == "switch":
            mac.switch()
        mac.answer(click, {"via": "ax_press"})
        if loss == "disconnect":
            # The click reached the Mac, but its confirmation never arrives.
            assert mac.next_ask()["method"] == "apps.state"
        else:
            assert mac.asks_nothing_for(0.15)
    events = rpc.events_until_complete()
    assert not any(event["type"] == "approval.request" for event in events)
    assert "Check the app before trying again." in events[-1]["payload"]["text"]
    assert rpc.call("approval.list")["cards"] == []
