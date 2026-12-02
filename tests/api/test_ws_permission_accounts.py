"""Account permissions follow Slack's destination and filter every account in a search."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.slack_cards import ESOTERIA, SAM, TEAM, VIVEK
from tests.api.slack_chat import connect_slack
from tests.fakes.fake_brex import FakeBrex
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_ramp import FakeRamp
from tests.fakes.fake_rest_vendor import FakeRestVendor
from tests.fakes.fake_slack import FakeSlack, SlackWorkspace
from tests.fakes.slack_content import SlackChannel, SlackPost

type Json = dict[str, Any]

SECOND = SlackWorkspace("T0SECOND", "Second workspace", "second")
CHANNEL = "C0SECOND"
LINK = f"https://second.slack.com/archives/{CHANNEL}/p1791554400000100"


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json) -> tuple[Json, list[Json]]:
    fake_openai.reply(ToolCall(tool, arguments, call_id="account-call"))
    fake_openai.reply("Done.")
    events = rpc.submit(rpc.call("session.create")["session_id"], "Perform this requested action")
    output = next(
        item["output"]
        for request in reversed(fake_openai.requests)
        for item in conversation(request)
        if item.get("call_id") == "account-call" and item["type"] == "function_call_output"
    )
    return json.loads(output), events


def _slack_accounts(rpc: Rpc, browser: TestClient, fake_slack: FakeSlack) -> tuple[str, str]:
    connect_slack(rpc, browser, fake_slack, ESOTERIA, VIVEK)
    fake_slack.content(ESOTERIA).add(*TEAM)
    connect_slack(rpc, browser, fake_slack, SECOND, VIVEK)
    fake_slack.content(SECOND).add(
        SAM,
        SlackChannel(CHANNEL, "second-deals", members=(VIVEK.member_id, SAM.member_id)),
        SlackPost(CHANNEL, SAM.member_id, "1791554400.000100", "Hello"),
    )
    connections = rpc.call("connection.list")["connections"]
    first = next(c["id"] for c in connections if c["workspace"]["name"] == ESOTERIA.name)
    second = next(c["id"] for c in connections if c["workspace"]["name"] == SECOND.name)
    return first, second


@pytest.mark.parametrize(
    "destination",
    [
        {"link": LINK},
        {"channel": CHANNEL},
        {"channel": CHANNEL, "workspace": "second.slack.com"},
        {"channel": CHANNEL, "workspace": "second"},
        {"channel": CHANNEL, "workspace": "Second workspace"},
    ],
)
def test_slack_off_applies_to_the_workspace_the_message_goes_to(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, fake_openai: FakeOpenAI, destination: Json
) -> None:
    first, second = _slack_accounts(rpc, browser, fake_slack)
    rpc.call(
        "permission_levels.set",
        {"connection_id": first, "action": "slack_send", "level": "always_allow"},
    )
    rpc.call(
        "permission_levels.set", {"connection_id": second, "action": "slack_send", "enabled": False}
    )

    output, events = _chat(
        fake_openai, rpc, "slack_send", {**destination, "text": "Hi", "send_now": True}
    )

    assert "switched" in output["error"]
    assert not any(e["type"] == "approval.request" for e in events)
    assert not any(r.url.path == "/api/chat.postMessage" for r in fake_slack.requests)


def test_slack_destination_needs_approval_overrides_first_accounts_always_allow(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, fake_openai: FakeOpenAI
) -> None:
    first, second = _slack_accounts(rpc, browser, fake_slack)
    for connection, level in [(first, "always_allow"), (second, "needs_approval")]:
        rpc.call(
            "permission_levels.set",
            {"connection_id": connection, "action": "slack_send", "level": level},
        )

    _, events = _chat(
        fake_openai, rpc, "slack_send", {"link": LINK, "text": "Hi", "send_now": True}
    )

    cards = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert len(cards) == 1
    assert cards[0]["kind"] == "slack.send"
    assert cards[0]["status"] == "pending"
    assert not any(r.url.path == "/api/chat.postMessage" for r in fake_slack.requests)


@pytest.mark.parametrize("disabled", [0, 1])
@pytest.mark.parametrize("tool", ["SearchEmailThreads", "ListCalendarEvents"])
def test_search_reads_only_accounts_where_the_action_is_on(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    disabled: int,
    tool: str,
) -> None:
    addresses = ["first@example.com", "second@example.com"]
    connections = [connect_google(rpc, browser, fake_google, address) for address in addresses]
    rpc.call(
        "permission_levels.set",
        {"connection_id": connections[disabled], "action": tool, "enabled": False},
    )
    reads = fake_google.searches if tool == "SearchEmailThreads" else fake_google.calendar_reads
    before = [len(reads(address)) for address in addresses]

    arguments = {"words": "contract"} if tool == "SearchEmailThreads" else {}
    output, _ = _chat(fake_openai, rpc, tool, arguments)

    assert "error" not in output
    after = [len(reads(address)) for address in addresses]
    assert after[disabled] == before[disabled]
    assert after[1 - disabled] > before[1 - disabled]


def test_crm_permission_uses_the_records_linked_account(
    rpc: Rpc, fake_hubspot: FakeHubSpot, fake_openai: FakeOpenAI
) -> None:
    from atlas.crm_account import CrmAccount
    from atlas.store.connections import save_connection
    from atlas.store.db import connect
    from tests.crm_week.hubspot import MAYAS_RECORDS
    from tests.tools import crm_cards

    with connect() as database:
        save_connection(
            database,
            provider="hubspot",
            address="other@example.com",
            name="Other",
            scopes=(),
            now=1,
            key="other",
            crm=CrmAccount("other", "other.example", "", "other"),
        )
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    selected = crm_cards.seed_pages(fake_hubspot)
    rpc.call(
        "permission_levels.set",
        {"connection_id": selected, "action": "EditCrmRecord", "enabled": False},
    )

    output, events = _chat(
        fake_openai,
        rpc,
        "EditCrmRecord",
        {"record": crm_cards.PILOT, "changes": {"amount": "25000"}},
    )

    assert "switched" in output["error"]
    assert not any(e["type"] == "approval.request" for e in events)


def test_finance_permission_uses_the_requested_app(
    rpc: Rpc, browser: TestClient, fake_ramp: FakeRamp, fake_brex: FakeBrex, fake_openai: FakeOpenAI
) -> None:
    from tests.api.finance_chat import connect as connect_finance
    from tests.api.finance_chat import switch_finance
    from tests.api.test_ws_finance_cards import DINNER, MEMO, PRIYA

    switch_finance(ramp=True, brex=True)
    connect_finance(rpc, browser, fake_ramp, PRIYA)
    connect_finance(rpc, browser, fake_brex, PRIYA)
    fake_brex.answer("get_expense_by_id", DINNER)
    selected = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "brex"
    )
    rpc.call(
        "permission_levels.set",
        {"connection_id": selected, "action": "ProposeFinanceChange", "enabled": False},
    )

    output, events = _chat(
        fake_openai,
        rpc,
        "ProposeFinanceChange",
        {"app": "Brex", "action": "memo_set", "arguments": MEMO},
    )

    assert "switched" in output["error"]
    assert not any(e["type"] == "approval.request" for e in events)


def test_instantly_permission_recognizes_the_workspaces_name(
    rpc: Rpc, fake_instantly: FakeInstantly, fake_openai: FakeOpenAI
) -> None:
    from tests.api.instantly_chat import ACME_KEY, connect_instantly

    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    connect_instantly(rpc, fake_instantly)
    selected = next(
        c for c in rpc.call("connection.list")["connections"] if c["provider"] == "instantly"
    )
    rpc.call(
        "permission_levels.set",
        {"connection_id": selected["id"], "action": "ListInstantlyCampaigns", "enabled": False},
    )

    output, _ = _chat(fake_openai, rpc, "ListInstantlyCampaigns", {"workspace": selected["name"]})

    assert "switched" in output["error"]
    assert not fake_instantly.requests


# A call's account is found once, before it runs (`call_targets`): the level that applies, the
# account its card names (Auto Review's account line) and the account it acts through are one.


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def _levels(rpc: Rpc, action: str, *levels: tuple[str, str]) -> None:
    for connection, level in levels:
        rpc.call(
            "permission_levels.set",
            {"connection_id": connection, "action": action, "level": level},
        )


def test_a_slack_message_waits_in_the_workspace_whose_level_holds_it_found_once(
    rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, fake_openai: FakeOpenAI
) -> None:
    first, second = _slack_accounts(rpc, browser, fake_slack)
    _levels(rpc, "SendSlackMessage", (first, "always_allow"), (second, "needs_approval"))
    fake_slack.requests.clear()

    _, events = _chat(
        fake_openai,
        rpc,
        "SendSlackMessage",
        {"channel": "second-deals", "body": "Hi", "send_now": True},
    )

    [card] = _cards(events)
    assert (card["status"], card["slack"]["workspace_address"]) == ("pending", "second.slack.com")
    # The channel is looked for once in each workspace, never again as the card is made.
    looked = [r.team_id for r in fake_slack.requests if r.url.path == "/api/conversations.list"]
    assert sorted(looked) == sorted([ESOTERIA.team_id, SECOND.team_id])
    assert not any(r.url.path == "/api/chat.postMessage" for r in fake_slack.requests)


@pytest.mark.parametrize("held_in", ["second", "first"])
def test_a_slack_reaction_is_reviewed_and_held_in_the_workspace_its_message_is_in(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    held_in: str,
) -> None:
    from tests.fakes.reviewer import proposed, reviewed

    first, second = _slack_accounts(rpc, browser, fake_slack)
    # Needs approval on one workspace; the other is left to Auto Review.
    _levels(
        rpc, "ReactToSlackMessage", (second if held_in == "second" else first, "needs_approval")
    )

    _, events = _chat(fake_openai, rpc, "ReactToSlackMessage", {"link": LINK, "emoji": "eyes"})

    on = fake_slack.content(SECOND).reactions.get((CHANNEL, "1791554400.000100"), [])
    if held_in == "second":
        [card] = _cards(events)
        assert (card["status"], card["account"]) == ("pending", SECOND.name)
        assert reviewed(fake_openai) == [] and on == []
    else:
        [asked] = reviewed(fake_openai)
        assert proposed(asked)["account"] == SECOND.name
        assert on == [("eyes", VIVEK.member_id)]


def test_an_app_change_named_with_padding_is_held_and_runs_in_the_connection_it_names(
    rpc: Rpc,
    browser: TestClient,
    fake_api_apps: dict[str, FakeRestVendor],
    fake_openai: FakeOpenAI,
) -> None:
    from tests.api.test_ws_api_apps import PRIYA, connect
    from tests.fakes.fake_mcp_vendor import VendorUser
    from tests.fakes.reviewer import proposed, reviewed

    copper = fake_api_apps["copper"]
    connect(rpc, browser, copper, PRIYA)
    connect(rpc, browser, copper, VendorUser("sam@acme.com", name="Sam Lee", team="7002"))
    copper.answer("updateOpportunity", lambda call: {"id": 42, **call.body})
    ids = {c["address"]: c["id"] for c in rpc.call("connection.list")["connections"]}
    priya, sam = ids["priya@acme.com"], ids["sam@acme.com"]
    move = {
        "app": " copper ",
        "action": "updateOpportunity",
        "connection": sam,
        "arguments": {"id": 42, "pipeline_stage_id": 987790},
    }

    _levels(rpc, "updateOpportunity", (priya, "always_allow"), (sam, "needs_approval"))
    _, held = _chat(fake_openai, rpc, "RunAppAction", move)
    _levels(rpc, "updateOpportunity", (priya, "needs_approval"), (sam, "auto_review"))
    _chat(fake_openai, rpc, "RunAppAction", move)

    [card] = _cards(held)
    assert (card["kind"], card["status"], card["account"]) == (
        "tool.action",
        "pending",
        "sam@acme.com",
    )
    [asked] = reviewed(fake_openai)
    assert proposed(asked)["account"] == "sam@acme.com"
    moved = [r for r in copper.requests if r.method == "PUT"]
    assert [copper.signed_in_as(r) for r in moved] == ["sam@acme.com"]


@pytest.mark.parametrize("padded", [" {sam} ", "{sam}\n"])
def test_an_app_change_naming_its_connection_with_padding_is_held_by_that_connections_level(
    rpc: Rpc,
    browser: TestClient,
    fake_api_apps: dict[str, FakeRestVendor],
    fake_openai: FakeOpenAI,
    padded: str,
) -> None:
    from tests.api.test_ws_api_apps import PRIYA, connect
    from tests.fakes.fake_mcp_vendor import VendorUser

    copper = fake_api_apps["copper"]
    connect(rpc, browser, copper, PRIYA)
    connect(rpc, browser, copper, VendorUser("sam@acme.com", name="Sam Lee", team="7002"))
    copper.answer("updateOpportunity", lambda call: {"id": 42, **call.body})
    ids = {c["address"]: c["id"] for c in rpc.call("connection.list")["connections"]}
    priya, sam = ids["priya@acme.com"], ids["sam@acme.com"]
    _levels(rpc, "updateOpportunity", (priya, "always_allow"), (sam, "needs_approval"))

    _, events = _chat(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "copper",
            "action": "updateOpportunity",
            "connection": padded.format(sam=sam),
            "arguments": {"id": 42, "pipeline_stage_id": 987790},
        },
    )

    [card] = _cards(events)
    assert (card["status"], card["account"]) == ("pending", "sam@acme.com")
    assert not [r for r in copper.requests if r.method == "PUT"]


def test_an_email_named_from_the_second_account_is_held_by_its_level_and_drafted_there(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.reviewer import proposed, reviewed

    first, second = (
        connect_google(rpc, browser, fake_google, address)
        for address in ["first@example.com", "second@example.com"]
    )
    email = {"account": "second@example.com", "to": ["anna@werk1.de"], "subject": "Hi"}
    email |= {"body": "Hello Anna"}

    _levels(rpc, "SendEmail", (first, "always_allow"), (second, "needs_approval"))
    _, held = _chat(fake_openai, rpc, "SendEmail", email)
    _levels(rpc, "SendEmail", (first, "needs_approval"), (second, "auto_review"))
    _chat(fake_openai, rpc, "SendEmail", {**email, "subject": "Hi again"})

    [card] = _cards(held)
    assert (card["kind"], card["status"], card["account"]) == (
        "email.send",
        "pending",
        "second@example.com",
    )
    [asked] = reviewed(fake_openai)
    assert proposed(asked)["account"] == "second@example.com"


def test_instantly_lists_the_named_workspace_under_that_workspaces_switch(
    rpc: Rpc, fake_instantly: FakeInstantly, fake_openai: FakeOpenAI
) -> None:
    from tests.api.instantly_chat import ACME_KEY, connect_instantly

    other_key = "inst-key-globex-9876543210"
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    fake_instantly.add_workspace("ws-globex", "Globex Outbound", key=other_key)
    connect_instantly(rpc, fake_instantly)
    connect_instantly(rpc, fake_instantly, other_key)
    ids = {
        c["name"]: c["id"]
        for c in rpc.call("connection.list")["connections"]
        if c["provider"] == "instantly"
    }
    rpc.call(
        "permission_levels.set",
        {
            "connection_id": ids["Acme Outbound"],
            "action": "ListInstantlyCampaigns",
            "enabled": False,
        },
    )

    output, _ = _chat(fake_openai, rpc, "ListInstantlyCampaigns", {"workspace": "Globex Outbound"})

    assert output["workspace"] == "Globex Outbound"
    assert {r.key for r in fake_instantly.requests} == {other_key}
