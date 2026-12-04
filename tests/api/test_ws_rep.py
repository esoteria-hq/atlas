"""The rep as Account knows them: their name, mailbox and the computers signed in to their Atlas."""

from fastapi.testclient import TestClient

from atlas.store import devices
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent


def test_a_connected_mailbox_never_names_the_user_only_their_rename_does(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    assert rpc.call("rep.get") == {
        "name": None,
        "mailbox": None,
        "addresses": [],
        "devices": [],
        "timezone": None,
    }
    connect_google(rpc, browser, fake_google, "priya@acme.com", name="Priya Raman")

    # Atlas names the user only from the account they signed in to it with; a connected app's
    # account name is no source.
    assert rpc.call("rep.get")["name"] is None  # allow-word: rep
    assert rpc.call("rep.get")["mailbox"] == {"provider": "google", "address": "priya@acme.com"}
    assert rpc.call("rep.rename", {"name": "  Priya   R  "}) == {"name": "Priya R"}
    assert rpc.call("rep.get")["name"] == "Priya R"


def test_any_character_the_user_types_in_their_name_is_kept_and_atlas_reads_on(rpc: Rpc) -> None:
    # Live 2026-11-13 (verify run 2026-11-13-05-25-28-90): a U+FFFF typed into Settings › Name
    # left config.yaml unreadable, and every request reading the settings failed after it.
    name = "Dana ￿ Reyes 😀 “Dee”"

    assert rpc.call("rep.rename", {"name": name}) == {"name": name}
    assert rpc.call("rep.get")["name"] == name
    assert rpc.call("rep.get")["timezone"] is None


def test_the_users_own_addresses_are_every_connected_accounts(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "Priya@Acme.com", name="Priya Raman")
    connect_google(rpc, browser, fake_google, "priya.raman@example.com")

    assert rpc.call("rep.get")["addresses"] == ["priya.raman@example.com", "priya@acme.com"]


def test_atlas_knows_the_user_by_the_name_they_gave_never_a_mailbox_or_computers_name(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    devices.seen(
        connect(), "mac-1", name="Rowan's MacBook Air", platform="macos", connectors=[], now=1.0
    )
    connect_google(rpc, browser, fake_google, "dana@acme.com", name="Dana Reyes")
    fake_openai.reply("Hi.")
    fake_openai.reply("Hi again.")

    rpc.submit(rpc.call("session.create")["session_id"], "Draft a note to Priya")
    unnamed = prompt_sent(fake_openai.requests[0])
    rpc.call("rep.rename", {"name": "Dana Reyes"})  # allow-word: rep
    rpc.submit(rpc.call("session.create")["session_id"], "Draft a note to Sam")

    assert "Your user is" not in unnamed and "Rowan" not in unnamed
    assert "Your user is Dana Reyes" in prompt_sent(fake_openai.requests[-1])


def test_atlas_knows_the_user_by_the_account_they_signed_in_with_until_they_type_a_name(
    client: TestClient, fake_openai: FakeOpenAI
) -> None:
    # "Your user is {name}" comes from the signed-in account's full name, sent with each
    # request; the gateway names the Account so, percent-encoded.
    fake_openai.reply("Hi.")
    fake_openai.reply("Hi again.")

    with client.websocket_connect("/ws", headers={"x-atlas-account-name": "Asha%20Rao"}) as socket:
        rpc = Rpc(socket)
        signed_in = rpc.call("rep.get")["name"]  # allow-word: rep
        rpc.submit(rpc.call("session.create")["session_id"], "Draft a note to Priya")
        rpc.call("rep.rename", {"name": "Asha R"})  # allow-word: rep
        typed = rpc.call("rep.get")["name"]  # allow-word: rep
        rpc.submit(rpc.call("session.create")["session_id"], "Draft a note to Sam")

    assert (signed_in, typed) == ("Asha Rao", "Asha R")
    assert "Your user is Asha Rao;" in prompt_sent(fake_openai.requests[0])
    assert "Your user is Asha R;" in prompt_sent(fake_openai.requests[-1])


def test_a_request_that_comes_without_the_token_never_names_the_user(
    rpc: Rpc, browser: TestClient
) -> None:
    # A sign-in's return reaches the engine without the profile's token, so nothing it carries is
    # the gateway's word.
    browser.get("/oauth/callback?code=c&state=forged", headers={"x-atlas-account-name": "Mallory"})

    assert rpc.call("rep.get")["name"] is None  # allow-word: rep


def test_the_computers_signed_in_are_listed_newest_first_and_one_can_be_forgotten(
    rpc: Rpc,
) -> None:
    database = connect()
    devices.seen(database, "mac-1", name="Studio", platform="macos", connectors=[], now=100.0)
    devices.seen(database, "win-1", name="ThinkPad", platform="windows", connectors=[], now=200.0)

    listed = rpc.call("rep.get")["devices"]
    assert [(d["id"], d["name"], d["platform"], d["last_seen"]) for d in listed] == [
        ("win-1", "ThinkPad", "windows", 200.0),
        ("mac-1", "Studio", "macos", 100.0),
    ]
    assert rpc.call("rep.forget_device", {"device_id": "win-1"}) == {"forgotten": True}
    assert [d["id"] for d in rpc.call("rep.get")["devices"]] == ["mac-1"]


def test_a_linux_computer_is_listed_as_linux(rpc: Rpc) -> None:
    database = connect()
    devices.seen(database, "linux-1", name="Framework", platform="linux", connectors=[], now=300.0)

    [listed] = rpc.call("rep.get")["devices"]
    assert (listed["id"], listed["platform"]) == ("linux-1", "linux")
