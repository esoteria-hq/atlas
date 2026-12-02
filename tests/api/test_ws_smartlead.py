"""Smartlead, on the Outreach shelf through its API with a key the rep pastes, and switched off
until Smartlead permits apps like Atlas: missing from the Connectors page and its key refused with
nothing sent. Once on, Atlas tests a key by listing the rep's campaigns before keeping it only in
the key file; the key travels as Smartlead's `api_key` query parameter and never reaches a log; a
key Smartlead refuses is refused in its words; mailbox reads come back without their SMTP and IMAP
passwords; starting a campaign, or adding leads to one that is sending, waits on a launch card,
while adding leads to a draft runs at once; deletes, adding mailboxes and warm-up switches are
refused by name with nothing sent."""

import json
import logging
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from atlas import apps
from atlas.store.card_headings import action_words
from tests.api.apollo_chat import run_tool
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_mcp_vendor import VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_rest_vendor import ApiCall, FakeRestVendor

type Json = dict[str, Any]

KEY = "sl-0123456789abcdef0123456789abcdef"
PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="4242")


@pytest.fixture
def smartlead(fake_api_apps: dict[str, FakeRestVendor]) -> FakeRestVendor:
    """Smartlead's API, taking Priya's key."""
    fake = fake_api_apps["smartlead"]
    fake.give_key(KEY, PRIYA)
    return fake


@pytest.fixture
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Smartlead's entry as it will be once Smartlead permits apps like Atlas."""
    switched_on = tuple(
        replace(app, switched_off=None) if app.id == "smartlead" else app for app in apps.APPS
    )
    monkeypatch.setattr(apps, "APPS", switched_on)


def add_key(rpc: Rpc, key: str) -> Json:
    """Paste `key` in Smartlead's drawer and press Connect."""
    return rpc.call("connection.add_key", {"connector": "smartlead", "key": key, "settings": {}})


def tile(rpc: Rpc) -> Json | None:
    """Smartlead's tile as the Connectors list has it; None when it isn't there."""
    connectors = rpc.call("connector.list")["connectors"]
    return next((c for c in connectors if c["id"] == "smartlead"), None)


def files_holding(home: Path, secret: bytes) -> list[Path]:
    return [path for path in home.rglob("*") if path.is_file() and secret in path.read_bytes()]


def test_smartlead_is_switched_off_missing_from_the_page_and_its_key_refused_unsent(
    rpc: Rpc, smartlead: FakeRestVendor
) -> None:
    added = add_key(rpc, KEY)

    assert tile(rpc) is None
    assert added == {
        "connection": None,
        "refused": "Atlas can't connect Smartlead until Smartlead allows apps like Atlas to use"
        " it.",
        "guesses": {},
        "setup": None,
    }
    assert smartlead.requests == []
    assert rpc.call("connection.list")["connections"] == []


def test_once_on_its_tile_is_on_outreach_saying_where_its_key_is(
    rpc: Rpc, switched_on: None
) -> None:
    shown = tile(rpc)

    assert shown is not None
    assert (shown["shelf"], shown["connects_by"], shown["offered"]) == ("outreach", "key", True)
    assert shown["key_help"] == {
        "words": "In Smartlead, open Settings from your profile picture, then API Keys. Generate"
        " a key, copy it and paste it here. Smartlead's API needs its Pro plan or above.",
        "link": "https://app.smartlead.ai",
    }
    assert shown["settings"] == []


