"""The Mac's own Contacts, as Grok Bot's FindContacts reads them: mac_contacts_find asks the Mac
that has Contacts switched on, and contacts_find adds its people to the connected accounts'."""

from typing import Any

from fastapi.testclient import TestClient

from atlas import config
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle, Person
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

REP = "vivek@esoteria.ai"
PRIYA: Json = {
    "name": "Priya Shah",
    "organization": "Acme",
    "phones": [
        {"number": "+1 (415) 555-0100", "label": "mobile"},
        {"number": "123", "label": "other"},
    ],
    "emails": ["priya@acme.com"],
}


def test_mac_contacts_find_asks_the_mac_and_gives_numbers_to_text(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "mac_contacts") as mac:
        start_run(fake_openai, rpc, "FindMacContacts", {"query": "priya"})
        ask = mac.next_ask()
        mac.answer(ask, {"contacts": [PRIYA], "total": 1})
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == ("contacts.find", {"query": "priya", "limit": 10})
    [found] = tool_output(fake_openai)["contacts"]
    assert found == {
        "name": "Priya Shah",
        "organization": "Acme",
        "phones": ["+14155550100", "123"],
        "emails": ["priya@acme.com"],
        "source": "mac",
    }


def test_a_number_without_its_country_is_read_in_the_users_region_not_the_macs(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    """A Mac set to the US region, used by someone in India: a contact saved as "98765 43210" is
    an Indian number, read in the user's region (their time zone's country), whatever an older
    desktop made of it by the Mac's region."""
    config.save_rep_timezone("Asia/Kolkata")
    in_india = {
        **PRIYA,
        "phones": [{"number": "98765 43210", "e164": "+19876543210", "label": "mobile"}],
    }
    with mac_on_the_line(client, "mac_contacts") as mac:
        start_run(fake_openai, rpc, "FindMacContacts", {"query": "priya"})
        mac.answer(mac.next_ask(), {"contacts": [in_india], "total": 1})
        rpc.events_until_complete()

    [found] = tool_output(fake_openai)["contacts"]
    assert found["phones"] == ["+919876543210"]


def test_contacts_find_adds_the_macs_people_to_the_accounts(
    client: TestClient,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    fake_google.contacts(REP).append(Person("Priya Rao", ["priya@acme.com"]))
    with mac_on_the_line(client, "mac_contacts") as mac:
        start_run(fake_openai, rpc, "contacts_find", {"query": "priya"})
        mac.answer(mac.next_ask(), {"contacts": [PRIYA], "total": 1})
        rpc.events_until_complete()

    found = tool_output(fake_openai)["contacts"]
    assert [(c["name"], c["source"]) for c in found] == [
        ("Priya Rao", "contacts"),
        ("Priya Shah", "mac"),
    ]


def test_contacts_find_keeps_the_accounts_people_when_the_mac_refuses(
    client: TestClient,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, REP)
    fake_google.contacts(REP).append(Person("Priya Rao", ["priya@acme.com"]))
    with mac_on_the_line(client, "mac_contacts") as mac:
        start_run(fake_openai, rpc, "contacts_find", {"query": "priya"})
        mac.refuse(mac.next_ask(), "no_permission", "Atlas can't read Contacts on this Mac yet.")
        rpc.events_until_complete()

    result = tool_output(fake_openai)
    assert [c["name"] for c in result["contacts"]] == ["Priya Rao"]
    assert any("Contacts" in problem for problem in result["problems"])
