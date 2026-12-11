"""A Device's own key at the gateway: the profile sees its token and the Device, never the key."""

from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse

from atlas import paths
from atlas.api import auth
from atlas.api.app import create_app
from tests.api.rpc import Rpc
from tests.fakes.fake_stt import ScriptedSpeechToText
from tests.fakes.unix_server import serve_on_socket
from tests.gateway.servers import Server, account_id, bearer


def _browser(server: Server, key: str) -> TestClient:
    browser = server.website()
    browser.cookies.set("__Host-atlas", key, domain="atlas.esoteria.ai")
    return browser


def test_a_device_key_reaches_its_profile_with_the_profiles_token_and_the_device(
    server: Server,
) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    device, key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Alice's MacBook")

    seen = server.gateway().get("/whoami/device", headers=bearer(key)).json()

    assert seen == {
        "profile": "alice",
        "authorization": "Bearer alice-token",
        "device": device.id,
        "kind": "desktop",
        "account_name": None,
        "plan": "atlas-key",
    }


def test_a_socket_with_a_device_key_gets_its_own_subprotocol_back(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("bob", "bob-token")
    _, key = accounts.add_device(account_id(accounts, "bob"), "desktop", "Bob's PC")

    with server.gateway().websocket_connect(
        "/echo", subprotocols=[f"atlas-bearer.{key}", "atlas-client.1.2.0"]
    ) as socket:
        socket.send_text("hello")
        text = socket.receive_text()
        accepted = socket.accepted_subprotocol

    assert text == "bob: hello"
    assert accepted == f"atlas-bearer.{key}"


def test_a_device_named_by_the_client_never_reaches_the_profile(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    forged = {"X-Atlas-Device": "dev_forged", "X-Atlas-Device-Kind": "desktop"}

    shared = server.gateway().get("/whoami/device", headers={**bearer("alice-token"), **forged})

    assert shared.json() == {
        "profile": "alice",
        "authorization": "Bearer alice-token",
        "device": None,
        "kind": None,
        "account_name": None,
        "plan": None,
    }


def test_the_profile_is_told_the_name_of_the_account_its_user_signed_in_with(
    server: Server,
) -> None:
    # The prompt names the user from the account they signed in with, sent with each request.
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    alice = account_id(accounts, "alice")
    accounts.record_sign_in(alice, "https://accounts.google.com", "g-1", "Søren Ó'Brien")
    _, key = accounts.add_device(alice, "desktop", "Alice's MacBook")
    forged = {"X-Atlas-Account-Name": "Mallory"}

    by_device = server.gateway().get("/whoami/device", headers={**bearer(key), **forged})
    by_shared_key = server.gateway().get("/whoami/device", headers=bearer("alice-token"))

    assert unquote(by_device.json()["account_name"]) == "Søren Ó'Brien"
    assert unquote(by_shared_key.json()["account_name"]) == "Søren Ó'Brien"


def test_a_name_a_client_sends_never_reaches_the_profile_of_an_account_without_one(
    server: Server,
) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    _, key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Alice's MacBook")
    forged = {"X-Atlas-Account-Name": "Mallory"}

    seen = server.gateway().get("/whoami/device", headers={**bearer(key), **forged}).json()

    assert seen["account_name"] is None


def test_the_shared_key_still_reaches_a_profile_whose_token_the_gateway_holds(
    server: Server,
) -> None:
    server.accounts().set_profile_token("alice", "alices-new-token")

    seen = server.gateway().get("/whoami/device", headers=bearer("alice-token")).json()

    assert seen["authorization"] == "Bearer alices-new-token"
    assert seen["device"] is None


def test_the_shared_key_of_a_profile_the_gateway_holds_no_token_for_goes_unchanged(
    server: Server,
) -> None:
    seen = server.gateway().get("/whoami/device", headers=bearer("bob-token")).json()

    assert seen["authorization"] == "Bearer bob-token"


def test_a_signed_out_device_is_refused(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    device, key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Alice's MacBook")
    gateway = server.gateway()
    assert gateway.get("/whoami", headers=bearer(key)).status_code == 200

    accounts.sign_out(account_id(accounts, "alice"), device.id)

    assert gateway.get("/whoami", headers=bearer(key)).status_code == 401


def test_a_website_device_ends_after_thirty_days_unused(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    _, key = accounts.add_device(account_id(accounts, "alice"), "website", "Chrome on a Mac")
    browser = _browser(server, key)

    server.wall[0] += 29 * 86_400
    assert browser.get("/whoami").status_code == 200
    server.wall[0] += 29 * 86_400
    assert browser.get("/whoami").status_code == 200
    server.wall[0] += 31 * 86_400
    assert browser.get("/whoami").status_code == 401


def test_a_website_device_ends_after_ninety_days_however_often_its_used(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    _, key = accounts.add_device(account_id(accounts, "alice"), "website", "Chrome on a Mac")
    browser = _browser(server, key)

    for _ in range(89):
        server.wall[0] += 86_400
        assert browser.get("/whoami").status_code == 200
    server.wall[0] += 2 * 86_400

    assert browser.get("/whoami").status_code == 401


def test_a_desktop_device_stays_signed_in_however_long_its_left(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    _, key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Alice's MacBook")
    server.wall[0] += 400 * 86_400

    assert server.gateway().get("/whoami", headers=bearer(key)).status_code == 200


def test_a_device_of_a_profile_taken_out_of_the_registry_never_reaches_it(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    _, key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Alice's MacBook")
    server.register({"bob": "bob-token"})

    response = server.gateway().get("/whoami", headers=bearer(key))

    # Its key is still good: the Account's Atlas is being made or deleted, not signed out.
    assert (response.status_code, response.json()["plan"]) == (402, "setting-up")


def test_a_socket_with_a_signed_out_device_is_refused(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("bob", "bob-token")
    device, key = accounts.add_device(account_id(accounts, "bob"), "desktop", "Bob's PC")
    accounts.sign_out(account_id(accounts, "bob"), device.id)

    with (
        pytest.raises(WebSocketDenialResponse) as refused,
        server.gateway().websocket_connect("/echo", subprotocols=[f"atlas-bearer.{key}"]),
    ):
        pass

    assert refused.value.status_code == 401


def test_a_device_key_runs_a_dictate_take_on_a_real_profile_that_never_sees_the_key(
    server: Server,
) -> None:
    stt = ScriptedSpeechToText(text="Hi Sarah, see you Tuesday.")
    auth.save_token("carol-token")
    server.register({"carol": "carol-old-shared-key"})
    accounts = server.accounts()
    accounts.set_profile_token("carol", "carol-token")
    _, key = accounts.add_device(account_id(accounts, "carol"), "desktop", "Carol's MacBook")

    with (
        serve_on_socket(
            create_app(speech_to_text=stt), paths.profile_socket("carol", server.sockets)
        ),
        server.gateway().websocket_connect(
            "/voice/dictate", subprotocols=[f"atlas-bearer.{key}"]
        ) as socket,
    ):
        socket.send_json({"type": "start", "take_id": "take-1", "app": "Mail"})
        socket.send_json({"type": "stop"})
        final = socket.receive_json()
        accepted = socket.accepted_subprotocol

    assert final["text"] == "Hi Sarah, see you Tuesday."
    assert accepted == f"atlas-bearer.{key}"


def test_a_real_profile_names_the_user_by_their_sign_in_until_they_type_a_name(
    server: Server,
) -> None:
    auth.save_token("carol-token")
    server.register({"carol": "carol-old-shared-key"})
    accounts = server.accounts()
    accounts.set_profile_token("carol", "carol-token")
    carol = account_id(accounts, "carol")
    accounts.record_sign_in(carol, "https://accounts.google.com", "g-7", "Asha Rao")
    _, key = accounts.add_device(carol, "desktop", "Asha's MacBook")

    with (
        serve_on_socket(create_app(), paths.profile_socket("carol", server.sockets)),
        server.gateway().websocket_connect("/ws", subprotocols=[f"atlas-bearer.{key}"]) as socket,
    ):
        rpc = Rpc(socket)
        signed_in = rpc.call("rep.get")["name"]  # allow-word: rep
        rpc.call("rep.rename", {"name": "Asha"})  # allow-word: rep
        typed = rpc.call("rep.get")["name"]  # allow-word: rep

    assert (signed_in, typed) == ("Asha Rao", "Asha")


def test_a_profile_registered_without_a_shared_key_is_reached_by_its_devices_alone(
    server: Server,
) -> None:
    server.write_registry({"alice": {}})
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    _, key = accounts.add_device(account_id(accounts, "alice"), "desktop", "Alice's MacBook")
    gateway = server.gateway()

    assert gateway.get("/whoami", headers=bearer(key)).json()["profile"] == "alice"
    assert gateway.get("/whoami", headers=bearer("alice-token")).status_code == 401


def test_a_device_a_client_names_never_reaches_a_profile_on_a_way_in_without_a_key(
    server: Server,
) -> None:
    state = "v1.alice." + "ab" * 32
    forged = {"X-Atlas-Device": "dev_forged", "X-Atlas-Device-Kind": "website"}

    back = server.gateway().get(f"/oauth/callback?code=c&state={state}", headers=forged).json()

    assert back["profile"] == "alice"
    assert "device" not in back
