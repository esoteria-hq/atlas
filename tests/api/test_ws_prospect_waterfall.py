"""Multi-provider email waterfall (`EnrichProspectList`) end-to-end over WebSocket RPC."""

from __future__ import annotations

import json
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas.store.db import connect
from atlas.store.left_out import leave_out
from atlas.store.prospects import Prospect, make_list
from tests.api.apollo_chat import connect_apollo, run_tool
from tests.api.app_sign_ins import connect_app
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.tool_results import result_item
from tests.fakes.fake_apollo import ApolloPerson, ApolloUser, FakeApollo
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.mcp_prospecting_vendors import serve_prospeo_tools
from tests.fakes.mcp_vendors import serve_hunter_tools

type Json = dict[str, Any]

ROWAN = ApolloUser("u-rowan", "rowan@example.com", name="Rowan K", team_id="t-esoteria")
PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="1001")
LIST = "Waterfall targets"


def _seed_prospects() -> str:
    people = [
        Prospect(
            name="Alice Hunter",
            title="VP Sales",
            company="Alpha Inc",
            website="alpha.io",
            apollo_id="ap-1",
        ),
        Prospect(
            name="Bob Prospeo",
            title="Head of Growth",
            company="Beta Corp",
            website="beta.io",
            apollo_id="ap-2",
        ),
        Prospect(
            name="Cara Apollo",
            title="CRO",
            company="Gamma Labs",
            website="gamma.io",
            apollo_id="ap-3",
        ),
        Prospect(
            name="Dan Missing",
            title="Founder",
            company="Delta Co",
            website="delta.io",
            apollo_id="ap-4",
        ),
    ]
    with closing(connect()) as database:
        made = make_list(
            database,
            name=LIST,
            ask="Sales leaders",
            source="apollo",
            search={},
            people=people,
            session_id=None,
            now=1.0,
        )
    return made.list.id


def _connect_waterfall(
    rpc: Rpc,
    browser: TestClient,
    fake_hunter: FakeMcpVendor,
    fake_prospecting_apps: dict[str, FakeMcpVendor],
    fake_apollo: FakeApollo,
) -> tuple[FakeMcpVendor, FakeMcpVendor]:
    serve_hunter_tools(fake_hunter)
    fake_hunter.credits = 50.0
    fake_hunter.add_tool(
        "Email-Finder",
        lambda args: (
            {"data": {"email": "alice@alpha.io", "score": 96, "verification": {"status": "valid"}}}
            if args.get("domain") == "alpha.io"
            else {"data": {"email": None}}
        ),
        description="Find email",
    )
    connect_app(rpc, browser, fake_hunter, PRIYA)
    fake_hunter.tool_calls.clear()

    prospeo = fake_prospecting_apps["prospeo"]
    serve_prospeo_tools(prospeo)
    prospeo.add_tool(
        "enrich_person",
        lambda args: (
            {"person": {"email": {"email": "bob@beta.io", "status": "VERIFIED"}}}
            if args.get("company_website") == "beta.io"
            else {"person": {"email": {}}}
        ),
        description="Enrich person",
        annotations={"readOnlyHint": True},
    )
    connect_app(rpc, browser, prospeo, PRIYA)
    prospeo.tool_calls.clear()

    connect_apollo(rpc, browser, fake_apollo, ROWAN)
    fake_apollo.credits = 30
    fake_apollo.add_people(
        ApolloPerson(
            person_id="ap-3",
            first_name="Cara",
            last_name="Apollo",
            title="CRO",
            company="Gamma Labs",
            domain="gamma.io",
            employees=120,
            email="cara@gamma.io",
        ),
        ApolloPerson(
            person_id="ap-4",
            first_name="Dan",
            last_name="Missing",
            title="Founder",
            company="Delta Co",
            domain="delta.io",
            employees=40,
            email="",
        ),
    )
    return fake_hunter, prospeo


def _propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[str, list[Json]]:
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("EnrichProspectList", arguments, call_id="call-1"))
    fake_openai.reply("Waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Enrich their emails")


def _tool_output(fake_openai: FakeOpenAI) -> Json:
    return json.loads(result_item(fake_openai, "call-1")["output"])


