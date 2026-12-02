"""Native CRMs create and reuse campaign contacts through authenticated API runs."""

from contextlib import closing

import pytest

from atlas.store.db import connect
from atlas.store.prospects import Prospect, make_list
from tests.api.campaign_sending_cases import requested
from tests.api.rpc import Rpc
from tests.api.test_campaign_checks import campaign_mailbox as campaign_mailbox
from tests.crm_week.pipedrive import connect_pipedrive
from tests.crm_week.salesforce import connect_salesforce
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_pipedrive import FakePipedrive
from tests.fakes.fake_salesforce import FakeSalesforce


@pytest.mark.parametrize("provider", ["salesforce", "pipedrive"])
def test_native_crm_contact_creation_and_activity_reuse(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_salesforce: FakeSalesforce,
    fake_pipedrive: FakePipedrive,
    provider: str,
) -> None:
    campaign_id, _ = campaign_mailbox
    connection = (
        connect_salesforce(fake_salesforce)
        if provider == "salesforce"
        else connect_pipedrive(fake_pipedrive)
    )
    with closing(connect()) as database:
        listed = make_list(
            database,
            name="New buyers",
            ask="Founders",
            source="hunter",
            search={},
            people=[Prospect(name="Alex Buyer", email="alex@beta.com", email_status="verified")],
            session_id=None,
            now=1.0,
        )
    requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"crm_connection_id": connection, "prospect_list_id": listed.list.id},
        },
    )
    requested(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": listed.list.id + ":1",
            "sequence_step_id": "intro",
            "subject": "A question",
            "body": "Hello Alex, could Atlas help?",
        },
    )
    sent = requested(
        fake_openai,
        rpc,
        "SendCampaignMessage",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": listed.list.id + ":1",
            "sequence_step_id": "intro",
        },
    )
    assert sent["status"] == "completed", sent
    assert sent["crm_sync"]["incomplete"] is False, sent
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked["campaign"]["progress"]["crm_pending"] == 0
    fake = fake_salesforce if provider == "salesforce" else fake_pipedrive
    posts = [request for request in fake.requests if request.method == "POST"]
    contact_posts = [
        request
        for request in posts
        if request.url.path.endswith("/Contact") or request.url.path.endswith("/persons")
    ]
    assert len(contact_posts) == 1
