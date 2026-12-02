"""Putting a prospect list into a paused Instantly campaign from chat: `CreateInstantlyCampaign`
makes a campaign named "Atlas: …" with the sequence Atlas wrote, the rep's sending accounts,
stop-on-reply from config and a stated schedule, then adds the list's kept people with an email,
1,000 a call, skipping anyone already in the workspace. Nothing is ever activated."""

from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.api.held_policies import SETS_UP_A_CAMPAIGN
from atlas.store.db import connect
from atlas.store.left_out import leave_out
from atlas.store.prospects import Prospect, make_list
from atlas.tools.registry import definitions
from tests.api.apollo_chat import run_tool
from tests.api.instantly_chat import ACME_KEY, connect_instantly
from tests.api.rpc import Rpc
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]

LIST = "German sustainability heads"
SEQUENCE = [
    {
        "subject": "Carbon reporting at {{companyName}}",
        "body": "Hi {{firstName}},\n\nQuick question about your CSRD work.\n\nPriya",
        "then_wait_days": 3,
    },
    {"subject": "", "body": "Hi {{firstName}}, any thoughts?", "then_wait_days": 4},
    {"subject": "", "body": "Last note from me & the team."},
]


@pytest.fixture
def acme(fake_instantly: FakeInstantly, rpc: Rpc) -> FakeInstantly:
    """Priya's Instantly workspace, Acme Outbound, with two sending accounts, connected."""
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    fake_instantly.add_account("ws-acme", "priya@acme-mail.com")
    fake_instantly.add_account("ws-acme", "priya@acme-outreach.com")
    connect_instantly(rpc, fake_instantly)
    return fake_instantly


def person(
    name: str, company: str, email: str = "", title: str = "Head of Sustainability"
) -> Prospect:
    domain = email.partition("@")[2]
    return Prospect(name=name, title=title, company=company, website=domain, email=email)


def a_list(*people: Prospect, name: str = LIST) -> str:
    """A prospect list holding `people`, every row kept; its id."""
    with closing(connect()) as database:
        made = make_list(
            database,
            name=name,
            ask="Heads of sustainability in Germany",
            source="apollo",
            search={},
            people=people,
            session_id=None,
            now=1.0,
        )
    return made.list.id


def draft(fake_openai: FakeOpenAI, rpc: Rpc, **arguments: Any) -> tuple[Json, Json]:
    given: Json = {
        "list": LIST,
        "name": "Germany sustainability",
        "sequence": SEQUENCE,
        "sending_accounts": ["priya@acme-mail.com"],
    }
    return run_tool(fake_openai, rpc, "CreateInstantlyCampaign", given | arguments)


