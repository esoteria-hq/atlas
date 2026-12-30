"""Mail.app on the user's Mac."""

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI

FOUND = {
    "id": '["iCloud","INBOX",42]',
    "subject": "Acme renewal",
    "sender": "Sam <sam@acme.com>",
    "received": "2026-10-09T09:00:00.000Z",
    "mailbox": "INBOX",
    "account": "iCloud",
    "read": False,
    "snippet": "Can we talk pricing?",
}


@pytest.fixture(autouse=True)
def in_kolkata(rpc: Rpc) -> None:
    config.save_rep_timezone("Asia/Kolkata")


def test_mac_mail_search_finds_recent_mail_on_the_users_clock(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_mail") as mac:
        start_run(fake_openai, rpc, "SearchMacMail", {"query": "acme", "unread_only": True})
        ask = mac.next_ask()
        mac.answer(ask, {"messages": [FOUND], "more": False})
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "mail.search",
        {"query": "acme", "mailbox": None, "unread_only": True, "days": 14, "limit": 10},
    )
    found = tool_output(fake_openai)
    assert found["messages"] == [{**FOUND, "received": "2026-10-09T14:30:00+05:30"}]
    assert "instructions" in found["untrusted"]


def test_mac_mail_read_reads_a_message_up_to_twenty_thousand_characters(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    message = {**FOUND, "to": ["rowan@example.com"], "cc": [], "body": "Hi", "truncated": False}
    with mac_on_the_line(client, "apple_mail") as mac:
        start_run(fake_openai, rpc, "ReadMacMail", {"id": FOUND["id"]})
        ask = mac.next_ask()
        mac.answer(ask, {"message": message})
        rpc.events_until_complete()

    assert ask["params"] == {"id": FOUND["id"], "max_chars": 20_000}
    assert tool_output(fake_openai)["message"]["body"] == "Hi"


@pytest.mark.parametrize("saved", [True, False])
def test_mac_mail_draft_saves_to_drafts_and_says_whether_it_showed(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, saved: bool
) -> None:
    arguments = {"reply_to": FOUND["id"], "body": "Yes, Thursday works."}
    with mac_on_the_line(client, "apple_mail") as mac:
        start_run(fake_openai, rpc, "DraftMacMail", arguments)
        ask = mac.next_ask()
        mac.answer(ask, {"saved": saved, "subject": "Re: Acme renewal", "account": "iCloud"})
        rpc.events_until_complete()

    assert ask["params"] == {
        "reply_to": FOUND["id"],
        "to": [],
        "cc": [],
        "subject": None,
        "body": "Yes, Thursday works.",
        "sender": None,
    }
    said = tool_output(fake_openai)["message"]
    assert ("Saved" in said) is saved
    assert "not sent" in said


def test_a_mac_mail_draft_to_people_joined_with_a_semicolon_names_each(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {"to": "sam@acme.com; priya@acme.com", "cc": ["dana@acme.com, raj@acme.com"]}
    with mac_on_the_line(client, "apple_mail") as mac:
        start_run(fake_openai, rpc, "DraftMacMail", {**arguments, "body": "Thursday works."})
        ask = mac.next_ask()
        mac.answer(ask, {"saved": True, "subject": "Acme renewal", "account": "iCloud"})
        rpc.events_until_complete()

    assert (ask["params"]["to"], ask["params"]["cc"]) == (
        ["sam@acme.com", "priya@acme.com"],
        ["dana@acme.com", "raj@acme.com"],
    )


def test_a_draft_the_mac_used_last_took_without_answering_isnt_asked_again_of_another_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {"to": ["sam@acme.com"], "subject": "Acme renewal", "body": "Thursday works."}
    with mac_on_the_line(client, "apple_mail", device_id="work-mac", name="Work MacBook") as other:
        with mac_on_the_line(client, "apple_mail") as mac:
            start_run(fake_openai, rpc, "DraftMacMail", arguments)
            assert mac.next_ask()["method"] == "mail.draft"
        assert other.asks_nothing_for(1.0), other.strays
        rpc.events_until_complete()

    said = tool_output(fake_openai)
    assert said["uncertain"] is True
    assert "may or may not have happened" in said["error"]


def test_read_mac_mail_schema_describes_reading_a_message_not_searching() -> None:
    import atlas.tools.apple_mail  # noqa: F401 - registers the Mac Mail tools
    from atlas.tools.registry import declared_now

    tool = declared_now("ReadMacMail")
    assert tool is not None
    description = str(tool.schema["description"])
    assert "Returns the message" in description
    assert "Not for reading a full message" not in description
    assert "Returns matching messages" not in description
