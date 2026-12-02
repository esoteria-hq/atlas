"""The rest of Instantly from chat: SearchInstantlyMethods finds a method in the catalogue built
from Instantly's published API description, and RunInstantlyMethod runs a read at once. Of the
changes, only editing and pausing a campaign Atlas made, and adding leads to one while it isn't
sending, run at once (launching one and adding leads while it sends are cards:
test_ws_instantly_launch.py); any change to a campaign Atlas didn't make is refused. Some things
Atlas never does: deleting, API keys, sending accounts' settings and warm-up."""

from contextlib import closing
from typing import Any

import pytest

from atlas.store.db import connect
from atlas.store.left_out import leave_out
from atlas.tools.registry import definitions
from tests.api.apollo_chat import run_tool
from tests.api.instantly_chat import ACME_KEY, atlas_campaign, connect_instantly
from tests.api.rpc import Rpc
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


@pytest.fixture(autouse=True)
def acme(fake_instantly: FakeInstantly, rpc: Rpc) -> FakeInstantly:
    """Priya's Instantly workspace, Acme Outbound, connected."""
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    connect_instantly(rpc, fake_instantly)
    return fake_instantly


def search(fake_openai: FakeOpenAI, rpc: Rpc, query: str) -> list[str]:
    result, _ = run_tool(fake_openai, rpc, "SearchInstantlyMethods", {"query": query})
    return [method["id"] for method in result["methods"]]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("daily campaign analytics", "getDailyCampaignAnalytics"),
        ("sending accounts", "listAccount"),
        ("leads in a campaign", "listLeads"),
        ("count unread emails", "countUnreadEmails"),
        ("block list", "listBlockListEntry"),
        ("subsequences", "listCampaignSubsequence"),
    ],
)
def test_search_finds_the_method_for_what_the_rep_wants(
    fake_openai: FakeOpenAI, rpc: Rpc, query: str, expected: str
) -> None:
    assert expected in search(fake_openai, rpc, query)[:3]


