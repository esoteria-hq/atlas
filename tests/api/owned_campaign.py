"""Build an owned Stacked campaign through real engine calls for provider integration tests."""

from contextlib import closing

from atlas.store.db import connect
from atlas.store.prospects import Prospect, make_list
from tests.api.campaign_reviews import requested_campaign_action
from tests.api.instantly_chat import ACME_KEY, connect_instantly
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI


def make_owned_campaign(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_instantly: FakeInstantly
) -> tuple[str, str]:
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    fake_instantly.add_account("ws-acme", "rep@acme-mail.com")
    connect_instantly(rpc, fake_instantly)
    connection = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "instantly"
    )
    listed_id = buyers()
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "Provider introductions",
                "mode": "send",
                "audience": "Founders",
                "desired_count": 1,
                "requirements": ["email", "verification", "draft", "sending"],
                "prospect_list_id": listed_id,
                "sender_connection_id": connection,
                "sender_accounts": ["rep@acme-mail.com"],
                "schedule": "now",
                "send_window": {
                    "days": ["mon", "tue", "wed", "thu", "fri"],
                    "start": "09:00",
                    "end": "17:00",
                    "timezone": "Europe/Berlin",
                    "daily_limit": 30,
                },
                "sequence": [{"id": "intro", "subject": "Hello", "body": "Introduction"}],
            },
        },
    )
    assert "campaign" in made.result, made.result
    campaign_id = made.result["campaign"]["id"]
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": f"{listed_id}:1",
            "sequence_step_id": "intro",
            "subject": "A question for Acme",
            "body": "Hi Priya, could Atlas help your Acme team prepare for calls?",
        },
    )
    launched = requested_campaign_action(
        fake_openai,
        rpc,
        "LaunchCampaign",
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
        },
        prompt="Launch the requested provider campaign",
        call_id="requested",
    )
    assert launched.get("status") == "completed", launched.get("result")
    return campaign_id, launched["provider_campaign_id"]


def buyers(*extra: Prospect) -> str:
    with closing(connect()) as database:
        listed = make_list(
            database,
            name="Provider buyers",
            ask="Founders",
            source="hunter",
            search={},
            people=[
                Prospect(
                    name="Priya Shah",
                    company="Acme",
                    email="priya@acme.com",
                    email_status="verified",
                ),
                *extra,
            ],
            session_id=None,
            now=1.0,
        )
    return listed.list.id