def test_waterfall_cascades_across_providers_writes_emails_and_is_idempotent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_hunter: FakeMcpVendor,
    fake_prospecting_apps: dict[str, FakeMcpVendor],
    fake_apollo: FakeApollo,
) -> None:
    list_id = _seed_prospects()
    hunter, prospeo = _connect_waterfall(
        rpc, browser, fake_hunter, fake_prospecting_apps, fake_apollo
    )

    _, events = _propose(fake_openai, rpc, {"list": LIST})
    card = card_of(events)

    assert card["kind"] == "credits.spend"
    assert card["status"] == "pending"
    assert card["body"]["spend"]["app"] == "Hunter → Prospeo → Apollo"
    assert (card["body"]["spend"]["count"], card["body"]["spend"]["most"]) == (4, 4)
    assert card["body"]["spend"]["balance"] == 179.0
    assert _tool_output(fake_openai)["approval_id"] == card["id"]
    assert _tool_output(fake_openai)["providers"] == ["hunter", "prospeo", "apollo"]
    assert fake_apollo.bulk_matches == []

    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert [u["status"] for u in updates] == ["sending", "sent"]
    outcome = updates[-1]["body"]["spend"]["outcome"]
    assert "found 3 emails" in outcome["said"]
    assert "Hunter: 1" in outcome["said"]
    assert "Prospeo: 1" in outcome["said"]
    assert "Apollo: 1" in outcome["said"]

    hunter_domains = [
        args.get("domain") for name, args in hunter.tool_calls if name == "Email-Finder"
    ]
    prospeo_domains = [
        args.get("company_website") for name, args in prospeo.tool_calls if name == "enrich_person"
    ]
    apollo_ids = [d.get("id") for match in fake_apollo.bulk_matches for d in match["details"]]
    assert hunter_domains == ["alpha.io", "beta.io", "gamma.io", "delta.io"]
    assert prospeo_domains == ["beta.io", "gamma.io", "delta.io"]
    assert apollo_ids == ["ap-3", "ap-4"]

    read, _ = run_tool(fake_openai, rpc, "ReadProspectList", {"list": list_id})
    by_row = {row["row"]: row for row in read["rows"]}
    assert by_row[1]["email"] == "alice@alpha.io"
    assert by_row[2]["email"] == "bob@beta.io"
    assert by_row[3]["email"] == "cara@gamma.io"
    assert "email" not in by_row[4]
    assert by_row[4]["email_status"] == "not_found"

    again, _ = run_tool(fake_openai, rpc, "EnrichProspectList", {"list": list_id})
    assert "approval_id" not in again
    assert "nothing to spend credits on" in again["message"]


def test_waterfall_sample_rows_previews_one_row_and_supports_count_editing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_hunter: FakeMcpVendor,
    fake_prospecting_apps: dict[str, FakeMcpVendor],
    fake_apollo: FakeApollo,
) -> None:
    list_id = _seed_prospects()
    hunter, prospeo = _connect_waterfall(
        rpc, browser, fake_hunter, fake_prospecting_apps, fake_apollo
    )

    _, events = _propose(fake_openai, rpc, {"list": list_id, "sample_rows": 1})
    card = card_of(events)

    assert (card["body"]["spend"]["count"], card["body"]["spend"]["most"]) == (1, 4)
    assert "1-row" in card["body"]["spend"]["action"]

    edited = decide(rpc, card, "approve", {"count": 2})
    updates = updates_until_settled(rpc)

    assert edited["edited"] is True
    assert edited["body"]["spend"]["count"] == 2
    assert updates[-1]["status"] == "sent"
    hunter_domains = [
        args.get("domain") for name, args in hunter.tool_calls if name == "Email-Finder"
    ]
    prospeo_domains = [
        args.get("company_website") for name, args in prospeo.tool_calls if name == "enrich_person"
    ]
    assert hunter_domains == ["alpha.io", "beta.io"]
    assert prospeo_domains == ["beta.io"]
    assert fake_apollo.bulk_matches == []


def test_waterfall_shows_filling_on_prospect_list_while_sending(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_apollo: FakeApollo,
) -> None:
    list_id = _seed_prospects()
    connect_apollo(rpc, browser, fake_apollo, ROWAN)
    fake_apollo.add_people(
        ApolloPerson(
            person_id="ap-1",
            first_name="Alice",
            last_name="Hunter",
            title="VP Sales",
            company="Alpha Inc",
            domain="alpha.io",
            employees=50,
            email="alice@alpha.io",
        )
    )
    _, events = _propose(fake_openai, rpc, {"list": list_id, "sample_rows": 1})
    hold = fake_apollo.bulk_match_hold = Hold()

    decide(rpc, card_of(events), "approve")
    hold.wait_reached()
    listed = rpc.call("prospect_list.list")["lists"]
    email_col = next(col for col in listed[0]["columns"] if col["id"] == "email")
    hold.release()
    updates_until_settled(rpc)

    assert email_col["filling"] is True


def test_waterfall_drops_left_out_and_respects_provider_order(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_hunter: FakeMcpVendor,
    fake_prospecting_apps: dict[str, FakeMcpVendor],
    fake_apollo: FakeApollo,
) -> None:
    list_id = _seed_prospects()
    with closing(connect()) as database:
        leave_out(database, name="Alice Hunter", company="Alpha Inc", now=2.0)
    _, prospeo = _connect_waterfall(rpc, browser, fake_hunter, fake_prospecting_apps, fake_apollo)

    _, events = _propose(
        fake_openai,
        rpc,
        {"list": list_id, "providers": ["prospeo", "hunter"], "sample_rows": 1},
    )
    card = card_of(events)

    assert card["body"]["spend"]["app"] == "Prospeo → Hunter"
    assert (card["body"]["spend"]["most"], card["body"]["spend"]["left_out"]) == (3, 1)

    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "sent"
    assert [name for name, _ in prospeo.tool_calls if name == "enrich_person"] == ["enrich_person"]
    assert [name for name, _ in fake_hunter.tool_calls if name == "Email-Finder"] == []
