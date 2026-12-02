"""imessage_chats lists the user's conversations or finds them by name or person, and
imessage_activity counts each conversation's texts over a window, both asked of the Mac as they
run, with times on the user's clock."""

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI

PRIYA = "+15551234567"
ACME = {
    "chat_id": "43",
    "name": "Acme deal",
    "group": True,
    "people": [PRIYA, "sam@acme.com"],
    "service": "iMessage",
    "last": "2026-10-09T10:05:00.000Z",
}


@pytest.fixture(autouse=True)
def in_kolkata(rpc: Rpc) -> None:
    config.save_rep_timezone("Asia/Kolkata")


def test_imessage_chats_finds_a_group_by_name_with_its_last_text_on_the_users_clock(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "ListIMessageConversations", {"name": "acme"})
        ask = mac.next_ask()
        mac.answer(ask, {"chats": [ACME], "more": False})
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "imessage.chats",
        {"name": "acme", "person": None, "limit": 20},
    )
    found = tool_output(fake_openai)
    assert found["chats"] == [{**ACME, "last": "2026-10-09T15:35:00+05:30"}]
    assert "imessage_read" in found["message"]


def test_imessage_activity_counts_texts_since_a_time_on_the_users_clock(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    busy = {
        "chat_id": "42",
        "name": PRIYA,
        "group": False,
        "people": [PRIYA],
        "count": 3,
        "sent_by_me": 1,
        "last": "2026-10-09T12:01:00.000Z",
    }
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "ReadIMessageActivity", {"after": "2026-10-09"})
        ask = mac.next_ask()
        mac.answer(ask, {"chats": [busy], "more": True})
        rpc.events_until_complete()

    assert ask["params"] == {"after": "2026-10-08T18:30:00+00:00", "before": None, "limit": 30}
    counted = tool_output(fake_openai)
    assert counted["chats"] == [{**busy, "last": "2026-10-09T17:31:00+05:30"}]
    assert "more" in counted["message"]


def test_imessage_activity_needs_a_start(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage"):
        start_run(fake_openai, rpc, "ReadIMessageActivity", {})
        rpc.events_until_complete()

    assert "after" in tool_output(fake_openai)["error"]
