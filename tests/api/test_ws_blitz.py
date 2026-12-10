"""End-to-end Blitz REST API-key connector tests over the engine WebSocket."""

from pathlib import Path
from typing import Any

import pytest

from atlas.connections.app_credits import (
    _number,  # pyright: ignore[reportPrivateUsage] - tests non-numeric "unlimited" balance parsing
)
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.tool_runs import run_tool
from tests.credential_files import files_holding
from tests.fakes.fake_mcp_vendor import VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_rest_vendor import ApiCall, FakeRestVendor
from tests.fakes.rest_vendors import BLITZ_RECORDS

type Json = dict[str, Any]

BLITZ_KEY = "blitz_sk_0123456789abcdef0123456789"
PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="blitz-acct-42")


def _add_key(rpc: Rpc, key: str) -> Json:
    return rpc.call("connection.add_key", {"connector": "blitz", "key": key, "settings": {}})


def _listed(rpc: Rpc) -> Json:
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == "blitz")


def test_a_good_blitz_key_connects_via_x_api_key_header_and_is_sealed(
    rpc: Rpc,
    fake_api_apps: dict[str, FakeRestVendor],
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    blitz = fake_api_apps["blitz"]
    blitz.give_key(BLITZ_KEY, PRIYA)

    added = _add_key(rpc, BLITZ_KEY)

    connection = added["connection"]
    assert added["refused"] is None
    assert connection["provider"] == "blitz"
    assert connection["state"] == "connected"
    assert blitz.calls == [ApiCall("get_key_info", {}, {}, {})]
    [request] = blitz.requests
    assert request.headers["x-api-key"] == BLITZ_KEY
    assert "authorization" not in request.headers
    assert "apikey" not in request.headers
    assert _listed(rpc)["connections"] == [connection]
    holding = files_holding(isolated_home, BLITZ_KEY.encode())
    assert [path.parent.name for path in holding] == ["credentials"]
    assert BLITZ_KEY not in caplog.text


def test_a_refused_blitz_key_is_rejected_and_stores_nothing(
    rpc: Rpc,
    fake_api_apps: dict[str, FakeRestVendor],
    isolated_home: Path,
) -> None:
    blitz = fake_api_apps["blitz"]
    blitz.give_key(BLITZ_KEY, PRIYA)

    added = _add_key(rpc, "blitz_sk_bad_key")

    assert added["connection"] is None
    assert "Blitz didn't accept that key" in added["refused"]
    assert _listed(rpc)["connections"] == []
    assert not files_holding(isolated_home, b"blitz_sk_bad_key")


def test_blitz_discovery_free_key_info_and_paid_spend_card_flow(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_api_apps: dict[str, FakeRestVendor],
) -> None:
    blitz = fake_api_apps["blitz"]
    blitz.give_key(BLITZ_KEY, PRIYA)
    blitz.answer(
        "find_work_email",
        {
            "found": True,
            "email": "priya@acme.com",
            "all_emails": [{"email": "priya@acme.com", "domain": "acme.com"}],
        },
    )
    blitz.charge("find_work_email", 1.0)
    _add_key(rpc, BLITZ_KEY)

    found = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"app": "blitz", "query": "work email key info"},
    )
    assert found.result["usage_guides"]["blitz"] == "using-blitz"
    action_ids = {action["action"] for action in found.result["actions"]}
    assert {"get_key_info", "find_work_email"} <= action_ids

    info = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "blitz", "action": "get_key_info", "arguments": {}},
    )
    assert info.result["response"]["valid"] is True
    assert info.result["response"]["records_remaining"] == BLITZ_RECORDS
    assert rpc.call("approval.list")["cards"] == []

    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "blitz",
                "action": "find_work_email",
                "arguments": {"person_linkedin_url": "https://www.linkedin.com/in/priya-rao"},
            },
            call_id="call-blitz-email",
        )
    )
    fake_openai.reply("Waiting for your approval to look up Priya's work email in Blitz.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Find Priya Rao's work email in Blitz.")
    card = card_of(events)
    assert card["kind"] == "credits.spend"
    assert card["click_only"] is True
    assert card["body"]["kind"] == "credits.app_action"
    action_body = card["body"]["app_action"]
    assert action_body["app"] == "Blitz"
    assert action_body["action"] == "find_work_email"
    assert action_body["estimated_credits"] == 1.0
    assert action_body["balance"] == BLITZ_RECORDS
    assert blitz.called("find_work_email") == []

    fake_openai.reply("Found Priya's work email: priya@acme.com.")
    decide(rpc, card, "approve")
    settled = updates_until_settled(rpc)[-1]
    assert settled["status"] == "sent"
    assert len(blitz.called("find_work_email")) == 1
    assert blitz.called("find_work_email")[0].body == {
        "person_linkedin_url": "https://www.linkedin.com/in/priya-rao"
    }


def test_blitz_search_caps_max_results_and_handles_unlimited_balance(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_api_apps: dict[str, FakeRestVendor],
) -> None:
    blitz = fake_api_apps["blitz"]
    blitz.give_key(BLITZ_KEY, PRIYA)
    blitz.answer(
        "find_decision_maker",
        {"results": [{"person": {"full_name": "Priya Rao"}}], "results_length": 1},
    )
    _add_key(rpc, BLITZ_KEY)

    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "blitz",
                "action": "find_decision_maker",
                "arguments": {
                    "company_linkedin_url": "https://www.linkedin.com/company/acme",
                    "cascade": [{"include_title": ["VP Sales"]}],
                    "max_results": 100,
                },
            },
            call_id="call-blitz-search",
        )
    )
    fake_openai.reply("Approve to find decision makers in Blitz.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Find decision makers at Acme in Blitz.")
    card = card_of(events)
    assert card["kind"] == "credits.spend"
    action_body = card["body"]["app_action"]
    assert action_body["estimated_credits"] == 50.0
    assert action_body["balance"] == BLITZ_RECORDS
    assert _number("unlimited") is None

    fake_openai.reply("Done.")
    decide(rpc, card, "approve")
    settled = updates_until_settled(rpc)[-1]
    assert settled["status"] == "sent"
    assert blitz.called("find_decision_maker")[0].body["max_results"] == 50


def test_ask_to_connect_offers_blitz_when_disconnected(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    asked = run_tool(
        fake_openai,
        rpc,
        "AskToConnect",
        {"connector": "blitz", "why": "to look up B2B contacts and work emails"},
    )
    card_id = asked.result["connect_card"]
    assert isinstance(card_id, str)
    [connect_card] = rpc.call("connect_card.list", {"session_id": asked.session_id})["cards"]
    assert connect_card["id"] == card_id
    assert connect_card["connector"] == "blitz"
    assert connect_card["name"] == "Blitz"
