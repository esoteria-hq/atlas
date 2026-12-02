"""What the Instantly launch guard tests share (tests/api/test_ws_instantly_launch_guards_*.py):
the Instantly fake, a campaign Atlas made, the changes made behind a card's back, and how its
launch settles."""

from collections.abc import Callable
from typing import Any

import pytest

from tests.api.instantly_chat import ACME_KEY, atlas_campaign, connect_instantly
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of
from tests.api.test_ws_instantly_launch import propose
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


@pytest.fixture(autouse=True)
def acme(fake_instantly: FakeInstantly, rpc: Rpc) -> FakeInstantly:
    """Priya's Instantly workspace, Acme Outbound, connected."""
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    connect_instantly(rpc, fake_instantly)
    return fake_instantly


WAITING = (
    "A launch card for “Atlas: Germany” is waiting for the user: dismiss it first, then change"
    " the campaign. Nothing was sent."
)


def _step(campaign: Json) -> Json:
    return campaign["sequences"][0]["steps"][0]


def _another_variant(campaign: Json) -> None:
    _step(campaign)["variants"].append({"subject": "Hello again", "body": "Hi there"})


def _a_link(campaign: Json) -> None:
    link = '<a href="https://elsewhere.example">Hi</a> {{firstName}}'
    _step(campaign)["variants"][0]["body"] = link


def _schedule(campaign: Json) -> None:
    campaign["campaign_schedule"]["schedules"][0]["timing"]["to"] = "20:00"


def _start_date(campaign: Json) -> None:
    campaign["campaign_schedule"]["start_date"] = "2026-12-01"


def _setting(**fields: object) -> Callable[[Json], None]:
    return lambda campaign: campaign.update(fields)


# By name for a test that changes a campaign twice; CHANGES's rows keep the private names, which
# are their test ids.
another_variant, start_date = _another_variant, _start_date

CHANGES = [
    (_another_variant, "its emails"),
    (_a_link, "its emails"),
    (_setting(email_list=["raj@acme-mail.com"]), "its sending accounts"),
    (_setting(cc_list=["boss@acme.com"]), "who is copied"),
    (_setting(bcc_list=["crm@acme.com"]), "who is copied"),
    (_schedule, "when it sends"),
    (_start_date, "when it sends"),
    (_setting(daily_limit=500), "its daily limit"),
    (_setting(stop_on_reply=False), "stopping on a reply"),
]


def adding_lena(fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly) -> tuple[str, Json]:
    """A campaign Atlas made, sending, and a card adding Lena to it; the campaign and the card."""
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.set_status(campaign, 1)
    arguments = {
        "method": "bulkAddLeads",
        "body": {"campaign_id": campaign, "leads": [{"email": "lena@werk2.de"}]},
    }
    _, events = propose(fake_openai, rpc, "RunInstantlyMethod", arguments)
    return campaign, card_of(events)


def leads_added(acme: FakeInstantly) -> list[Any]:
    return [r.body for r in acme.requests if r.path == "/api/v2/leads/add"]


def links(campaign: Json) -> None:
    variants = _step(campaign)["variants"]
    variants[0]["body"] = '<p>See <a href="https://example.com/pricing">our pricing</a>.</p>'
    variants.append(
        {
            "subject": "Hello again",
            "body": 'Book <a href="https://cal.example/priya">a call</a> or'
            ' <a href="https://example.com">https://example.com</a>',
        }
    )


LEFT_OUT_IN_IT = (
    "raj@werk9.de is in the campaign, but you left them out: remove them from it in Instantly"
    " (Atlas can't remove leads), then ask Atlas for a new card. Nothing was sent."
)
