"""A launch card launches exactly what it shows: while one waits, its campaign can't be edited or
given leads but can still be paused; a campaign changed in Instantly after the card was made, given
more people or had them swapped isn't launched; the card shows every variant, link, copy and start
time and names anyone left out; and Instantly failing mid-launch ends unknown."""

from collections.abc import Callable
from contextlib import closing

import pytest

from atlas.store.db import connect
from atlas.store.left_out import leave_out
from tests.api.action_decisions import commit
from tests.api.instantly_chat import atlas_campaign
from tests.api.instantly_launch_guard_cases import (
    CHANGES,
    LEFT_OUT_IN_IT,
    WAITING,
    Json,
    another_variant,
    links,
    start_date,
)
from tests.api.instantly_launch_guard_cases import acme as acme
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.test_ws_instantly_launch import UNKNOWN, activations, propose, tool_output
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(
    ("method", "body"),
    [
        ("patchCampaign", {"daily_limit": 10}),
        ("bulkAddLeads", {"leads": [{"email": "lena@werk2.de"}]}),
    ],
)
def test_while_a_launch_card_waits_its_campaign_cant_be_edited_or_given_leads(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, method: str, body: Json
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    card_of(propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})[1])
    acme.requests.clear()
    if method == "bulkAddLeads":
        arguments = {"method": method, "body": body | {"campaign_id": campaign}}
    else:
        arguments = {"method": method, "parameters": {"id": campaign}, "body": body}

    propose(fake_openai, rpc, "RunInstantlyMethod", arguments)

    assert tool_output(fake_openai)["error"] == WAITING
    assert [r for r in acme.requests if r.method != "GET"] == []
    assert acme.leads_in(campaign) == ["anna@werk1.de"]
    assert acme.campaign(campaign)["daily_limit"] == 30


def test_while_a_launch_card_waits_its_campaign_can_still_be_paused(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    acme.requests.clear()

    _, events = propose(
        fake_openai,
        rpc,
        "RunInstantlyMethod",
        {"method": "pauseCampaign", "parameters": {"id": campaign}},
    )

    assert "error" not in tool_output(fake_openai)
    assert acme.requests == []
    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert [(r.method, r.path) for r in acme.requests] == [
        ("POST", f"/api/v2/campaigns/{campaign}/pause")
    ]
    assert activations(acme) == []


@pytest.mark.parametrize(("change", "what"), CHANGES)
def test_a_campaign_changed_in_instantly_after_the_card_was_made_isnt_launched(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    acme: FakeInstantly,
    change: Callable[[Json], None],
    what: str,
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    change(acme.campaign(campaign))

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == (
        f"The campaign changed after the card was made: {what}. Nothing was sent."
    )
    assert activations(acme) == []


def test_a_campaign_given_more_people_after_the_card_was_made_isnt_launched(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    acme.add_lead("ws-acme", "jonas@werk2.de", campaign_id=campaign)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == (
        "The campaign changed after the card was made: who is in it, "
        "personalized content. Nothing was sent."
    )
    assert activations(acme) == []


def test_a_campaign_whose_people_were_swapped_after_the_card_was_made_isnt_launched(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    acme.remove_lead(campaign, "anna@werk1.de")
    acme.add_lead("ws-acme", "jonas@werk2.de", campaign_id=campaign)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == (
        "The campaign changed after the card was made: who is in it, "
        "personalized content. Nothing was sent."
    )
    assert activations(acme) == []


def test_the_card_shows_every_variant_of_every_email_who_is_copied_and_when_it_starts(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    held = acme.campaign(campaign)
    another_variant(held)
    start_date(held)
    held.update(cc_list=["boss@acme.com"], bcc_list=["crm@acme.com"])

    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})

    shown = card_of(events)["campaign"]
    assert shown["emails"] == [
        {
            "variants": [
                {"subject": "Hello", "text": "Hi {{firstName}}"},
                {"subject": "Hello again", "text": "Hi there"},
            ],
            "then_wait_days": 0.0,
        }
    ]
    assert (shown["cc"], shown["bcc"]) == (["boss@acme.com"], ["crm@acme.com"])
    assert shown["schedule"] == [
        "Mon,Tue,Wed,Thu,Fri 09:00-17:00 America/Danmarkshavn",
        "From 2026-12-01",
    ]


@pytest.mark.parametrize("sending", [False, True], ids=["launch", "add_people"])
def test_the_card_shows_every_link_with_its_address_in_every_variant(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, sending: bool
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    links(acme.campaign(campaign))
    if sending:
        acme.set_status(campaign, 1)
        arguments = {
            "method": "bulkAddLeads",
            "body": {"campaign_id": campaign, "leads": [{"email": "lena@werk2.de"}]},
        }
        _, events = propose(fake_openai, rpc, "RunInstantlyMethod", arguments)
    else:
        _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})

    [email] = card_of(events)["campaign"]["emails"]
    assert email["variants"] == [
        {"subject": "Hello", "text": "See our pricing (https://example.com/pricing)."},
        {
            "subject": "Hello again",
            "text": "Book a call (https://cal.example/priya) or https://example.com",
        },
    ]


def test_someone_left_out_in_the_campaign_is_named_on_the_card_and_it_isnt_launched(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.add_lead("ws-acme", "raj@werk9.de", campaign_id=campaign)
    with closing(connect()) as database:
        leave_out(database, email="raj@werk9.de", now=2.0)

    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    card = card_of(events)
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert card["campaign"]["left_out"] == ["raj@werk9.de"]
    assert "1 lead in it the user left out: raj@werk9.de" in tool_output(fake_openai)["message"]
    leads_read = [r.body for r in acme.requests if r.path == "/api/v2/leads/list"]
    assert leads_read[0] == {"campaign": campaign, "limit": 100}
    assert (updates[-1]["status"], updates[-1]["problem"]) == ("failed", LEFT_OUT_IN_IT)
    assert activations(acme) == []


def test_someone_left_out_after_the_card_was_made_stops_the_launch(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.add_lead("ws-acme", "raj@werk9.de", campaign_id=campaign)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    with closing(connect()) as database:
        leave_out(database, email="raj@werk9.de", now=2.0)

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert card_of(events)["campaign"]["left_out"] == []
    assert (updates[-1]["status"], updates[-1]["problem"]) == ("failed", LEFT_OUT_IN_IT)
    assert activations(acme) == []


def test_instantly_failing_on_its_side_mid_launch_ends_unknown(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    acme.fail("POST", f"/api/v2/campaigns/{campaign}/activate", 502, "Bad gateway")

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert (updates[-1]["status"], updates[-1]["problem"]) == ("unknown", UNKNOWN)
