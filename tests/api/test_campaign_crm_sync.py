"""Campaign observations keep selected CRM contacts and activity current without resending."""

from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.store.connections import find_connection, save_settings
from atlas.store.db import connect
from atlas.store.rolodex_pages import Refused
from atlas.store.rolodex_people import accounts_of, crm_links_of, page_for_address
from tests.api.campaign_sending_cases import requested
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_campaign_checks import campaign_mailbox as campaign_mailbox
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail
from tests.tools.crm_cards import seed_pages


def configure(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
    campaign_id: str,
) -> str:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    seed_pages(fake_hubspot)
    connection = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "hubspot"
    )
    revised = requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"crm_connection_id": connection},
        },
    )
    assert revised["campaign"]["plan"]["crm_connection_id"] == connection
    return connection


def test_campaign_send_and_delegated_reply_keep_crm_contacts_and_activity_current(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
) -> None:
    campaign_id, person_id = campaign_mailbox
    connection = configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
    sent = requested(
        fake_openai,
        rpc,
        "SendCampaignMessage",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert sent["status"] == "completed", sent
    notes = [r for r in fake_hubspot.writes if r.url.path.endswith("/notes")]
    assert len(notes) == 1
    assert notes[0].body["associations"][0]["to"]["id"] == "5512"
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    thread = next(e["thread_id"] for e in checked["events"] if e["kind"] == "sent")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            thread_id=thread,
            sender="Bob Buyer <bob@acme.com>",
            to="rep@acme.com",
            subject="Re: Hello",
            text="Interested. Priya asked me to speak with you.",
            received=2_000_000_000_000,
        )
    )
    replied = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert replied["crm_sync"]["incomplete"] is False, replied
    contacts = [r for r in fake_hubspot.writes if r.url.path.endswith("/contacts")]
    assert [r.body["properties"]["email"] for r in contacts] == ["bob@acme.com"]
    assert contacts[0].body["properties"]["email"] == "bob@acme.com"
    assert contacts[0].body["properties"]["firstname"] == "Bob"
    notes = [r for r in fake_hubspot.writes if r.url.path.endswith("/notes")]
    assert len(notes) == 3
    assert any("Priya asked me" in r.body["properties"]["hs_note_body"] for r in notes)
    bob, priya = page_for_address("bob@acme.com"), page_for_address("priya@acme.com")
    assert bob and priya and bob.path != priya.path
    with closing(connect()) as database:
        selected = find_connection(database, connection)
    assert selected is not None
    assert [link.account in accounts_of(selected) for link in crm_links_of(bob.path)] == [True]
    requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert len(fake_hubspot.writes) == len(contacts) + len(notes)
    assert len(fake_google.sent("rep@acme.com")) == 1


def test_failed_crm_update_preserves_send_and_does_not_repeat_it(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
) -> None:
    campaign_id, person_id = campaign_mailbox
    configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
    fake_hubspot.refuse_changes("CRM temporarily refuses the note")
    arguments = {
        "campaign_id": campaign_id,
        "expected_revision": 2,
        "person_id": person_id,
        "sequence_step_id": "intro",
    }
    sent = requested(fake_openai, rpc, "SendCampaignMessage", arguments)
    assert sent["status"] == "completed", sent
    assert sent["crm_sync"]["incomplete"] is True
    again = requested(fake_openai, rpc, "SendCampaignMessage", arguments)
    assert again["reused"] is True
    assert len(fake_google.sent("rep@acme.com")) == 1
    fake_hubspot.allow_changes()
    recovered = requested(
        fake_openai,
        rpc,
        "RecordCampaignInCrm",
        {"campaign_id": campaign_id, "retry_failed": True},
    )
    assert recovered["incomplete"] is False, recovered
    requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert len([r for r in fake_hubspot.writes if r.url.path.endswith("/notes")]) == 2
    assert len(fake_google.sent("rep@acme.com")) == 1


def test_selecting_crm_during_a_running_provider_campaign_does_not_pause_or_relaunch_outreach(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_instantly: FakeInstantly,
    clock: MovableClock,
) -> None:
    campaign_id, external_id = owned_campaign
    configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
    campaign = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    assert campaign["status"] == "running", campaign
    assert fake_instantly.campaign(external_id)["status"] == 1
    fake_instantly.add_sent(
        "ws-acme",
        external_id,
        lead="priya@acme.com",
        at="2026-10-09T09:00:00.000Z",
        frm="rep@acme-mail.com",
    )
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked["crm_sync"]["incomplete"] is False, checked
    assert len([r for r in fake_hubspot.writes if r.url.path.endswith("/notes")]) == 1
    assert len([r for r in fake_instantly.requests if r.path.endswith("/activate")]) == 1
    assert not any(r.path.endswith("/pause") for r in fake_instantly.requests)