def test_a_found_method_says_how_to_call_it_and_whether_it_runs(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result, _ = run_tool(fake_openai, rpc, "SearchInstantlyMethods", {"query": "list leads"})

    method = next(m for m in result["methods"] if m["id"] == "listLeads")
    assert method["http_method"] == "POST"
    assert method["runs_at_once"] is True
    assert "campaign" in method["body"]
    pause = run_tool(fake_openai, rpc, "SearchInstantlyMethods", {"query": "pause campaign"})[0]
    assert next(m for m in pause["methods"] if m["id"] == "pauseCampaign")["runs_at_once"] is False


def test_deleting_keys_warm_up_and_sending_account_changes_are_never_offered(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    found = search(
        fake_openai, rpc, "delete campaign lead api key enable disable warmup patch account"
    )

    assert found
    refused = {"deleteCampaign", "deleteLead", "createAPIKey", "listAPIKey", "patchAccount"}
    assert not refused & set(found)
    assert not [m for m in found if "Warmup" in m and not m.startswith("get")]


def test_a_read_runs_at_once_and_its_answer_comes_back(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    daily = [{"date": "2026-10-08", "sent": 40, "replies": 2}]
    acme.answer("GET", "/api/v2/campaigns/analytics/daily", daily)

    result, step = run_tool(
        fake_openai,
        rpc,
        "RunInstantlyMethod",
        {
            "method": "getDailyCampaignAnalytics",
            "parameters": {"campaign_id": "0199a1b2-0000-7000-8000-000000000000"},
        },
    )

    assert result["response"] == {"items": daily}
    [asked] = acme.requests
    assert (asked.method, asked.path, asked.key) == (
        "GET",
        "/api/v2/campaigns/analytics/daily",
        ACME_KEY,
    )
    assert asked.params == {"campaign_id": "0199a1b2-0000-7000-8000-000000000000"}
    assert step["ok"] is True


def test_a_read_sent_as_a_post_runs_at_once_with_its_body(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    acme.answer("POST", "/api/v2/leads/list", {"items": [{"email": "anna@werk1.de"}]})

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunInstantlyMethod",
        {"method": "listLeads", "body": {"campaign": "c-1", "limit": 10}},
    )

    assert result["response"] == {"items": [{"email": "anna@werk1.de"}]}
    [asked] = acme.requests
    assert (asked.method, asked.body) == ("POST", {"campaign": "c-1", "limit": 10})


def test_a_change_to_anything_but_atlass_campaigns_is_refused_and_nothing_reaches_instantly(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    result, step = run_tool(
        fake_openai,
        rpc,
        "RunInstantlyMethod",
        {"method": "patchLead", "parameters": {"id": "0199a1b2-0000-7000-8000-000000000000"}},
    )

    assert result["error"] == (
        "Atlas changes Instantly only to edit, pause or launch a campaign it made, or add leads"
        " to one: patchLead would change something else. The user can do it in Instantly."
    )
    assert step["ok"] is False
    assert acme.requests == []


@pytest.mark.parametrize(
    ("method", "refusal"),
    [
        ("deleteCampaign", "Atlas never deletes anything in Instantly."),
        ("createAPIKey", "Atlas never reads or makes Instantly's API keys."),
        ("enableWarmupForAccounts", "Atlas never changes sending accounts or their warm-up."),
        ("patchAccount", "Atlas never changes sending accounts or their warm-up."),
    ],
)
def test_deleting_keys_and_sending_accounts_are_refused_by_name(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, method: str, refusal: str
) -> None:
    result, _ = run_tool(fake_openai, rpc, "RunInstantlyMethod", {"method": method})

    assert result["error"].startswith(refusal)
    assert acme.requests == []


def test_a_method_not_in_the_catalogue_points_at_search(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result, _ = run_tool(fake_openai, rpc, "RunInstantlyMethod", {"method": "sendEverything"})

    assert result["error"] == "No method 'sendEverything'. Find it with SearchInstantlyMethods."


def test_chat_and_compose_both_read_instantly_and_only_chat_searches_and_calls_its_api() -> None:
    reads = {"ListInstantlyCampaigns", "ListInstantlyReplies"}
    api = {"SearchInstantlyMethods", "RunInstantlyMethod"}
    chat = {tool["name"] for tool in definitions("chat")}
    compose = {tool["name"] for tool in definitions("compose")}
    assert reads | api <= chat
    assert reads <= compose
    assert not api & compose


def call(fake_openai: FakeOpenAI, rpc: Rpc, method: str, **arguments: Any) -> tuple[Json, Json]:
    return run_tool(fake_openai, rpc, "RunInstantlyMethod", {"method": method, **arguments})


def test_editing_a_paused_campaign_runs_once_after_apply(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)

    result, step = call(
        fake_openai,
        rpc,
        "patchCampaign",
        parameters={"id": campaign},
        body={"daily_limit": 40, "email_list": ["priya@acme-mail.com"]},
    )

    read, accounts, reread, reaccounts, edit = acme.requests
    assert reread.path == read.path and reaccounts.path == accounts.path
    assert (read.method, read.path) == ("GET", f"/api/v2/campaigns/{campaign}")
    assert (accounts.method, accounts.path) == ("GET", "/api/v2/accounts")
    assert (edit.method, edit.path) == ("PATCH", f"/api/v2/campaigns/{campaign}")
    assert edit.body == {"daily_limit": 40, "email_list": ["priya@acme-mail.com"]}
    assert acme.campaign(campaign)["daily_limit"] == 40
    assert acme.campaign(campaign)["status"] == 0
    assert step["ok"] is True
    assert result["message"] == "Called patchCampaign in Acme Outbound."


def test_pausing_a_campaign_atlas_made_runs_at_once_even_once_the_rep_launched_it(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.set_status(campaign, 1)

    _, step = call(fake_openai, rpc, "pauseCampaign", parameters={"id": campaign})

    assert [(r.method, r.path) for r in acme.requests] == [
        ("POST", f"/api/v2/campaigns/{campaign}/pause")
    ]
    assert acme.campaign(campaign)["status"] == 2
    assert step["ok"] is True


def test_adding_leads_to_a_campaign_atlas_made_skips_the_workspace_and_left_out_people(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    with closing(connect()) as database:
        leave_out(database, email="raj@werk9.de", now=2.0)

    result, step = call(
        fake_openai,
        rpc,
        "bulkAddLeads",
        body={
            "campaign_id": campaign,
            "leads": [{"email": "lena@werk2.de", "first_name": "Lena"}, {"email": "Raj@werk9.de"}],
        },
    )

    read, reread, added = acme.requests
    assert reread.path == read.path
    assert (read.method, read.path) == ("GET", f"/api/v2/campaigns/{campaign}")
    assert added.body == {
        "campaign_id": campaign,
        "leads": [{"email": "lena@werk2.de", "first_name": "Lena"}],
        "skip_if_in_workspace": True,
    }
    assert acme.leads_in(campaign) == ["anna@werk1.de", "lena@werk2.de"]
    assert result["left_out"] == ["Raj@werk9.de"]
    assert result["message"] == (
        "Called bulkAddLeads in Acme Outbound. Didn't add 1 lead the user left out: Raj@werk9.de."
    )
    assert step["ok"] is True


@pytest.mark.parametrize(
    ("method", "parameters", "body"),
    [
        ("patchCampaign", {"id": "{theirs}"}, {"daily_limit": 500}),
        ("pauseCampaign", {"id": "{theirs}"}, None),
        ("activateCampaign", {"id": "{theirs}"}, None),
        ("bulkAddLeads", {}, {"campaign_id": "{theirs}", "leads": [{"email": "a@b.de"}]}),
    ],
)
def test_a_change_to_a_campaign_atlas_didnt_make_is_refused(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    acme: FakeInstantly,
    method: str,
    parameters: Json,
    body: Json | None,
) -> None:
    theirs = acme.add_campaign("ws-acme", "Raj's DACH push", status=2)
    acme.requests.clear()
    filled = {name: value.format(theirs=theirs) for name, value in parameters.items()}
    if body is not None and "campaign_id" in body:
        body = body | {"campaign_id": theirs}

    result, step = call(fake_openai, rpc, method, parameters=filled, body=body or {})

    assert result["error"] == (
        f"{theirs} isn't a campaign Atlas made in Acme Outbound, and Atlas never changes a"
        " campaign it didn't make. The user can do it in Instantly."
    )
    assert step["ok"] is False
    assert acme.requests == []
    assert acme.campaign(theirs)["status"] == 2


def test_editing_once_the_campaign_is_sending_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.set_status(campaign, 1)

    edit, _ = call(
        fake_openai, rpc, "patchCampaign", parameters={"id": campaign}, body={"daily_limit": 9}
    )

    assert edit["error"] == (
        "Atlas: Germany is active: Atlas edits its campaigns only while they aren't sending."
        " Pause it first."
    )
    assert [(r.method, r.path) for r in acme.requests] == [
        ("GET", f"/api/v2/campaigns/{campaign}"),
    ]
    assert acme.campaign(campaign)["daily_limit"] == 30


@pytest.mark.parametrize(
    ("body", "refusal"),
    [
        (
            {"stop_on_reply": False},
            "Atlas's campaigns stop a person's follow-ups when they reply; that is the user's"
            " setting, not changed here.",
        ),
        ({"status": 1}, "patchCampaign doesn't take status."),
        ({"name": "DACH push"}, "Atlas's campaigns keep their name starting “Atlas: ”."),
        (
            {"email_list": ["raj@acme.com"]},
            "raj@acme.com isn't a sending account in Acme Outbound.",
        ),
    ],
)
def test_an_edit_keeps_what_makes_the_campaign_atlass(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, body: Json, refusal: str
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)

    result, _ = call(fake_openai, rpc, "patchCampaign", parameters={"id": campaign}, body=body)

    assert result["error"] == refusal
    assert not [r for r in acme.requests if r.method == "PATCH"]


@pytest.mark.parametrize(
    ("given", "refusal"),
    [
        (
            {"skip_if_in_workspace": False},
            "Atlas always skips leads already in the workspace, so a buyer never hears from two"
            " campaigns: leave skip_if_in_workspace out.",
        ),
        (
            {"verify_leads_on_import": True},
            "Verifying emails on import spends Instantly credits, which needs the user's yes"
            " and isn't offered: leave verify_leads_on_import out.",
        ),
    ],
)
def test_adding_leads_never_turns_off_skipping_the_workspace_or_spends_credits(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, given: Json, refusal: str
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)

    result, _ = call(
        fake_openai,
        rpc,
        "bulkAddLeads",
        body={"campaign_id": campaign, "leads": [{"email": "lena@werk2.de"}], **given},
    )

    assert result["error"] == refusal
    assert acme.requests == []


VERIFYING = (
    "Verifying emails on import spends Instantly credits, which needs the user's yes and isn't"
    " offered: leave verify_leads_on_import out."
)


@pytest.mark.parametrize(
    "leads_and_more",
    [
        {"leads": [{"email": "lena@werk2.de"}], "verify_leads_on_import": "true"},
        {"leads": [{"email": "lena@werk2.de"}], "verify_leads_on_import": 1},
        {"leads": [{"email": "lena@werk2.de", "verify_leads_on_import": True}]},
    ],
)
def test_verifying_emails_on_import_is_refused_however_it_is_asked(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, leads_and_more: Json
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)

    result, _ = call(
        fake_openai, rpc, "bulkAddLeads", body={"campaign_id": campaign, **leads_and_more}
    )

    assert result["error"] == VERIFYING
    assert acme.requests == []


def test_making_a_campaign_goes_through_drafting(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    result, _ = call(fake_openai, rpc, "createCampaign", body={"name": "Atlas: New"})

    assert result["error"] == (
        "Make a campaign with CreateInstantlyCampaign, which puts a prospect list into it."
    )
    assert acme.requests == []


def test_search_says_when_a_change_runs_at_once(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result, _ = run_tool(fake_openai, rpc, "SearchInstantlyMethods", {"query": "pause campaign"})

    pause = next(m for m in result["methods"] if m["id"] == "pauseCampaign")
    assert pause["runs_at_once"] is False
    assert pause["apply_when"] == "the campaign is one Atlas made"
