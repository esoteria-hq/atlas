"""A card adding people to an Instantly campaign already sending adds exactly whom it shows: a
campaign changed after the card was made, or one that can't be read again, gets nobody, while
someone else joining doesn't stop it; and Instantly failing on its side while adding ends
unknown."""

from collections.abc import Callable

import pytest

from tests.api.instantly_chat import atlas_campaign
from tests.api.instantly_launch_guard_cases import CHANGES, Json, adding_lena, leads_added
from tests.api.instantly_launch_guard_cases import acme as acme
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.test_ws_instantly_launch import UNKNOWN, propose
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(("change", "what"), CHANGES)
def test_a_sending_campaign_changed_after_an_add_people_card_was_made_gets_nobody(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    acme: FakeInstantly,
    change: Callable[[Json], None],
    what: str,
) -> None:
    campaign, card = adding_lena(fake_openai, rpc, acme)
    change(acme.campaign(campaign))

    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == (
        f"The campaign changed after the card was made: {what}. Nothing was sent."
    )
    assert leads_added(acme) == []
    assert acme.leads_in(campaign) == ["anna@werk1.de"]


def test_someone_else_joining_a_sending_campaign_doesnt_stop_an_add_people_card(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign, card = adding_lena(fake_openai, rpc, acme)
    acme.add_lead("ws-acme", "jonas@werk2.de", campaign_id=campaign)

    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "sent"
    assert acme.leads_in(campaign) == ["anna@werk1.de", "jonas@werk2.de", "lena@werk2.de"]


def test_an_add_people_card_whose_campaign_cant_be_read_again_adds_nobody(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign, card = adding_lena(fake_openai, rpc, acme)
    acme.fail("GET", f"/api/v2/campaigns/{campaign}", 404, "Campaign not found.")

    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert (updates[-1]["status"], updates[-1]["problem"]) == (
        "failed",
        "Atlas couldn't read the campaign again before adding people to it: Instantly has no"
        " such item: Campaign not found. Nothing was sent.",
    )
    assert leads_added(acme) == []


def test_instantly_failing_on_its_side_while_adding_people_to_a_sending_campaign_ends_unknown(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.set_status(campaign, 1)
    arguments = {
        "method": "bulkAddLeads",
        "body": {"campaign_id": campaign, "leads": [{"email": "lena@werk2.de"}]},
    }
    _, events = propose(fake_openai, rpc, "RunInstantlyMethod", arguments)
    acme.fail("POST", "/api/v2/leads/add", 503, "Service unavailable")

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert (updates[-1]["status"], updates[-1]["problem"]) == ("unknown", UNKNOWN)