@pytest.mark.parametrize("confirmed_refusal", [False, True])
def test_contact_creation_reconciles_or_retries_without_duplicates(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
    confirmed_refusal: bool,
) -> None:
    campaign_id, person_id = campaign_mailbox
    configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
    sent = requested(
        fake_openai,
        rpc,
        "SendCampaignMessage",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert sent["status"] == "completed"
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    thread = next(event["thread_id"] for event in checked["events"] if event["kind"] == "sent")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            thread_id=thread,
            sender="Bob Buyer <bob@acme.com>",
            to="rep@acme.com",
            subject="Re: Hello",
            text="Interested",
            received=2_000_000_000_000,
        )
    )
    if confirmed_refusal:
        fake_hubspot.refuse_changes("Confirmed missing-contact creation refusal")
    else:
        fake_hubspot.fail_reads_after_next_contact()
    failed = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert failed["crm_sync"]["incomplete"] is True
    assert (
        rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]["progress"][
            "crm_pending"
        ]
        == 1
    )
    requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    contacts = [r for r in fake_hubspot.writes if r.url.path.endswith("/contacts")]
    assert len(contacts) == 1
    assert len(fake_google.sent("rep@acme.com")) == 1
    fake_hubspot.restore_reads()
    fake_hubspot.allow_changes()
    recovered = requested(
        fake_openai,
        rpc,
        "RecordCampaignInCrm",
        {"campaign_id": campaign_id, "retry_failed": confirmed_refusal},
    )
    assert recovered["incomplete"] is False, recovered
    assert len([r for r in fake_hubspot.writes if r.url.path.endswith("/contacts")]) == (
        2 if confirmed_refusal else 1
    )


@pytest.mark.parametrize("external_recording", [False, True])
def test_disabled_or_external_crm_recording_does_not_add_an_automatic_recorder(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_instantly: FakeInstantly,
    clock: MovableClock,
    external_recording: bool,
) -> None:
    campaign_id, external_id = owned_campaign
    connection = configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
    campaign = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    if external_recording:
        with closing(connect()) as database:
            save_settings(
                database, campaign["plan"]["sender_connection_id"], {"crm_recording": "yes"}
            )
    revised = requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "changes": {"crm_sync": external_recording, "crm_connection_id": ""},
        },
    )
    assert revised["campaign"]["plan"]["crm_connection_id"] == ""
    fake_instantly.add_sent(
        "ws-acme",
        external_id,
        lead="priya@acme.com",
        at="2026-10-09T09:00:00.000Z",
        frm="rep@acme-mail.com",
    )
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked["campaign"]["progress"]["sent"] == 1
    assert fake_hubspot.writes == []
    if external_recording:
        requested(
            fake_openai,
            rpc,
            "UpdateCampaign",
            {
                "action": "revise",
                "campaign_id": campaign_id,
                "expected_revision": 3,
                "changes": {"crm_connection_id": connection},
            },
        )
        checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
        assert checked["crm_sync"]["incomplete"] is False, checked
        assert len([r for r in fake_hubspot.writes if r.url.path.endswith("/notes")]) == 1


