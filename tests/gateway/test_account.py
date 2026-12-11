"""The Account the gateway answers: who signs in, the Devices signed in, and signing them out."""

import pytest
from starlette.websockets import WebSocketDisconnect

from atlas.api.contracts.account import AccountSignOutResult, AccountView
from tests.gateway.servers import WEBSITE, Server, account_id, bearer, eventually


@pytest.fixture
def alice(server: Server) -> Server:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    accounts.set_email(account_id(accounts, "alice"), "priya@acme.com")
    return server


def test_the_account_lists_its_devices_with_the_one_asking_marked(alice: Server) -> None:
    accounts = alice.accounts()
    chrome, _ = accounts.add_device(account_id(accounts, "alice"), "website", "Chrome on a Mac")
    pc, _ = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's PC")
    mac, mac_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's MacBook")
    alice.wall[0] += 120

    answer = alice.gateway().get("/account", headers=bearer(mac_key))
    view = AccountView.model_validate(answer.json())

    assert view.email == "priya@acme.com"
    assert [(d.id, d.kind, d.label, d.here) for d in view.devices][0] == (
        mac.id,
        "desktop",
        "Priya's MacBook",
        True,
    )
    assert {(d.id, d.here) for d in view.devices[1:]} == {(chrome.id, False), (pc.id, False)}
    assert view.shared_key is True  # alice was registered with "alice-token"


def test_the_shared_key_sees_the_account_with_no_device_its_own(alice: Server) -> None:
    alice.accounts().add_device(account_id(alice.accounts(), "alice"), "desktop", "Priya's MacBook")

    view = AccountView.model_validate(
        alice.gateway().get("/account", headers=bearer("alice-token")).json()
    )

    assert [d.here for d in view.devices] == [False]


def test_signing_out_one_device_ends_only_that_one(alice: Server) -> None:
    accounts = alice.accounts()
    _, mac_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's MacBook")
    pc, pc_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's PC")
    gateway = alice.gateway()

    answer = gateway.post(f"/account/devices/{pc.id}/sign-out", headers=bearer(mac_key))

    assert AccountSignOutResult.model_validate(answer.json()).signed_out == 1
    assert gateway.get("/whoami", headers=bearer(pc_key)).status_code == 401
    assert gateway.get("/whoami", headers=bearer(mac_key)).status_code == 200


def test_another_profiles_device_cant_be_signed_out(alice: Server) -> None:
    accounts = alice.accounts()
    accounts.set_profile_token("bob", "bob-token")
    bobs, bobs_key = accounts.add_device(account_id(accounts, "bob"), "desktop", "Bob's PC")
    _, mac_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's MacBook")
    gateway = alice.gateway()

    answer = gateway.post(f"/account/devices/{bobs.id}/sign-out", headers=bearer(mac_key))

    assert answer.json() == {"signed_out": 0}
    assert gateway.get("/whoami", headers=bearer(bobs_key)).status_code == 200


def test_signing_out_everywhere_else_keeps_the_device_asking(alice: Server) -> None:
    accounts = alice.accounts()
    _, mac_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's MacBook")
    _, pc_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's PC")
    _, chrome_key = accounts.add_device(account_id(accounts, "alice"), "website", "Chrome on a Mac")
    gateway = alice.gateway()

    answer = gateway.post("/account/sign-out-others", headers=bearer(mac_key))

    assert answer.json() == {"signed_out": 2}
    assert gateway.get("/whoami", headers=bearer(mac_key)).status_code == 200
    assert gateway.get("/whoami", headers=bearer(pc_key)).status_code == 401
    assert chrome_key and len(accounts.devices(account_id(accounts, "alice"))) == 1


def test_a_device_signs_itself_out(alice: Server) -> None:
    _, mac_key = alice.accounts().add_device(
        account_id(alice.accounts(), "alice"), "desktop", "Priya's MacBook"
    )
    gateway = alice.gateway()

    assert gateway.post("/account/sign-out", headers=bearer(mac_key)).json() == {"signed_out": 1}
    assert gateway.get("/account", headers=bearer(mac_key)).status_code == 401


def test_the_website_signs_devices_out_only_from_its_own_pages(alice: Server) -> None:
    accounts = alice.accounts()
    pc, _ = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's PC")
    _, chrome_key = accounts.add_device(account_id(accounts, "alice"), "website", "Chrome on a Mac")
    browser = alice.website()
    browser.cookies.set("__Host-atlas", chrome_key, domain="atlas.esoteria.ai")

    elsewhere = browser.post(
        f"/account/devices/{pc.id}/sign-out", headers={"Origin": "https://evil.example"}
    )
    own = browser.post(f"/account/devices/{pc.id}/sign-out", headers={"Origin": WEBSITE})

    assert elsewhere.status_code == 403
    assert own.json() == {"signed_out": 1}


def test_a_signed_out_devices_open_socket_closes(alice: Server) -> None:
    accounts = alice.accounts()
    pc, pc_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's PC")
    _, mac_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's MacBook")
    gateway = alice.gateway()

    with gateway.websocket_connect("/echo", subprotocols=[f"atlas-bearer.{pc_key}"]) as socket:
        socket.send_text("hello")
        assert socket.receive_text() == "alice: hello"
        gateway.post(f"/account/devices/{pc.id}/sign-out", headers=bearer(mac_key))
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_text()

    assert closed.value.code == 1008


def test_signing_out_the_routing_mac_ends_its_traffic_line_at_once(alice: Server) -> None:
    accounts = alice.accounts()
    mac, mac_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's MacBook")
    _, pc_key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's PC")
    gateway = alice.gateway()

    with gateway.websocket_connect("/mac-route", subprotocols=[f"atlas-bearer.{mac_key}"]) as line:
        line.send_bytes(b"\x07\x00\x00\x00\x00\x00\x00\x00\x01")
        assert line.receive_bytes() == b"\x07\x00\x00\x00\x00\x00\x00\x00\x01"
        gateway.post(f"/account/devices/{mac.id}/sign-out", headers=bearer(pc_key))
        with pytest.raises(WebSocketDisconnect) as closed:
            line.receive_bytes()

    assert closed.value.code == 1008
    # The profile's relay hears its line end, and detaches the cloud computer's tunnel.
    assert eventually(lambda: alice.profiles["alice"].close_codes == [1008])


def test_the_account_says_which_provider_signed_it_in(alice: Server) -> None:
    accounts = alice.accounts()
    _, key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Priya's MacBook")
    before = AccountView.model_validate(alice.gateway().get("/account", headers=bearer(key)).json())
    accounts.record_sign_in(account_id(accounts, "alice"), "google", "g-priya", "Priya Shah")

    after = AccountView.model_validate(alice.gateway().get("/account", headers=bearer(key)).json())

    assert (before.signed_in_with, after.signed_in_with) == (None, "google")


def test_the_account_says_where_the_mac_app_is_once_one_is_published(alice: Server) -> None:
    gateway = alice.gateway()
    unpublished = AccountView.model_validate(
        gateway.get("/account", headers=bearer("alice-token")).json()
    )
    alice.downloads = "https://downloads.esoteria.ai"
    published = AccountView.model_validate(
        alice.gateway().get("/account", headers=bearer("alice-token")).json()
    )

    assert (unpublished.mac_app, published.mac_app) == (None, "/download")
