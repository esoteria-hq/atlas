"""Chat reads iMessage through the user's Mac."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

PRIYA = "+15551234567"
CONFIRMED = {
    "chat_id": "42",
    "chat": PRIYA,
    "group": False,
    "sender": PRIYA,
    "from_me": False,
    "sent": "2026-10-09T09:00:00.000Z",
    "service": "iMessage",
    "text": "Thursday 3pm works",
}


@pytest.fixture(autouse=True)
def in_kolkata(rpc: Rpc) -> None:
    config.save_rep_timezone("Asia/Kolkata")


def test_imessage_search_asks_the_mac_and_puts_times_on_the_reps_clock(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {"query": "Thursday", "person": PRIYA, "after": "2026-10-01"}
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "SearchIMessages", arguments)
        ask = mac.next_ask()
        mac.answer(
            ask,
            {"messages": [CONFIRMED], "more": False, "searched_from": "2026-09-30T18:30:00.000Z"},
        )
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "imessage.search",
        {
            "query": "Thursday",
            "person": PRIYA,
            "after": "2026-09-30T18:30:00+00:00",
            "before": None,
            "limit": 20,
            "full": True,
        },
    )
    found = tool_output(fake_openai)
    assert found["mac"] == "Rowan's MacBook Pro"
    assert found["messages"] == [{**CONFIRMED, "sent": "2026-10-09T14:30:00+05:30"}]
    assert found["message"] == "Found 1 text, searching from 2026-10-01 00:00 on."


def test_imessage_search_needs_words_person_or_after(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage"):
        start_run(fake_openai, rpc, "SearchIMessages", {})
        rpc.events_until_complete()

    assert tool_output(fake_openai) == {
        "error": (
            "Give query (words in the texts), person (a phone number or email), or after "
            "(YYYY-MM-DD[THH:MM] to list recent texts). To list recent conversations without "
            "reading texts, use ListIMessageConversations or ReadIMessageActivity."
        )
    }


@pytest.mark.parametrize(
    "arguments",
    [{"after": "2026-10-01"}, {"query": "", "after": "2026-10-01"}],
)
def test_imessage_search_accepts_after_window_without_query_or_person(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, arguments: dict[str, Any]
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "SearchIMessages", arguments)
        ask = mac.next_ask()
        assert ask["method"] == "imessage.search"
        assert ask["params"]["query"] is None
        assert ask["params"]["person"] is None
        assert ask["params"]["after"] == "2026-09-30T18:30:00+00:00"
        mac.answer(
            ask,
            {
                "messages": [CONFIRMED],
                "more": False,
                "searched_from": "2026-09-30T18:30:00Z",
            },
        )
        rpc.events_until_complete()

    found = tool_output(fake_openai)
    assert found["mac"] == "Rowan's MacBook Pro"
    assert found["messages"] == [{**CONFIRMED, "sent": "2026-10-09T14:30:00+05:30"}]


def test_a_time_that_isnt_one_is_refused_before_the_mac_is_asked(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage"):
        start_run(fake_openai, rpc, "SearchIMessages", {"query": "pricing", "before": "Thursday"})
        rpc.events_until_complete()

    assert tool_output(fake_openai)["error"] == (
        "Give after and before as YYYY-MM-DD or YYYY-MM-DDTHH:MM, in the user's timezone."
    )


def test_imessage_read_reads_a_persons_conversation_and_says_how_to_read_on(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    conversation = {"chat_id": "42", "name": PRIYA, "group": False, "people": [PRIYA]}
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "ReadIMessageConversation", {"person": PRIYA})
        ask = mac.next_ask()
        mac.answer(
            ask,
            {
                "conversation": conversation,
                "messages": [CONFIRMED],
                "more": True,
                "next_cursor": "WyI4MTMxNDAwMDAwMDAwMDAwMDAiLDJd",
            },
        )
        rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "imessage.read",
        {
            "chat_id": None,
            "person": PRIYA,
            "before": None,
            "limit": 30,
            "cursor": None,
            "full": True,
        },
    )
    read = tool_output(fake_openai)
    assert read["conversation"] == conversation
    assert read["messages"][0]["sent"] == "2026-10-09T14:30:00+05:30"
    assert read["next_cursor"] == "WyI4MTMxNDAwMDAwMDAwMDAwMDAiLDJd"
    assert read["message"] == (
        "Read the newest 1 text with +15551234567; there are older ones. To read on, call"
        " ReadIMessageConversation again with chat_id 42 and cursor set to next_cursor."
    )


def test_imessage_read_reads_on_from_the_cursor_it_was_given(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    conversation = {"chat_id": "42", "name": PRIYA, "group": False, "people": [PRIYA]}
    with mac_on_the_line(client, "imessage") as mac:
        start_run(
            fake_openai, rpc, "ReadIMessageConversation", {"chat_id": "42", "cursor": "next-page"}
        )
        ask = mac.next_ask()
        mac.answer(
            ask,
            {"conversation": conversation, "messages": [], "more": False, "next_cursor": None},
        )
        rpc.events_until_complete()

    assert ask["params"] == {
        "chat_id": "42",
        "person": None,
        "before": None,
        "limit": 30,
        "cursor": "next-page",
        "full": True,
    }


def test_with_imessage_switched_on_for_no_mac_atlas_says_where_to_switch_it_on(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    start_run(fake_openai, rpc, "ReadIMessageConversation", {"chat_id": "42"})
    rpc.events_until_complete()

    assert (
        "iMessage isn't switched on for any of the user's computers"
        in (tool_output(fake_openai)["error"])
    )


def test_imessage_read_asks_for_each_text_whole_and_puts_its_times_on_the_reps_clock(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    conversation = {"chat_id": "43", "name": "Acme deal", "group": True, "people": [PRIYA]}
    whole = {
        **CONFIRMED,
        "chat_id": "43",
        "chat": "Acme deal",
        "group": True,
        "guid": "G20",
        "reactions": [{"kind": "love", "sender": "me"}],
        "reply_to": "G19",
        "mentions": ["sam@acme.com"],
        "edited_at": "2026-10-09T09:05:00.000Z",
    }
    unsent = {**CONFIRMED, "text": "[unsent]", "unsent_at": "2026-10-09T09:06:00.000Z"}
    event = {**CONFIRMED, "text": "left the conversation", "event": True}
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "imessage_read", {"chat_id": "43"})
        ask = mac.next_ask()
        mac.answer(
            ask,
            {"conversation": conversation, "messages": [event, unsent, whole], "more": False},
        )
        rpc.events_until_complete()

    assert ask["params"]["full"] is True
    messages = tool_output(fake_openai)["messages"]
    assert messages[0]["event"] is True and messages[0]["text"] == "left the conversation"
    assert messages[1]["unsent_at"] == "2026-10-09T14:36:00+05:30"
    assert messages[2]["edited_at"] == "2026-10-09T14:35:00+05:30"
    assert messages[2]["reactions"] == [{"kind": "love", "sender": "me"}]
    assert (messages[2]["reply_to"], messages[2]["mentions"]) == ("G19", ["sam@acme.com"])


def test_imessage_search_reads_on_from_a_cursor_through_all_history(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "imessage") as mac:
        start_run(fake_openai, rpc, "imessage_search", {"query": "invoice", "cursor": "page-2"})
        ask = mac.next_ask()
        mac.answer(
            ask,
            {
                "messages": [CONFIRMED],
                "more": True,
                "searched_from": "2019-03-01T00:00:00.000Z",
                "next_cursor": "page-3",
            },
        )
        rpc.events_until_complete()

    assert ask["params"]["cursor"] == "page-2"
    assert ask["params"]["after"] is None
    found = tool_output(fake_openai)
    assert found["next_cursor"] == "page-3"
    assert "cursor set to next_cursor" in found["message"]


def test_imessage_results_omit_empty_names_on_the_wire() -> None:
    from atlas.api.contracts.imessage import (
        Conversation,
        ImessageChatsResult,
        ImessageReadResult,
        ImessageSearchResult,
    )

    search = ImessageSearchResult(messages=[], more=False, searched_from="2026-10-01T00:00:00Z")
    read = ImessageReadResult(
        conversation=Conversation(chat_id="42", name=PRIYA, group=False, people=[PRIYA]),
        messages=[],
        more=False,
    )
    chats = ImessageChatsResult(chats=[], more=False)

    assert "names" not in search.model_dump()
    assert "names" not in read.model_dump()
    assert "names" not in chats.model_dump()

    named = ImessageSearchResult(
        messages=[],
        more=False,
        names={PRIYA: "Priya"},
        searched_from="2026-10-01T00:00:00Z",
    )
    assert named.model_dump()["names"] == {PRIYA: "Priya"}
