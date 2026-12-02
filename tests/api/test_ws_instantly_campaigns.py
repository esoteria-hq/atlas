"""Reading Instantly from chat: `ListInstantlyCampaigns` lists the workspace's campaigns with their
numbers, or shows one campaign's sequence, sending accounts and schedule; `ListInstantlyReplies`
reads the replies, newest first, with the person and their words as plain text."""

import json
from typing import Any

import pytest

from tests.api.apollo_chat import run_tool
from tests.api.instantly_chat import ACME_KEY, connect_instantly
from tests.api.rpc import Rpc
from tests.fakes.fake_instantly import FakeInstantly, Step
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


@pytest.fixture
def acme(fake_instantly: FakeInstantly) -> FakeInstantly:
    """Priya's Instantly workspace, Acme Outbound."""
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    return fake_instantly


def test_campaigns_come_with_their_numbers_and_status_in_words(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    germany = acme.add_campaign("ws-acme", "Germany sustainability", status=1)
    acme.set_numbers(
        germany,
        leads_count=200,
        contacted_count=150,
        emails_sent_count=320,
        open_count=96,
        reply_count=14,
        reply_count_unique=12,
        bounced_count=4,
        unsubscribed_count=2,
    )
    nordics = acme.add_campaign("ws-acme", "Atlas: Nordics", status=2)
    connect_instantly(rpc, acme)

    result, step = run_tool(fake_openai, rpc, "ListInstantlyCampaigns", {})

    assert result["workspace"] == "Acme Outbound"
    assert result["campaigns"] == [
        {
            "id": germany,
            "name": "Germany sustainability",
            "status": "active",
            "leads": 200,
            "contacted": 150,
            "sent": 320,
            "opened": 96,
            "replied": 12,
            "bounced": 4,
            "unsubscribed": 2,
        },
        {
            "id": nordics,
            "name": "Atlas: Nordics",
            "status": "paused",
            "leads": 0,
            "contacted": 0,
            "sent": 0,
            "opened": 0,
            "replied": 0,
            "bounced": 0,
            "unsubscribed": 0,
        },
    ]
    assert step["summary"] == "2 campaigns in Acme Outbound."
    assert {request.key for request in acme.requests} == {ACME_KEY}


def test_campaigns_an_ai_sales_agent_manages_are_listed_and_found_by_name(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.add_campaign("ws-acme", "Germany sustainability", status=1)
    agent = acme.add_campaign("ws-acme", "Agent: Benelux", status=1, ai_sales_agent=True)
    connect_instantly(rpc, acme)

    listed, _ = run_tool(fake_openai, rpc, "ListInstantlyCampaigns", {})
    one, _ = run_tool(fake_openai, rpc, "ListInstantlyCampaigns", {"campaign": "benelux"})

    assert [c["name"] for c in listed["campaigns"]] == ["Germany sustainability", "Agent: Benelux"]
    assert one["campaign"]["id"] == agent


def test_a_list_narrowed_to_active_campaigns_asks_instantly_for_those_only(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.add_campaign("ws-acme", "Germany sustainability", status=1)
    acme.add_campaign("ws-acme", "Atlas: Nordics", status=2)
    connect_instantly(rpc, acme)

    result, _ = run_tool(fake_openai, rpc, "ListInstantlyCampaigns", {"status": "active"})

    assert [c["name"] for c in result["campaigns"]] == ["Germany sustainability"]
    listed = next(r for r in acme.requests if r.path == "/api/v2/campaigns")
    assert listed.params["status"] == "1"


def test_one_campaign_by_name_shows_its_sequence_as_plain_text_and_how_it_sends(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.add_campaign("ws-acme", "Germany sustainability: wave 2", status=0)
    germany = acme.add_campaign(
        "ws-acme",
        "Germany sustainability",
        status=1,
        steps=[
            Step(
                "Carbon reporting at {{companyName}}",
                "<p>Hi {{firstName}},</p><p>Saw your <b>CSRD</b> plans.<br/>Worth a chat?</p>",
                delay=3,
            ),
            Step("Re: Carbon reporting", "<div>Just bumping this up.</div>", delay=0),
        ],
        accounts=["priya@acme-mail.com", "priya@acme-outreach.com"],
        days=(1, 2, 3, 4, 5),
        hours=("09:00", "17:00"),
        timezone="Europe/Berlin",
        daily_limit=40,
    )
    acme.set_numbers(germany, emails_sent_count=320, reply_count_unique=12)
    connect_instantly(rpc, acme)

    result, _ = run_tool(
        fake_openai, rpc, "ListInstantlyCampaigns", {"campaign": "germany sustainability"}
    )

    campaign = result["campaign"]
    assert (campaign["id"], campaign["name"], campaign["status"]) == (
        germany,
        "Germany sustainability",
        "active",
    )
    assert (campaign["sent"], campaign["replied"]) == (320, 12)
    assert campaign["sequence"] == [
        {
            "step": 1,
            "subject": "Carbon reporting at {{companyName}}",
            "text": "Hi {{firstName}},\n\nSaw your CSRD plans.\nWorth a chat?",
            "then_wait_days": 3,
        },
        {"step": 2, "subject": "Re: Carbon reporting", "text": "Just bumping this up."},
    ]
    assert campaign["sending_accounts"] == ["priya@acme-mail.com", "priya@acme-outreach.com"]
    assert campaign["sends"] == ["Mon,Tue,Wed,Thu,Fri 09:00-17:00 Europe/Berlin"]
    assert (campaign["daily_limit"], campaign["stop_on_reply"]) == (40, True)
    assert "<" not in json.dumps(campaign)


def test_a_campaign_named_like_several_is_asked_about(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.add_campaign("ws-acme", "Germany wave 1")
    acme.add_campaign("ws-acme", "Germany wave 2")
    connect_instantly(rpc, acme)

    result, step = run_tool(fake_openai, rpc, "ListInstantlyCampaigns", {"campaign": "germany"})

    assert result["error"] == (
        "Several campaigns in Acme Outbound are named like “germany”: Germany wave 1, Germany"
        " wave 2. Say which."
    )
    assert step["ok"] is False


def test_a_campaign_id_the_workspace_doesnt_have_is_said_plainly(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    connect_instantly(rpc, acme)

    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListInstantlyCampaigns",
        {"campaign": "0199a1b2-0000-7000-8000-000000000000"},
    )

    assert result["error"].startswith("Instantly has no such item")


def test_with_two_workspaces_it_asks_which_unless_one_is_named(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.add_workspace("ws-beta", "Beta Sends", key="inst-key-beta-0123456789")
    acme.add_campaign("ws-acme", "Germany sustainability")
    acme.add_campaign("ws-beta", "Benelux pilots")
    connect_instantly(rpc, acme)
    connect_instantly(rpc, acme, "inst-key-beta-0123456789")

    unnamed, _ = run_tool(fake_openai, rpc, "ListInstantlyCampaigns", {})
    named, _ = run_tool(fake_openai, rpc, "ListInstantlyCampaigns", {"workspace": "beta sends"})

    assert unnamed["error"] == "Say which Instantly workspace: Acme Outbound, Beta Sends."
    assert [c["name"] for c in named["campaigns"]] == ["Benelux pilots"]
    assert {r.key for r in acme.requests} == {"inst-key-beta-0123456789"}
