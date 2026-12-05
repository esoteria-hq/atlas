"""`rep.clock`: the website says the zone its browser's clock is in, and the user's time zone
moves only when that browser's own zone changes, as a computer's does on the device line
(docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md)."""

from collections.abc import Generator
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc, RpcError


@contextmanager
def website(client: TestClient, device: str = "dev_0123456789abcdef") -> Generator[Rpc]:
    named = {"x-atlas-device": device, "x-atlas-device-kind": "website"}
    with client.websocket_connect("/ws", headers=named) as socket:
        yield Rpc(socket)


def test_the_websites_zone_becomes_the_reps(client: TestClient) -> None:
    with website(client) as browser:
        browser.call("rep.clock", {"timezone": "Europe/London"})

        assert browser.call("rep.get")["timezone"]["name"] == "Europe/London"


def test_a_browser_still_saying_its_old_zone_never_pulls_the_rep_back(
    client: TestClient,
) -> None:
    with website(client) as browser:
        browser.call("rep.clock", {"timezone": "Asia/Kolkata"})
    with mac_on_the_line(client, timezone="Asia/Kolkata") as mac:
        mac.zoned("America/New_York")

    with website(client) as browser:
        browser.call("rep.clock", {"timezone": "Asia/Kolkata"})
        assert browser.call("rep.get")["timezone"]["name"] == "America/New_York"

        browser.call("rep.clock", {"timezone": "Asia/Dubai"})
        assert browser.call("rep.get")["timezone"]["name"] == "Asia/Dubai"


def test_only_the_website_says_its_clock_this_way(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        rpc.call("rep.clock", {"timezone": "Europe/London"})


def test_a_zone_atlas_doesnt_know_is_refused(client: TestClient) -> None:
    with website(client) as browser, pytest.raises(RpcError):
        browser.call("rep.clock", {"timezone": "Mars/Olympus_Mons"})
