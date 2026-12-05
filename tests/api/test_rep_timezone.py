"""The user's time zone: each computer on the device line says the zone its clock is in, and the
user's moves only when one computer's own zone changes
(docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md)."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from atlas.api.device_ws import add_device_routes
from atlas.devices.devices import Devices
from atlas.store import db
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc


def test_a_computer_naming_its_zone_the_old_way_gives_the_rep_the_current_name(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, timezone="Asia/Calcutta"):
        assert rpc.call("rep.get")["timezone"] == {"name": "Asia/Kolkata", "device_id": "mac-1"}


def test_a_computer_still_saying_its_old_zone_never_pulls_the_rep_back(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, device_id="imac", timezone="Asia/Kolkata"):
        pass
    with mac_on_the_line(client, device_id="laptop", timezone="Asia/Kolkata") as laptop:
        laptop.zoned("America/New_York")

    with mac_on_the_line(client, device_id="imac", timezone="Asia/Kolkata"):
        assert rpc.call("rep.get")["timezone"] == {
            "name": "America/New_York",
            "device_id": "laptop",
        }


def test_a_computer_whose_own_zone_changes_moves_the_rep_even_back_home(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, device_id="imac", timezone="Asia/Kolkata") as imac:
        with mac_on_the_line(client, device_id="laptop", timezone="Europe/London"):
            imac.zoned("Asia/Dubai")

        assert rpc.call("rep.get")["timezone"] == {"name": "Asia/Dubai", "device_id": "imac"}


@pytest.mark.parametrize(
    "timezone", ["Mars/Olympus_Mons", "../../etc/passwd", "Asia/Kolkata\nrep_name: x", "Factory"]
)
def test_a_name_of_no_zone_leaves_the_reps_time_zone_and_the_line_open(
    client: TestClient, rpc: Rpc, timezone: str
) -> None:
    with mac_on_the_line(client, timezone="Europe/Berlin") as mac:
        mac.zoned(timezone)

        assert rpc.call("rep.get")["timezone"] == {"name": "Europe/Berlin", "device_id": "mac-1"}


def test_the_reps_time_zone_is_kept_as_one_line_of_the_profile_config(
    client: TestClient, isolated_home: Path
) -> None:
    config = "profile: dana  # the rep\ntimezone: Europe/Stockholm\nvoice:\n  language: sv\n"
    (isolated_home / "config.yaml").write_text(config)

    with mac_on_the_line(client, timezone="America/New_York"):
        assert (isolated_home / "config.yaml").read_text() == (
            "profile: dana  # the rep\ntimezone: America/New_York\nvoice:\n  language: sv\n"
        )


def test_a_computer_that_says_no_zone_leaves_the_rep_without_one(
    client: TestClient, rpc: Rpc, isolated_home: Path
) -> None:
    with mac_on_the_line(client):
        assert rpc.call("rep.get")["timezone"] is None
    assert not (isolated_home / "config.yaml").exists()


def test_a_zone_move_is_no_switch_to_those_listening_to_the_line() -> None:
    heard: list[str] = []
    app = FastAPI()
    add_device_routes(app, Devices(db.connect()), heard=lambda _, said, __: heard.append(said))

    with TestClient(app) as client, mac_on_the_line(client, timezone="Asia/Kolkata") as mac:
        mac.zoned("Europe/London")

    assert heard == ["hello", "gone"]