def test_a_good_key_connects_after_listing_the_campaigns_with_it_in_the_query_never_in_the_log(
    rpc: Rpc,
    smartlead: FakeRestVendor,
    switched_on: None,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    added = add_key(rpc, f" {KEY} ")

    connection = added["connection"]
    assert added["refused"] is None
    # A key says nothing of whose it is: Smartlead keeps one connection.
    assert (connection["provider"], connection["address"], connection["state"]) == (
        "smartlead",
        "",
        "connected",
    )
    [listing] = smartlead.calls
    assert (listing.method, listing.query) == ("getCampaigns", {})
    [request] = smartlead.requests
    assert request.url.params["api_key"] == KEY
    assert "authorization" not in request.headers
    assert [path.parent.name for path in files_holding(isolated_home, KEY.encode())] == [
        "credentials"
    ]
    # httpx logs each request's address: Smartlead's is there, its key isn't.
    assert "https://server.smartlead.ai/api/v1/campaigns/" in caplog.text
    assert KEY not in caplog.text


def test_a_key_smartlead_refuses_is_refused_in_its_words_kept_nowhere_and_never_logged(
    rpc: Rpc,
    smartlead: FakeRestVendor,
    switched_on: None,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    added = add_key(rpc, "sl-typo-0123456789")

    assert added == {
        "connection": None,
        "refused": "Smartlead didn't accept that key (Invalid API Key). Check you copied all of"
        " it, then try again.",
        "guesses": {},
        "setup": None,
    }
    assert tile(rpc) is not None and tile(rpc)["connections"] == []  # pyright: ignore[reportOptionalSubscript] - the assert checks the tile is there first
    assert not files_holding(isolated_home, b"sl-typo-0123456789")
    assert "https://server.smartlead.ai/api/v1/campaigns/" in caplog.text
    assert "sl-typo-0123456789" not in caplog.text


@pytest.fixture
def connected(rpc: Rpc, smartlead: FakeRestVendor, switched_on: None) -> FakeRestVendor:
    """Priya's Smartlead, switched on and connected with her key; its requests start empty
    after."""
    assert add_key(rpc, KEY)["refused"] is None
    smartlead.requests.clear()
    smartlead.calls.clear()
    return smartlead


def call(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    """What RunAppAction gave back to the model when it called `action` of Smartlead."""
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "smartlead", "action": action, "arguments": arguments},
    )
    return result


def mailbox(mailbox_id: int, address: str) -> Json:
    """A mailbox as Smartlead's mailbox reads answer it: its SMTP and IMAP logins with their
    passwords, and an OAuth mailbox's tokens."""
    return {
        "id": mailbox_id,
        "from_email": address,
        "username": address,
        "password": "smtp-password-of-" + address,
        "smtp_host": "smtp.gmail.com",
        "imap_username": address,
        "imap_password": "imap-password-of-" + address,
        "message_per_day": 50,
        "warmup_details": {"status": "ACTIVE", "warmup_reputation": 95},
        "oauth": {"token": {"access_token": "ya29.token", "refresh_token": "1//refresh"}},
    }


def test_a_mailbox_read_comes_back_without_its_smtp_and_imap_passwords_or_tokens(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeRestVendor
) -> None:
    connected.answer("getEmailAccount", mailbox(123, "priya@acme.com"))
    connected.answer(
        "getEmailAccounts", [mailbox(123, "priya@acme.com"), mailbox(124, "p@acme.io")]
    )

    one = call(fake_openai, rpc, "getEmailAccount", {"email_account_id": 123})
    every = call(fake_openai, rpc, "getEmailAccounts", {"limit": 10})

    assert one["message"] == "Called getEmailAccount in Smartlead (Your Smartlead account)."
    assert one["response"] == {
        "id": 123,
        "from_email": "priya@acme.com",
        "username": "priya@acme.com",
        "smtp_host": "smtp.gmail.com",
        "imap_username": "priya@acme.com",
        "message_per_day": 50,
        "warmup_details": {"status": "ACTIVE", "warmup_reputation": 95},
        "oauth": {},
    }
    assert [m["from_email"] for m in every["response"]["items"]] == ["priya@acme.com", "p@acme.io"]
    sent = json.dumps(fake_openai.requests)
    assert "password-of-" not in sent
    assert "ya29.token" not in sent and "1//refresh" not in sent
    assert [c.path for c in connected.called("getEmailAccount")] == [{"email_account_id": "123"}]


def proposed(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    """The card a chat run proposes when the model calls `action` of Smartlead with
    `arguments`."""
    called = {"app": "smartlead", "action": action, "arguments": arguments}
    fake_openai.reply(ToolCall("RunAppAction", called, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return card_of(rpc.submit(session_id, f"Run {action_words(action)} in Smartlead"))


def test_starting_a_campaign_waits_on_a_launch_card_whose_approve_sends_its_start_once(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeRestVendor
) -> None:
    connected.answer("startCampaign", {"ok": True})
    connected.answer("getCampaign", {"id": 3021, "name": "Q4 founders", "status": "DRAFTED"})

    card = proposed(fake_openai, rpc, "startCampaign", {"campaign_id": 3021})
    nothing_yet = list(connected.calls)
    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert (card["kind"], card["summary"]) == ("app.launch", "Run start campaign in Smartlead")
    assert card["app_launch"] == {
        "app": "Smartlead",
        "action": "startCampaign",
        "called": "campaign",
        # Its name, looked up once when the card was proposed; the call keeps its id.
        "campaign": "Q4 founders",
        "people": None,
        "runs_on": [],
        "outcome": None,
    }
    assert [each.method for each in nothing_yet] == ["getCampaign"]
    assert connected.calls[-1] == ApiCall(
        "startCampaign", {"campaign_id": "3021"}, {}, {"status": "START"}
    )
    assert updates[-1]["status"] == "sent"


def test_a_campaign_whose_name_cant_be_looked_up_reads_by_its_id(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeRestVendor
) -> None:
    connected.fail("getCampaign", 500)

    card = proposed(fake_openai, rpc, "startCampaign", {"campaign_id": 3021})

    assert card["app_launch"]["campaign"] == "3021"


def test_pausing_a_campaign_runs_at_once_and_sends_only_its_own_status(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeRestVendor
) -> None:
    paused = call(fake_openai, rpc, "pauseCampaign", {"campaign_id": 3021})
    turned = call(fake_openai, rpc, "pauseCampaign", {"campaign_id": 3021, "status": "START"})

    assert paused["message"] == "Done: pauseCampaign in Smartlead (Your Smartlead account)."
    assert turned == {
        "error": "Smartlead's pauseCampaign wasn't sent: pauseCampaign has no parameter status."
    }
    assert connected.calls == [
        ApiCall("pauseCampaign", {"campaign_id": "3021"}, {}, {"status": "PAUSED"})
    ]


TWO_LEADS = {
    "campaign_id": 3021,
    "lead_list": [{"email": "anna@werk1.de"}, {"email": "ben@werk1.de", "first_name": "Ben"}],
}


@pytest.mark.parametrize(
    ("action", "arguments", "people"),
    [
        ("addLeadsToCampaign", TWO_LEADS, 2),
        ("resumeLead", {"campaign_id": 3021, "lead_id": 77}, 1),
        ("resumePausedLead", {"campaign_id": 3021, "email_lead_map_id": 5}, 1),
        ("pushLeadToSubsequence", {"sub_sequence_id": 3021, "email_lead_map_id": 5}, 1),
    ],
)
@pytest.mark.parametrize("status", ["ACTIVE", "COMPLETED"])
def test_adding_people_to_a_campaign_that_is_sending_waits_on_a_launch_card_counting_them(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    connected: FakeRestVendor,
    action: str,
    arguments: Json,
    people: int,
    status: str,
) -> None:
    connected.answer("getCampaign", {"id": 3021, "name": "Q4 founders", "status": status})

    card = proposed(fake_openai, rpc, action, arguments)

    assert card["kind"] == "app.launch"
    assert card["summary"] == f"Run {action_words(action)} in Smartlead for {people} " + (
        "person" if people == 1 else "people"
    )
    # The campaign by its name; a subsequence, which the campaign's read doesn't name, by its id.
    named = "3021" if action == "pushLeadToSubsequence" else "Q4 founders"
    assert (card["app_launch"]["campaign"], card["app_launch"]["people"]) == (named, people)
    # Only the campaign was read, once: its status and its name.
    assert connected.calls == [ApiCall("getCampaign", {"campaign_id": "3021"}, {}, {})]


@pytest.mark.parametrize("status", ["DRAFTED", "PAUSED"])
def test_adding_leads_to_a_campaign_that_isnt_sending_runs_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeRestVendor, status: str
) -> None:
    connected.answer("getCampaign", {"id": 3021, "status": status})
    connected.answer("addLeadsToCampaign", {"success": True, "added_count": 2})

    added = call(fake_openai, rpc, "addLeadsToCampaign", TWO_LEADS)

    assert added["message"] == "Done: addLeadsToCampaign in Smartlead (Your Smartlead account)."
    assert added["response"] == {"success": True, "added_count": 2}
    assert [c.body for c in connected.called("addLeadsToCampaign")] == [
        {"lead_list": TWO_LEADS["lead_list"]}
    ]
    assert rpc.call("approval.list")["cards"] == []


def test_adding_leads_when_smartlead_wont_say_the_campaigns_status_waits_on_a_launch_card(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeRestVendor
) -> None:
    connected.fail("getCampaign", 500, said="Something went wrong")

    card = proposed(fake_openai, rpc, "addLeadsToCampaign", TWO_LEADS)

    assert (card["kind"], card["app_launch"]["people"]) == ("app.launch", 2)
    assert connected.called("addLeadsToCampaign") == []


def test_deletes_adding_mailboxes_warm_up_switches_and_orders_are_refused_by_name_unsent(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeRestVendor
) -> None:
    never = ("deleteCampaign", "addSmtpEmailAccount", "updateWarmupSettings", "suspendEmailAccount")

    refused = [call(fake_openai, rpc, action, {"campaign_id": 3021}) for action in never]
    ordered = call(fake_openai, rpc, "placeSmartSendersOrder", {"domains": ["acme-mail.com"]})

    assert refused == [
        {
            "error": f"Atlas never runs Smartlead's {action}. Tell the user they can do it in"
            " Smartlead themselves."
        }
        for action in never
    ]
    assert ordered["error"].startswith("Atlas never runs excluded destructive, purchasing,")
    assert connected.requests == []


def search(fake_openai: FakeOpenAI, rpc: Rpc, query: str) -> dict[str, str]:
    """How each action SearchAppActions offers for `query` in Smartlead runs, by its id."""
    result, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"query": query, "app": "smartlead"})
    return {found["action"]: found["runs"] for found in result["actions"]}


def test_search_offers_warm_up_reads_and_campaign_starts_on_a_card_never_its_switches_or_deletes(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: FakeRestVendor
) -> None:
    warm_up = search(fake_openai, rpc, "mailbox warm-up")
    starting = search(fake_openai, rpc, "start the campaign")
    deleting = search(fake_openai, rpc, "delete the campaign")

    assert warm_up["getWarmupStats"] == "at once"
    assert not {"updateWarmupSettings", "sendWarmupUnblockOtp", "suspendEmailAccount"} & set(
        warm_up
    )
    assert starting["startCampaign"] == (
        "sending or launching waits for the user's exact review-card click"
    )
    assert "deleteCampaign" not in deleting
    assert connected.requests == []


def test_a_call_carries_the_key_in_its_query_and_leaves_it_out_of_the_log(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    connected: FakeRestVendor,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    connected.answer("getCampaignLeads", [{"id": 77, "email": "anna@werk1.de"}])

    result = call(fake_openai, rpc, "getCampaignLeads", {"campaign_id": 3021, "limit": 5})

    assert result["response"] == {"items": [{"id": 77, "email": "anna@werk1.de"}]}
    [request] = connected.requests
    assert request.url.params.multi_items() == [("limit", "5"), ("api_key", KEY)]
    assert "https://server.smartlead.ai/api/v1/campaigns/3021/leads?limit=5" in caplog.text
    assert KEY not in caplog.text
    assert KEY not in json.dumps(fake_openai.requests)
