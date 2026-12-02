"""A Mac tool macOS keeps Atlas out of waits for the user's permission, as Grok Bot's Messages
tool does: its step says "Waiting for permission on <Mac>" (the card's Open settings), Atlas asks
the Mac again now and then, and the call carries on once it is allowed, or tells the model the
Mac "has not granted" it (`.scratch/chat-cards/issues/12-mac-cards.md`)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.tools.on_the_mac import LOOK_AGAIN_S, PERMISSION_WAIT_S
from tests.api.conftest import Waits
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

NO_AUTOMATION = (
    "Atlas isn't allowed to control Notes on this Mac. The user can allow it in System Settings,"
    " Privacy & Security, Automation."
)


def test_a_tool_waits_for_permission_on_the_mac_and_carries_on_once_allowed(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, waits: Waits
) -> None:
    with mac_on_the_line(client, "apple_notes", device_id="work", name="Work MacBook") as mac:
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        mac.refuse(mac.next_ask(), "no_permission", NO_AUTOMATION)
        mac.answer(mac.next_ask(), {"notes": [], "more": False})
        events = rpc.events_until_complete()

    shown = [e["payload"]["wait"] for e in events if e["type"] == "tool.waiting"]
    assert shown[0]["permission"] == {
        "device_id": "work",
        "device_name": "Work MacBook",
        "connector": "apple_notes",
        "permission": "automation",
    }
    assert shown[-1] is None
    assert waits == [LOOK_AGAIN_S]
    assert tool_output(fake_openai)["notes"] == []


def test_a_permission_still_missing_after_ten_minutes_tells_the_model_it_cannot_run(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, waits: Waits
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        for _ in range(PERMISSION_WAIT_S // LOOK_AGAIN_S):
            mac.refuse(mac.next_ask(), "no_permission", NO_AUTOMATION)
        rpc.events_until_complete()

    assert sum(waits) == PERMISSION_WAIT_S
    assert tool_output(fake_openai)["error"] == (
        "The user's Mac has not granted Atlas Automation for Notes, so this cannot run. Ask the"
        " user to grant it to Atlas in System Settings under Privacy & Security, then try again."
    )


def test_a_note_creation_that_loses_its_answer_after_permission_is_not_retried(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacWriteNotes", {"title": "Acme", "text": "Call Thursday"})
        mac.refuse(mac.next_ask(), "no_permission", NO_AUTOMATION)
        ask = mac.next_ask()
        assert ask["method"] == "notes.create"
    rpc.events_until_complete()

    result = tool_output(fake_openai)
    assert result["uncertain"] is True
    assert "look on the Mac before trying again" in result["error"]


def test_a_correction_while_permission_waits_prevents_the_old_mac_request(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, waits: Waits
) -> None:
    hold = Hold()
    waits.hold = hold
    with mac_on_the_line(client, "apple_notes") as mac:
        session = start_run(fake_openai, rpc, "MacReadNotes", {"query": "Acme"})
        mac.refuse(mac.next_ask(), "no_permission", NO_AUTOMATION)
        hold.wait_reached()
        correction = rpc.send(
            "prompt.submit", {"session_id": session, "text": "Leave Acme alone; search Globex."}
        )
        rpc.call("ping")
        hold.release()
        not_retried = mac.asks_nothing_for(1)
        for retried in mac.strays:
            mac.answer(retried, {"notes": [], "more": False})
        rpc.answer(correction)
        rpc.events_until_complete()

    assert not_retried


def test_a_mac_restarting_for_permission_is_retried_when_no_request_reached_it(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, waits: Waits
) -> None:
    first, offline = Hold(), Hold()
    waits.hold = first
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacWriteNotes", {"title": "Acme", "text": "Call Thursday"})
        mac.refuse(mac.next_ask(), "no_permission", NO_AUTOMATION)
        first.wait_reached()
    waits.hold = offline
    first.release()
    offline.wait_reached()
    with mac_on_the_line(client, "apple_notes") as mac:
        offline.release()
        ask = mac.next_ask()
        mac.answer(
            ask,
            {
                "created": {
                    "id": "note-1",
                    "title": "Acme",
                    "folder": "Notes",
                    "account": "iCloud",
                    "shared": False,
                }
            },
        )
        rpc.events_until_complete()

    assert waits == [LOOK_AGAIN_S, LOOK_AGAIN_S]
    assert tool_output(fake_openai)["note"]["id"] == "note-1"


@pytest.mark.parametrize(
    ("connector", "tool", "arguments", "permission", "answer"),
    [
        (
            "apple_mail",
            "SearchMacMail",
            {"query": "acme"},
            "automation",
            {"messages": [], "more": False},
        ),
        (
            "mac_contacts",
            "FindMacContacts",
            {"query": "priya"},
            "contacts",
            {"contacts": [], "total": 0},
        ),
    ],
)
def test_mail_and_contacts_wait_for_their_own_permission(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    waits: Waits,
    connector: str,
    tool: str,
    arguments: Json,
    permission: str,
    answer: Json,
) -> None:
    with mac_on_the_line(client, connector, device_id="work", name="Work MacBook") as mac:
        start_run(fake_openai, rpc, tool, arguments)
        mac.refuse(mac.next_ask(), "no_permission", "Atlas can't get in yet.")
        mac.answer(mac.next_ask(), answer)
        events = rpc.events_until_complete()

    shown = [e["payload"]["wait"] for e in events if e["type"] == "tool.waiting"]
    assert shown[0]["permission"] == {
        "device_id": "work",
        "device_name": "Work MacBook",
        "connector": connector,
        "permission": permission,
    }
    assert waits == [LOOK_AGAIN_S]