def drafted_for_anna_and_lena(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[Json, Json]:
    """The rep, in Berlin, drafts a campaign for a list of Anna Weber and Lena Vogt (no title)."""
    config.save_rep_timezone("Europe/Berlin")
    a_list(
        person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"),
        person("Lena Vogt", "Werk 2 GmbH", "lena@werk2.de", title=""),
    )
    return draft(fake_openai, rpc)


def test_a_draft_makes_a_campaign_with_the_sequence_in_instantlys_shape(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    drafted_for_anna_and_lena(fake_openai, rpc)

    accounts, reaccounts, made, _ = acme.requests
    assert reaccounts.path == accounts.path
    assert (accounts.method, accounts.path, accounts.key) == ("GET", "/api/v2/accounts", ACME_KEY)
    assert (made.method, made.path) == ("POST", "/api/v2/campaigns")
    assert made.body == {
        "name": "Atlas: Germany sustainability",
        "campaign_schedule": {
            "schedules": [
                {
                    "name": "Atlas",
                    "timing": {"from": "09:00", "to": "17:00"},
                    "days": {
                        "0": False,
                        "1": True,
                        "2": True,
                        "3": True,
                        "4": True,
                        "5": True,
                        "6": False,
                    },
                    "timezone": "Europe/Belgrade",
                }
            ]
        },
        "sequences": [
            {
                "steps": [
                    {
                        "type": "email",
                        "delay": 3,
                        "delay_unit": "days",
                        "variants": [
                            {
                                "subject": "Carbon reporting at {{companyName}}",
                                "body": "Hi {{firstName}},<br/><br/>Quick question about your"
                                " CSRD work.<br/><br/>Priya",
                            }
                        ],
                    },
                    {
                        "type": "email",
                        "delay": 4,
                        "delay_unit": "days",
                        "variants": [{"subject": "", "body": "Hi {{firstName}}, any thoughts?"}],
                    },
                    {
                        "type": "email",
                        "delay": 0,
                        "delay_unit": "days",
                        "variants": [{"subject": "", "body": "Last note from me &amp; the team."}],
                    },
                ]
            }
        ],
        "email_list": ["priya@acme-mail.com"],
        "daily_limit": 30,
        "stop_on_reply": True,
    }


def test_a_draft_adds_the_lists_people_with_an_email_skipping_the_workspace(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    result, _ = drafted_for_anna_and_lena(fake_openai, rpc)

    *_, added = acme.requests
    campaign_id = result["campaign_id"]
    assert (added.method, added.path) == ("POST", "/api/v2/leads/add")
    assert added.body == {
        "campaign_id": campaign_id,
        "leads": [
            {
                "email": "anna@werk1.de",
                "first_name": "Anna",
                "last_name": "Weber",
                "company_name": "Werk 1 GmbH",
                "website": "werk1.de",
                "job_title": "Head of Sustainability",
            },
            {
                "email": "lena@werk2.de",
                "first_name": "Lena",
                "last_name": "Vogt",
                "company_name": "Werk 2 GmbH",
                "website": "werk2.de",
            },
        ],
        "skip_if_in_workspace": True,
    }
    assert acme.leads_in(campaign_id) == ["anna@werk1.de", "lena@werk2.de"]


def test_a_last_name_apollo_hid_is_never_sent_as_the_leads_last_name(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    a_list(person("Anna We***r", "Werk 1 GmbH", "anna@werk1.de"))

    result, _ = draft(fake_openai, rpc)

    *_, added = acme.requests
    assert result["added"] == 1
    assert added.body["leads"] == [
        {
            "email": "anna@werk1.de",
            "first_name": "Anna",
            "company_name": "Werk 1 GmbH",
            "website": "werk1.de",
            "job_title": "Head of Sustainability",
        }
    ]


def test_a_draft_stays_paused_and_says_what_it_made_and_when_it_sends(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    result, step = drafted_for_anna_and_lena(fake_openai, rpc)

    campaign_id = result["campaign_id"]
    assert acme.campaign(campaign_id)["status"] == 0
    assert result["workspace"] == "Acme Outbound"
    assert result["campaign"] == "Atlas: Germany sustainability"
    assert result["status"] == "draft"
    assert result["sends"] == (
        "Mon-Fri 09:00-17:00 in the user's timezone, Europe/Berlin (Instantly's Europe/Belgrade)"
    )
    assert result["daily_limit"] == 30
    assert result["stop_on_reply"] is True
    assert result["added"] == 2
    assert result["skipped"] == []
    assert step["ok"] is True
    assert result["message"] == (
        "Made “Atlas: Germany sustainability” in Acme Outbound, paused: nothing is sent until"
        " it's launched. Added 2 people from “German sustainability heads”."
    )


def test_a_teammates_lead_is_skipped_and_named(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    theirs = acme.add_campaign("ws-acme", "Raj's DACH push", status=1)
    acme.add_lead("ws-acme", "Jonas@werk2.de", campaign_id=theirs)
    a_list(
        person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"),
        person("Jonas Braun", "Werk 2 GmbH", "jonas@werk2.de"),
    )

    result, _ = draft(fake_openai, rpc)

    assert acme.leads_in(result["campaign_id"]) == ["anna@werk1.de"]
    assert acme.leads_in(theirs) == ["jonas@werk2.de"]
    assert result["added"] == 1
    assert result["skipped"] == [
        {
            "why": "already in a campaign or list in the workspace",
            "count": 1,
            "people": ["Jonas Braun"],
        }
    ]
    assert result["message"].endswith(
        "Added 1 person from “German sustainability heads”. Skipped 1 already in a campaign or"
        " list in the workspace (Jonas Braun)."
    )


def test_left_out_people_and_rows_without_an_email_are_never_sent_to_instantly(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    a_list(
        person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"),
        person("Lena Vogt", "Werk 2 GmbH"),
        person("Jonas Braun", "Werk 3 GmbH", "jonas@werk3.de"),
    )
    with closing(connect()) as database:
        leave_out(database, email="jonas@werk3.de", now=2.0)

    result, _ = draft(fake_openai, rpc)

    [added] = [r for r in acme.requests if r.path == "/api/v2/leads/add"]
    assert [lead["email"] for lead in added.body["leads"]] == ["anna@werk1.de"]
    assert result["skipped"] == [
        {"why": "left out by the user", "count": 1, "people": ["Jonas Braun"]},
        {"why": "without an email", "count": 1, "people": ["Lena Vogt"]},
    ]


def test_a_list_with_nobody_to_email_makes_no_campaign(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    a_list(person("Lena Vogt", "Werk 2 GmbH"))

    result, step = draft(fake_openai, rpc)

    assert result["error"] == (
        "Nobody kept on “German sustainability heads” has an email to send to, so no campaign"
        " was made. Get their emails first."
    )
    assert step["ok"] is False
    assert acme.requests == []


def test_without_sending_accounts_it_answers_the_workspaces_to_ask_the_rep_and_makes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.add_account("ws-acme", "old@acme-mail.com", status=-1)
    a_list(person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"))

    result, step = draft(fake_openai, rpc, sending_accounts=[])

    assert result["sending_accounts"] == [
        {"email": "priya@acme-mail.com", "status": "active"},
        {"email": "priya@acme-outreach.com", "status": "active"},
        {"email": "old@acme-mail.com", "status": "connection error"},
    ]
    assert result["message"] == (
        "Nothing was made yet: ask the user which sending accounts the campaign sends from, then"
        " call again with sending_accounts."
    )
    assert step["ok"] is True
    assert [(r.method, r.path) for r in acme.requests] == [("GET", "/api/v2/accounts")]


def test_a_sending_account_the_workspace_doesnt_have_is_refused_and_nothing_made(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    a_list(person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"))

    result, _ = draft(fake_openai, rpc, sending_accounts=["PRIYA@acme-mail.com", "raj@acme.com"])

    assert result["error"] == (
        "raj@acme.com isn't a sending account in Acme Outbound; it has: priya@acme-mail.com,"
        " priya@acme-outreach.com. Nothing was made."
    )
    assert [(r.method, r.path) for r in acme.requests] == [("GET", "/api/v2/accounts")]


def test_leads_go_to_instantly_a_thousand_a_call(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    a_list(*(person(f"Anna {n}", f"Werk {n}", f"anna{n}@werk{n}.de") for n in range(1, 1_201)))

    result, _ = draft(fake_openai, rpc)

    calls = [r for r in acme.requests if r.path == "/api/v2/leads/add"]
    assert [len(call.body["leads"]) for call in calls] == [1_000, 200]
    assert calls[1].body["leads"][0]["email"] == "anna1001@werk1001.de"
    assert result["added"] == 1_200


def test_stop_on_reply_is_the_reps_setting_and_never_the_models(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("instantly:\n  stop_on_reply: false\n")
    a_list(person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"))

    result, _ = draft(fake_openai, rpc, stop_on_reply=True, name="Atlas: Germany")

    [made] = [r for r in acme.requests if r.path == "/api/v2/campaigns"]
    assert made.body["stop_on_reply"] is False
    assert made.body["name"] == "Atlas: Germany"
    assert result["stop_on_reply"] is False


def test_the_schedule_and_daily_limit_can_be_asked_for_and_are_stated(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    a_list(person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"))

    result, _ = draft(
        fake_openai,
        rpc,
        sending_accounts=["priya@acme-mail.com", "priya@acme-outreach.com"],
        send_days=["tue", "thu"],
        send_from="08:30",
        send_to="12:00",
    )

    [made] = [r for r in acme.requests if r.path == "/api/v2/campaigns"]
    [schedule] = made.body["campaign_schedule"]["schedules"]
    assert schedule["timing"] == {"from": "08:30", "to": "12:00"}
    assert [day for day, on in schedule["days"].items() if on] == ["2", "4"]
    assert made.body["daily_limit"] == 60
    assert result["sends"] == (
        "Tue, Thu 08:30-12:00 UTC, as the user's timezone isn't known (Instantly's"
        " America/Danmarkshavn)"
    )


def test_a_campaign_instantly_refuses_to_make_leaves_nothing_behind(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    a_list(person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"))
    acme.fail("POST", "/api/v2/campaigns", 400, "body/name must NOT have more than 255 characters")

    result, _ = draft(fake_openai, rpc)

    assert result["error"] == (
        "Instantly answered with an error (400): body/name must NOT have more than 255 characters."
    )
    assert not [r for r in acme.requests if r.path == "/api/v2/leads/add"]


def test_drafting_is_offered_in_chat_only() -> None:
    assert "CreateInstantlyCampaign" in {tool["name"] for tool in definitions("chat")}
    assert "CreateInstantlyCampaign" not in {tool["name"] for tool in definitions("compose")}


def test_the_create_campaign_card_shows_the_resolved_defaults_sequence_and_every_recipient(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    from tests.api.test_ws_approvals import card_of

    a_list(person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"))
    fake_openai.reply(
        ToolCall(
            "CreateInstantlyCampaign",
            {
                "list": LIST,
                "name": "Germany sustainability",
                "sequence": SEQUENCE,
                "sending_accounts": ["priya@acme-mail.com"],
            },
        )
    )
    fake_openai.reply("Ready for your yes.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Create this paused campaign"))
    lines = {line["label"]: line["value"] for line in card["tool_action"]["lines"]}
    assert lines["Daily limit"] == "30"
    assert lines["Stops on a reply"] == "Yes"
    assert "09:00 to 17:00" in lines["Schedule"]
    assert SEQUENCE[0]["body"] in lines["Emails"]
    assert lines["People"] == "anna@werk1.de"
    assert card["yes_word"] == "Allow"
    assert not [request for request in acme.requests if request.method == "POST"]
    # Made paused, it says nothing is sent until the Launch card (.scratch/small-decisions/spec.md).
    assert card["risk"] == SETS_UP_A_CAMPAIGN


def test_adding_people_refused_says_the_campaign_was_made_and_how_far_it_got(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    a_list(person("Anna Weber", "Werk 1 GmbH", "anna@werk1.de"))
    acme.fail("POST", "/api/v2/leads/add", 402, "Lead upload limit reached for your plan")

    result, step = draft(fake_openai, rpc)

    assert result["error"] == (
        "Made “Atlas: Germany sustainability” in Acme Outbound, paused: nothing is sent until"
        " it's launched. Adding people from “German sustainability heads” stopped after 0"
        " people: Instantly says your plan doesn't include this: Lead upload limit reached for"
        " your plan. Check the campaign's leads in Instantly before adding the rest."
    )
    assert result["campaign_id"] == acme.campaign(result["campaign_id"])["id"]
    assert step["ok"] is True
    assert result["uncertain"] is True
