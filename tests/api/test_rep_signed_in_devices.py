"""Which gateway Device each computer on the device line signed in as, so Settings can match a
sign-in to the Mac it is (docs/adr/2026-10-17-accounts-and-a-key-per-device.md)."""

from fastapi.testclient import TestClient

from atlas.devices.devices import ENGINE_DEVICE_ID
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc


def test_a_computer_reached_through_its_device_is_listed_with_it(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, device_id="mac-1", signed_in_as="dev_0123456789abcdef"):
        [device] = rpc.call("rep.get")["devices"]

    assert device["signed_in_as"] == "dev_0123456789abcdef"


def test_a_computer_on_the_shared_key_signed_in_as_no_device(client: TestClient, rpc: Rpc) -> None:
    with mac_on_the_line(client, device_id="mac-1"):
        [device] = rpc.call("rep.get")["devices"]

    assert device["signed_in_as"] is None


def test_a_computer_that_signs_in_again_is_listed_with_its_new_device(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(client, device_id="mac-1", signed_in_as="dev_0123456789abcdef"):
        pass
    with mac_on_the_line(client, device_id="mac-1", signed_in_as="dev_fedcba9876543210"):
        [device] = rpc.call("rep.get")["devices"]

    assert device["signed_in_as"] == "dev_fedcba9876543210"


def test_the_engines_own_device_is_never_listed_as_a_computer_signed_in(
    client: TestClient, rpc: Rpc
) -> None:
    with (
        mac_on_the_line(
            client, "mac_files", device_id=ENGINE_DEVICE_ID, name="framework", platform="linux"
        ),
        mac_on_the_line(client, device_id="pc-1", name="framework", platform="linux"),
    ):
        listed = rpc.call("rep.get")["devices"]

    assert [(d["id"], d["name"]) for d in listed] == [("pc-1", "framework")]


def test_with_only_the_engines_own_device_no_computer_is_listed(
    client: TestClient, rpc: Rpc
) -> None:
    with mac_on_the_line(
        client, "mac_files", device_id=ENGINE_DEVICE_ID, name="atlas-server", platform="linux"
    ):
        assert rpc.call("rep.get")["devices"] == []
