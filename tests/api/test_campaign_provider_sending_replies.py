"""What an owned provider sequence actually heard back: checks follow reply pages and count each
event once, a reply's stop drift pauses the owned queue, a confirmed bounce invalidates only that
address for future sending, and a delegated reply keeps its sender apart from the campaign's lead,
while a missing or ambiguous sender can choose no response or opt-out."""

from contextlib import closing

import pytest

from atlas.store import campaign_events
from atlas.store.db import connect
from atlas.store.rolodex_people import left_out_of
from tests.api.campaign_sending_cases import requested
from tests.api.rpc import Rpc
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI

# The owned campaign's sending account (tests/api/owned_campaign.py).
SENDER = "rep@acme-mail.com"  # allow-word: rep - the address owned_campaign adds


def test_provider_checks_follow_reply_pages_and_deduplicate_actual_events(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    fake_instantly.set_numbers(external_id, emails_sent_count=1, reply_count_unique=1)
    sent_id = fake_instantly.add_sent(
        "ws-acme",
        external_id,
        lead="priya@acme.com",
        at="2026-10-09T09:00:00.000Z",
        frm=SENDER,
    )
    for _ in range(101):
        fake_instantly.add_reply(
            "ws-acme",
            external_id,
            lead="priya@acme.com",
            text="Interested. Please send details.",
            to=SENDER,
        )
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked["campaign"]["progress"]["sent"] == 1
    assert checked["campaign"]["progress"]["delivered"] == 0
    assert checked["campaign"]["progress"]["replied"] == 1
    assert checked["gaps"] == []
    with closing(connect()) as database:
        retained = campaign_events.list_events(database, campaign_id, limit=200)
        assert len([event for event in retained if event["kind"] == "reply"]) == 101
        assert any(
            event["kind"] == "sent" and event["external_id"] == sent_id for event in retained
        )
    again = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert again["changed"] is False


def test_provider_reply_stop_drift_pauses_the_owned_queue(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    fake_instantly.campaign(external_id)["stop_on_reply"] = False
    fake_instantly.add_reply(
        "ws-acme", external_id, lead="priya@acme.com", text="Interested", to=SENDER
    )
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked["campaign"]["status"] == "paused"
    assert checked["campaign"]["progress"]["replied"] == 1
    assert fake_instantly.campaign(external_id)["status"] == 2


def test_confirmed_bounce_invalidates_only_the_address_for_future_sending(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    fake_instantly.answer(
        "POST",
        "/api/v2/leads/list",
        {
            "items": [
                {
                    "id": "bounced-owned-lead",
                    "campaign": external_id,
                    "email": "priya@acme.com",
                    "status": -1,
                }
            ],
            "next_starting_after": None,
        },
    )
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert any(event["kind"] == "bounce" for event in checked["events"])
    with closing(connect()) as database:
        from atlas.store.campaign_bounces import bounced
        from atlas.store.left_out import left_out_people

        assert bounced(database, "priya@acme.com")
        assert not bounced(database, "priya@new-acme.com")
        assert not any(person.email == "priya@acme.com" for person in left_out_people(database))


@pytest.mark.parametrize("category", ["positive", "opt_out"])
def test_delegated_provider_reply_keeps_sender_separate_from_campaign_lead(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
    category: str,
) -> None:
    campaign_id, external_id = owned_campaign
    quote = "Please stop contacting me" if category == "opt_out" else "Interested"
    fake_instantly.add_reply(
        "ws-acme",
        external_id,
        lead="priya@acme.com",
        frm="Bob <bob@acme.com>",
        text=quote,
        to=SENDER,
    )
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    event = next(event for event in checked["events"] if event["kind"] == "reply")
    triaged = requested(
        fake_openai,
        rpc,
        "UpdateCampaignReply",
        {
            "action": "triage",
            "campaign_id": campaign_id,
            "event_id": event["id"],
            "category": category,
            "quote": quote,
            "reason": "Use the actual reply sender",
        },
    )
    assert triaged["saved"] is True
    read = requested(
        fake_openai,
        rpc,
        "UpdateCampaignReply",
        {
            "action": "read",
            "campaign_id": campaign_id,
            "event_id": event["id"],
        },
    )
    assert read["source"]["email"] == "priya@acme.com"
    assert read["source"]["reply_sender"] == "bob@acme.com"
    if category == "positive":
        draft = requested(
            fake_openai,
            rpc,
            "UpdateCampaignReply",
            {
                "action": "draft",
                "campaign_id": campaign_id,
                "event_id": event["id"],
                "subject": "Re: Atlas",
                "body": "Thanks Bob, what would help?",
            },
        )
        assert draft["draft"]["to"] == "bob@acme.com"
    with closing(connect()) as database:
        from atlas.store.campaign_events import stopped
        from atlas.store.left_out import left_out_people

        excluded = {person.email for person in left_out_people(database)}
        assert ("bob@acme.com" in excluded) == (category == "opt_out")
        assert "priya@acme.com" not in excluded
        assert stopped(database, campaign_id, "priya@acme.com")
    held = left_out_of(["bob@acme.com"])
    if category == "opt_out":
        assert (held["bob@acme.com"].by, held["bob@acme.com"].why) == ("them", quote)
    else:
        assert held == {}


@pytest.mark.parametrize("sender", ["", "bob@acme.com, eve@acme.com"])
def test_missing_or_ambiguous_provider_sender_cannot_choose_a_response_or_opt_out(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
    sender: str,
) -> None:
    campaign_id, external_id = owned_campaign
    fake_instantly.add_reply(
        "ws-acme",
        external_id,
        lead="priya@acme.com",
        frm=sender,
        text="Interested",
        to=SENDER,
    )
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    event = next(event for event in checked["events"] if event["kind"] == "reply")
    requested(
        fake_openai,
        rpc,
        "UpdateCampaignReply",
        {
            "action": "triage",
            "campaign_id": campaign_id,
            "event_id": event["id"],
            "category": "positive",
            "quote": "Interested",
            "reason": "Sender is unresolved",
        },
    )
    draft = requested(
        fake_openai,
        rpc,
        "UpdateCampaignReply",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "event_id": event["id"],
            "subject": "Re: Atlas",
            "body": "Thanks, what would help?",
        },
    )
    assert "actual reply sender" in draft["error"]
    triaged = requested(
        fake_openai,
        rpc,
        "UpdateCampaignReply",
        {
            "action": "triage",
            "campaign_id": campaign_id,
            "event_id": event["id"],
            "category": "opt_out",
            "quote": "Interested",
            "reason": "Cannot identify sender",
        },
    )
    assert "actual reply sender" in triaged["error"]
    with closing(connect()) as database:
        from atlas.store.left_out import left_out_people

        assert left_out_people(database) == []