def test_restarted_contact_intent_reconciles_existing_contact_without_recreating(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
) -> None:
    campaign_id, person_id = campaign_mailbox
    configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
    requested(
        fake_openai,
        rpc,
        "SendCampaignMessage",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    with closing(connect()) as database:
        database.execute(
            "UPDATE campaign_operations SET status='started',result_json=NULL "
            "WHERE id IN (SELECT operation_id FROM campaign_crm_contacts)"
        )
        database.execute("DELETE FROM campaign_crm_events")
        database.commit()
    recovered = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert recovered["crm_sync"]["incomplete"] is False, recovered
    assert not [r for r in fake_hubspot.writes if r.url.path.endswith("/contacts")]
    assert len([r for r in fake_hubspot.writes if r.url.path.endswith("/notes")]) == 1
    assert len(fake_google.sent("rep@acme.com")) == 1


def test_another_connected_rep_mailbox_is_not_a_prospect_reply(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    campaign_id, person_id = campaign_mailbox
    connect_google(rpc, browser, fake_google, "rep-alias@acme.com")
    requested(
        fake_openai,
        rpc,
        "SendCampaignMessage",
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    thread = next(e["thread_id"] for e in checked["events"] if e["kind"] == "sent")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            thread_id=thread,
            sender="Rep Alias <rep-alias@acme.com>",
            to="rep@acme.com",
            subject="Re: Hello",
            text="Internal reminder",
            received=2_000_000_000_000,
        )
    )
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked["campaign"]["progress"]["replied"] == 0
    assert not [e for e in checked["events"] if e["kind"] == "reply"]


def test_bounces_and_opt_outs_stay_out_of_crm_activity_and_pending_updates(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_instantly: FakeInstantly,
    clock: MovableClock,
) -> None:
    campaign_id, external_id = owned_campaign
    configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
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
    assert checked["crm_sync"]["incomplete"] is False, checked
    assert fake_hubspot.writes == []
    assert checked["campaign"]["progress"]["crm_pending"] == 0


def test_a_created_contact_that_cannot_be_linked_is_reconciled_not_created_again(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.tools import campaign_crm_contacts

    campaign_id, person_id = campaign_mailbox
    configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
    sent = requested(
        fake_openai,
        rpc,
        "SendCampaignMessage",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert sent["status"] == "completed"
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    thread = next(event["thread_id"] for event in checked["events"] if event["kind"] == "sent")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            thread_id=thread,
            sender="Bob Buyer <bob@acme.com>",
            to="rep@acme.com",
            subject="Re: Hello",
            text="Interested",
            received=2_000_000_000_000,
        )
    )
    remember = campaign_crm_contacts.crm_person

    def refused(*args: object, **kwargs: object) -> str:
        raise Refused("the Rolodex kept changing")

    monkeypatch.setattr(campaign_crm_contacts, "crm_person", refused)
    failed = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert failed["crm_sync"]["incomplete"] is True
    assert len([r for r in fake_hubspot.writes if r.url.path.endswith("/contacts")]) == 1
    monkeypatch.setattr(campaign_crm_contacts, "crm_person", remember)

    async def lagging(*args: object) -> None:
        return None

    # A CRM's search index can lag a creation it accepted: the retry must not create again.
    search = campaign_crm_contacts.crm_contacts.search
    monkeypatch.setattr(campaign_crm_contacts.crm_contacts, "search", lagging)
    requested(
        fake_openai,
        rpc,
        "RecordCampaignInCrm",
        {"campaign_id": campaign_id, "retry_failed": True},
    )
    assert len([r for r in fake_hubspot.writes if r.url.path.endswith("/contacts")]) == 1
    monkeypatch.setattr(campaign_crm_contacts.crm_contacts, "search", search)
    recovered = requested(
        fake_openai,
        rpc,
        "RecordCampaignInCrm",
        {"campaign_id": campaign_id, "retry_failed": True},
    )
    assert recovered["incomplete"] is False, recovered
    assert len([r for r in fake_hubspot.writes if r.url.path.endswith("/contacts")]) == 1


def test_contact_creation_authority_change_marks_receipt_uncertain(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from typing import Any

    from atlas import authority
    from atlas.tools import campaign_crm_contacts

    campaign_id, person_id = campaign_mailbox
    configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
    sent = requested(
        fake_openai,
        rpc,
        "SendCampaignMessage",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert sent["status"] == "completed"
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    thread = next(event["thread_id"] for event in checked["events"] if event["kind"] == "sent")
    google_id = next(
        conn["id"]
        for conn in rpc.call("connection.list")["connections"]
        if conn["provider"] == "google"
    )
    with closing(connect()) as database:
        google_conn = find_connection(database, google_id)
    assert google_conn is not None
    mailbox = google_conn.address
    fake_google.mailbox(mailbox).add(
        Mail(
            thread_id=thread,
            sender="Bob Buyer <bob@acme.com>",
            to=mailbox,
            subject="Re: Hello",
            text="Interested",
            received=2_000_000_000_000,
        )
    )

    real_create = campaign_crm_contacts.crm_contacts.create

    async def bump_then_create(reach: Any, fields: Any) -> Any:
        with closing(connect()) as database:
            database.execute(
                "INSERT INTO campaign_revisions"
                "(campaign_id, revision, plan_json, skills_json, direction_json,"
                " task_id, created_at) "
                "SELECT campaign_id, revision + 1, plan_json, skills_json, direction_json,"
                " task_id, created_at "
                "FROM campaign_revisions WHERE campaign_id = ? "
                "ORDER BY revision DESC LIMIT 1",
                (campaign_id,),
            )
            database.execute(
                "UPDATE campaigns SET revision = revision + 1 WHERE id = ?",
                (campaign_id,),
            )
            database.commit()
        authority.check_research()
        return await real_create(reach, fields)

    monkeypatch.setattr(campaign_crm_contacts.crm_contacts, "create", bump_then_create)
    failed = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert failed["crm_sync"]["incomplete"] is True

    with closing(connect()) as database:
        row = database.execute(
            "SELECT o.status, o.result_json FROM campaign_operations o "
            "JOIN campaign_crm_contacts c ON c.operation_id = o.id "
            "WHERE c.email = 'bob@acme.com'"
        ).fetchone()
    assert row is not None
    status, result_json = row
    assert status == "uncertain", (status, result_json)
    assert json.loads(result_json)["uncertain"] is True
