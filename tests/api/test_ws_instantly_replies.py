"""Reading replies from Instantly in chat: `ListInstantlyReplies` reads what leads sent back, newest
first, with the person, the campaign and their words as plain text on the rep's clock, narrowed
to a campaign, a person, unread ones or a time, a page at a time."""

from typing import Any

import pytest

from atlas import config
from tests.api.apollo_chat import run_tool
from tests.api.instantly_chat import ACME_KEY, connect_instantly
from tests.api.rpc import Rpc
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


@pytest.fixture
def acme(fake_instantly: FakeInstantly, rpc: Rpc) -> FakeInstantly:
    """Priya's Instantly workspace, Acme Outbound; Priya works in Berlin."""
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    config.save_rep_timezone("Europe/Berlin")
    return fake_instantly


def emails_asked(fake: FakeInstantly) -> list[dict[str, str]]:
    return [request.params for request in fake.requests if request.path == "/api/v2/emails"]


def test_replies_come_newest_first_with_the_person_campaign_and_plain_words(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    germany = acme.add_campaign("ws-acme", "Germany sustainability", status=1)
    nordics = acme.add_campaign("ws-acme", "Atlas: Nordics", status=1)
    acme.add_sent("ws-acme", germany, lead="anna@werk1.de", at="2026-10-06T08:00:00.000Z")
    acme.add_reply(
        "ws-acme",
        germany,
        lead="anna@werk1.de",
        subject="Re: Carbon reporting at Werk 1",
        html="<div>Yes, <b>let's talk</b> next week.</div><div><br></div><div>Anna</div>",
        at="2026-10-08T09:30:00.000Z",
        unread=False,
    )
    acme.add_reply(
        "ws-acme",
        nordics,
        lead="lars@fabrik.se",
        subject="Re: Hello",
        text="Not the right person, try Eva.",
        at="2026-10-09T10:00:00.000Z",
    )
    connect_instantly(rpc, acme)

    result, step = run_tool(fake_openai, rpc, "ListInstantlyReplies", {})

    assert result["replies"] == [
        {
            "id": result["replies"][0]["id"],
            "person": "lars@fabrik.se",
            "campaign": "Atlas: Nordics",
            "subject": "Re: Hello",
            "at": "2026-10-09T12:00:00+02:00",
            "unread": True,
            "text": "Not the right person, try Eva.",
            "to": "priya@acme-mail.com",
            "thread_id": "thread-lars@fabrik.se",
        },
        {
            "id": result["replies"][1]["id"],
            "person": "anna@werk1.de",
            "campaign": "Germany sustainability",
            "subject": "Re: Carbon reporting at Werk 1",
            "at": "2026-10-08T11:30:00+02:00",
            "unread": False,
            "text": "Yes, let's talk next week.\n\nAnna",
            "to": "priya@acme-mail.com",
            "thread_id": "thread-anna@werk1.de",
        },
    ]
    assert step["summary"] == "2 replies in Acme Outbound, newest first."
    [asked] = emails_asked(acme)
    assert (asked["email_type"], asked["limit"]) == ("received", "20")


def test_replies_in_the_others_tab_and_ai_sales_agent_campaigns_are_read_too(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    agent = acme.add_campaign("ws-acme", "Agent: Benelux", status=1, ai_sales_agent=True)
    acme.add_reply("ws-acme", agent, lead="joost@fabriek.nl", at="2026-10-08T09:30:00.000Z")
    acme.add_reply(
        "ws-acme", agent, lead="eva@werk3.de", at="2026-10-09T09:30:00.000Z", focused=False
    )
    connect_instantly(rpc, acme)

    result, _ = run_tool(fake_openai, rpc, "ListInstantlyReplies", {})

    assert [(r["person"], r["campaign"]) for r in result["replies"]] == [
        ("eva@werk3.de", "Agent: Benelux"),
        ("joost@fabriek.nl", "Agent: Benelux"),
    ]


def test_replies_narrowed_to_a_campaign_by_name_unread_and_since_a_day(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    germany = acme.add_campaign("ws-acme", "Germany sustainability", status=1)
    acme.add_reply("ws-acme", germany, lead="anna@werk1.de", at="2026-10-08T09:30:00.000Z")
    connect_instantly(rpc, acme)

    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListInstantlyReplies",
        {"campaign": "Germany sustainability", "unread": True, "after": "2026-10-05"},
    )

    assert [reply["person"] for reply in result["replies"]] == ["anna@werk1.de"]
    [asked] = emails_asked(acme)
    assert asked["campaign_id"] == germany
    assert asked["is_unread"] == "true"
    assert asked["min_timestamp_created"] == "2026-10-04T22:00:00Z"


def test_more_replies_than_asked_for_give_a_cursor_to_read_on(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    germany = acme.add_campaign("ws-acme", "Germany sustainability", status=1)
    for day in range(1, 4):
        acme.add_reply(
            "ws-acme", germany, lead=f"lead{day}@werk.de", at=f"2026-10-0{day}T09:00:00.000Z"
        )
    connect_instantly(rpc, acme)

    first, _ = run_tool(fake_openai, rpc, "ListInstantlyReplies", {"max_results": 2})
    rest, _ = run_tool(
        fake_openai, rpc, "ListInstantlyReplies", {"max_results": 2, "cursor": first["cursor"]}
    )

    assert [r["person"] for r in first["replies"]] == ["lead3@werk.de", "lead2@werk.de"]
    assert "cursor" in first["message"]
    assert [r["person"] for r in rest["replies"]] == ["lead1@werk.de"]
    assert "cursor" not in rest


def test_a_long_reply_is_cut_saying_how_much_more_and_saved_whole(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.add_reply("ws-acme", None, lead="anna@werk1.de", text="word " * 2_000)
    connect_instantly(rpc, acme)

    result, _ = run_tool(fake_openai, rpc, "ListInstantlyReplies", {})

    [reply] = result["replies"]
    assert reply["text"].endswith("[Cut: 5999 more characters.]")
    assert "campaign" not in reply
    assert result["saved_as"].startswith("saved/")


def test_with_nothing_connected_it_says_to_connect_instantly(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result, _ = run_tool(fake_openai, rpc, "ListInstantlyReplies", {})

    assert result["error"] == (
        "Instantly isn't connected. Ask the user to connect Instantly on the Connectors page with"
        " a key from Instantly's settings."
    )


def test_a_key_instantly_no_longer_takes_says_to_reconnect_the_workspace(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    connect_instantly(rpc, acme)
    acme.revoke(ACME_KEY)

    result, _ = run_tool(fake_openai, rpc, "ListInstantlyReplies", {})

    assert result["error"].startswith("Acme Outbound in Instantly needs reconnecting:")
