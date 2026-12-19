"""Each connected account's actions and their permission levels over /ws, and what each level
does to a call."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import custom_mcp, permission_levels
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.finance_chat import connect as connect_ramp
from tests.api.finance_chat import switch_finance
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_results import result_item
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_finance_mcp import FinanceUser
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_ramp import FakeRamp, fund
from tests.fakes.reviewer import hold_what_reaches_people
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT, run_change, tool_output

type Json = dict[str, Any]

GMAIL = "rowan@example.com"
SWITCHED_OFF = (
    "The user switched 'Update records' off for maya@northwind.io in HubSpot (northwind.io) on"
    " the Connectors page, so Atlas can't do it. Nothing was done. Tell them, and that they can"
    " switch it back on there."
)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"rolodex_check_every": 3600.0, "look_every": 0.01}


def _row(view: Json, action: str) -> Json:
    return next(row for row in view["actions"] if row["id"] == action)


def _gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, GMAIL)


def test_a_gmail_accounts_actions_each_start_on_and_on_auto_review(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    gmail = _gmail(rpc, browser, fake_google)

    view = rpc.call("permission_levels.read", {"connection_id": gmail})

    ids = [row["id"] for row in view["actions"]]
    assert {"SearchEmailThreads", "SendEmail", "EditCalendarEvent", "SearchConnectedFiles"} <= set(
        ids
    )
    assert all(row["enabled"] and row["level"] == "auto_review" for row in view["actions"])
    assert not any(row["drafts_off"] for row in view["actions"])
    send = _row(view, "SendEmail")
    assert (send["label"], send["effect"], send["leveled"], send["makes_drafts"]) == (
        "Send email",
        "sends",
        True,
        True,
    )
    search = _row(view, "SearchEmailThreads")
    assert (search["leveled"], search["makes_drafts"]) == (False, False)
    draft = _row(view, "SaveEmailDraft")
    assert (draft["effect"], draft["leveled"]) == ("drafts", False)
    assert [r["id"] for r in view["actions"] if r["makes_drafts"]] == ["SendEmail"]


def test_drafts_off_is_kept_for_gmails_send_row_alone(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    gmail = _gmail(rpc, browser, fake_google)

    view = rpc.call(
        "permission_levels.set",
        {"connection_id": gmail, "action": "SendEmail", "drafts_off": True},
    )

    send = _row(view, "SendEmail")
    assert (send["drafts_off"], send["enabled"], send["level"]) == (True, True, "auto_review")
    assert permission_levels.drafts_off(connect(), gmail, "SendEmail") is True
    with pytest.raises(RpcError, match="makes no drafts"):
        rpc.call(
            "permission_levels.set",
            {"connection_id": gmail, "action": "EditCalendarEvent", "drafts_off": True},
        )
    with pytest.raises(RpcError, match="only reads has no level"):
        rpc.call(
            "permission_levels.set",
            {"connection_id": gmail, "action": "SearchEmailThreads", "level": "needs_approval"},
        )
    with pytest.raises(RpcError, match="no such action"):
        rpc.call(
            "permission_levels.set",
            {"connection_id": gmail, "action": "wire_money", "enabled": False},
        )


def _hubspot(fake_hubspot: FakeHubSpot) -> str:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    return crm_cards.seed_pages(fake_hubspot)


def test_an_action_switched_off_is_refused_saying_the_user_switched_it_off(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    hubspot = _hubspot(fake_hubspot)
    view = rpc.call(
        "permission_levels.set",
        {"connection_id": hubspot, "action": "EditCrmRecord", "enabled": False},
    )
    assert _row(view, "EditCrmRecord")["enabled"] is False

    _, events = run_change(
        fake_openai, rpc, {"record": PILOT, "changes": {"stage": "Contract sent"}}
    )

    assert tool_output(fake_openai)["error"] == SWITCHED_OFF
    assert not any(e["type"] == "approval.request" for e in events)
    assert fake_hubspot.writes == []


def test_needs_approval_keeps_a_change_that_would_run_on_its_card(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_hubspot: FakeHubSpot
) -> None:
    hubspot = _hubspot(fake_hubspot)
    rpc.call(
        "permission_levels.set",
        {"connection_id": hubspot, "action": "EditCrmRecord", "level": "needs_approval"},
    )

    _, events = run_change(
        fake_openai, rpc, {"record": PILOT, "changes": {"stage": "Contract sent"}}
    )

    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == crm_cards.card_of(events)["id"]
    assert (card["kind"], card["status"]) == ("crm.change", "pending")
    assert fake_hubspot.writes == []


def _invite(fake_openai: FakeOpenAI, rpc: Rpc, guests: list[str]) -> list[Json]:
    arguments = {
        "action": "create",
        "title": "Acme pricing",
        "start": "2026-10-13T15:00:00",
        "end": "2026-10-13T15:30:00",
        "attendees": guests,
    }
    fake_openai.reply(ToolCall("EditCalendarEvent", arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    return rpc.submit(session_id, "Book this: " + json.dumps(arguments))


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def test_an_invite_on_auto_review_that_auto_review_holds_waits_on_its_card(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    _gmail(rpc, browser, fake_google)
    hold_what_reaches_people(fake_openai)

    events = _invite(fake_openai, rpc, ["priya@acme.com"])

    assert [c["status"] for c in _cards(events)] == ["pending"]
    assert fake_google.calendar(GMAIL).changes == []


def test_always_allow_runs_an_invite_with_no_card(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    gmail = _gmail(rpc, browser, fake_google)
    rpc.call(
        "permission_levels.set",
        {"connection_id": gmail, "action": "EditCalendarEvent", "level": "always_allow"},
    )

    events = _invite(fake_openai, rpc, ["priya@acme.com"])

    assert _cards(events) == []
    [change] = fake_google.calendar(GMAIL).changes
    assert (change.method, change.body["attendees"]) == ("POST", [{"email": "priya@acme.com"}])


def test_always_allow_still_brings_an_invite_to_many_people_to_its_card(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    gmail = _gmail(rpc, browser, fake_google)
    rpc.call(
        "permission_levels.set",
        {"connection_id": gmail, "action": "EditCalendarEvent", "level": "always_allow"},
    )

    events = _invite(fake_openai, rpc, [f"guest{n}@acme.com" for n in range(11)])

    assert [c["status"] for c in _cards(events)] == ["pending"]
    assert fake_google.calendar(GMAIL).changes == []


PRIYA = FinanceUser("ru-priya", "priya@acme.com", "Priya", "Rao", "biz-acme")
CHECKOUT = "https://saastr.example/checkout"


def test_a_purchase_on_always_allow_still_shows_its_purchase_card(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_ramp: FakeRamp,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    switch_finance(ramp=True)
    name_cloud_computer()
    connect_ramp(rpc, browser, fake_ramp, PRIYA)
    connections = rpc.call("connection.list")["connections"]
    ramp = next(c["id"] for c in connections if c["provider"] == "ramp")
    fake_ramp.agent_card_funds(fund("fund-software", "Software"))
    fake_cloud_computer.page(
        CHECKOUT, title="Checkout · SaaStr", snapshot="Total $399.00\n[7] Pay now"
    )
    permission_levels.set_permission(
        connect(), ramp, "RequestCardPurchase", level="always_allow", now=0.0
    )
    kept = rpc.call("permission_levels.read", {"connection_id": ramp})
    assert _row(kept, "RequestCardPurchase")["level"] == "always_allow"
    buy = {
        "item": "SaaStr Annual 2027 ticket",
        "amount": "399.00",
        "currency": "USD",
        "merchant": "SaaStr",
        "merchant_url": "https://saastr.example",
        "pay_button": 7,
    }
    fake_openai.reply(ToolCall("OpenUrl", {"url": CHECKOUT}, call_id="call-0"))
    fake_openai.reply(ToolCall("RequestCardPurchase", buy, call_id="call-1"))
    fake_openai.reply("It's waiting for your Buy.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Buy me a ticket to SaaStr Annual")

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("finance.buy", "pending")
    output = result_item(fake_openai, "call-1")["output"]
    assert "approval_id" in json.loads(output)
    assert not [r for r in fake_cloud_computer.requests if r.path == "/browser/fill-and-pay"]


def test_a_money_apps_purchase_and_changes_always_ask_so_their_rows_offer_no_level(
    rpc: Rpc, browser: TestClient, fake_ramp: FakeRamp
) -> None:
    switch_finance(ramp=True)
    connect_ramp(rpc, browser, fake_ramp, PRIYA)
    connections = rpc.call("connection.list")["connections"]
    ramp = next(c["id"] for c in connections if c["provider"] == "ramp")

    view = rpc.call("permission_levels.read", {"connection_id": ramp})

    for action in ("RequestCardPurchase", "ProposeFinanceChange"):
        row = _row(view, action)
        assert (row["enabled"], row["leveled"], row["always_asks"]) == (True, False, True)
        with pytest.raises(RpcError, match="always asks you first, so it has no level"):
            rpc.call(
                "permission_levels.set",
                {"connection_id": ramp, "action": action, "level": "always_allow"},
            )
    assert not any(row["always_asks"] for row in view["actions"] if row["effect"] == "reads")
    off = rpc.call(
        "permission_levels.set",
        {"connection_id": ramp, "action": "RequestCardPurchase", "enabled": False},
    )
    assert _row(off, "RequestCardPurchase")["enabled"] is False


def test_a_crms_page_lists_atlass_own_change_and_the_apps_own_actions_by_effect(
    rpc: Rpc, fake_hubspot: FakeHubSpot
) -> None:
    hubspot = _hubspot(fake_hubspot)

    view = rpc.call("permission_levels.read", {"connection_id": hubspot})

    rows = view["actions"]
    assert rows[0]["id"] == "EditCrmRecord"
    from_the_app = [row for row in rows[1:] if row["about"]]
    assert {row["effect"] for row in from_the_app} >= {"reads", "changes"}
    assert all(row["leveled"] == (row["effect"] not in ("reads", "drafts")) for row in rows)
    assert not any(row["always_asks"] for row in rows)
    assert all(": " in row["label"] for row in from_the_app if "__" in row["id"])


def _tool(name: str, *, enabled: bool) -> Json:
    tool: Json = {"name": name, "description": f"{name} things", "input_schema": {"type": "object"}}
    return {**tool, "digest": custom_mcp.digest(tool), "enabled": enabled}


def test_a_custom_mcp_servers_tools_are_its_rows_with_their_selection_as_the_toggle(
    rpc: Rpc,
) -> None:
    saved = custom_mcp.save(
        connect(),
        name="Tracker",
        url="https://mcp.example.com/mcp",
        auth="anonymous",
        tools=[_tool("create_ticket", enabled=True), _tool("close_ticket", enabled=False)],
        now=1.0,
    )

    view = rpc.call("permission_levels.read", {"connection_id": saved.id})

    assert [(r["id"], r["enabled"], r["level"]) for r in view["actions"]] == [
        ("create_ticket", True, "auto_review"),
        ("close_ticket", False, "auto_review"),
    ]
    with pytest.raises(RpcError, match="Tools changed"):
        rpc.call(
            "permission_levels.set",
            {"connection_id": saved.id, "action": "close_ticket", "enabled": True},
        )
    switched = rpc.call(
        "permission_levels.set",
        {
            "connection_id": saved.id,
            "action": "close_ticket",
            "enabled": True,
            "expected_revision": view["revision"],
        },
    )
    assert _row(switched, "close_ticket")["enabled"] is True
    assert [t["enabled"] for t in custom_mcp.get(connect(), saved.id).tools] == [True, True]


def test_permission_levels_sync_across_same_service_accounts_with_service_scope(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    first = _gmail(rpc, browser, fake_google)
    single_view = rpc.call("permission_levels.read", {"connection_id": first})
    assert single_view["sibling_accounts"] == 0

    second = connect_google(rpc, browser, fake_google, "personal@example.com")
    first_view = rpc.call("permission_levels.read", {"connection_id": first})
    assert first_view["sibling_accounts"] == 1

    rpc.call(
        "permission_levels.set",
        {
            "connection_id": first,
            "action": "SendEmail",
            "level": "needs_approval",
            "drafts_off": True,
            "scope": "service",
        },
    )
    second_view = rpc.call("permission_levels.read", {"connection_id": second})
    assert second_view["sibling_accounts"] == 1
    assert (
        _row(second_view, "SendEmail")["level"],
        _row(second_view, "SendEmail")["drafts_off"],
    ) == (
        "needs_approval",
        True,
    )

    rpc.call(
        "permission_levels.set",
        {
            "connection_id": first,
            "action": "SendEmail",
            "level": "always_allow",
            "scope": "account",
        },
    )
    first_after = rpc.call("permission_levels.read", {"connection_id": first})
    second_after = rpc.call("permission_levels.read", {"connection_id": second})
    assert _row(first_after, "SendEmail")["level"] == "always_allow"
    assert _row(second_after, "SendEmail")["level"] == "needs_approval"
