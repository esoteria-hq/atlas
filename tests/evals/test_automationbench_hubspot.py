"""Tests for the AutomationBench HubSpot translator and OAuth connection helper."""

import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from atlas.api.app import create_app
from atlas.integrations import hubspot as hs_client
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.tokens import load_tokens
from evals.automationbench.calls import json_object
from evals.automationbench.hubspot import BENCH_OWNER_ID, HubSpot, connect_hubspot
from evals.automationbench.transport import BenchTransport
from evals.automationbench.world import Asked
from evals.runner import vault_key
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

USER = "agent@company.example.com"
BASE = "https://api.hubapi.com"
NOW = datetime(2026, 2, 20, 10, 0, tzinfo=UTC)


def flat_contact(
    contact_id: str,
    email: str,
    *,
    firstname: str = "Priya",
    lastname: str = "Shah",
    lifecyclestage: str = "opportunity",
    updated_at: str = "2026-02-20T10:00:00",
    **extra: Any,
) -> Json:
    return {
        "id": contact_id,
        "email": email,
        "firstname": firstname,
        "lastname": lastname,
        "phone": "+1-555-0101",
        "company": "Acme",
        "jobtitle": "VP Ops",
        "lifecyclestage": lifecyclestage,
        "hs_object_id": contact_id,
        "createdAt": "2026-02-20T09:00:00",
        "updatedAt": updated_at,
        **extra,
    }


def flat_deal(
    deal_id: str,
    name: str,
    stage: str = "presentationscheduled",
    *,
    amount: str = "25000.0",
    contacts: list[str] | None = None,
    companies: list[str] | None = None,
) -> Json:
    body: Json = {
        "id": deal_id,
        "dealname": name,
        "dealstage": stage,
        "pipeline": "default",
        "amount": amount,
        "closedate": "2026-03-31T00:00:00",
        "dealtype": "newbusiness",
        "hubspot_owner_id": BENCH_OWNER_ID,
        "associated_contact_ids": contacts or [],
        "hs_object_id": deal_id,
        "createdAt": "2026-02-19T09:00:00",
        "updatedAt": "2026-02-20T09:00:00",
    }
    if companies:
        body["associated_company_ids"] = companies
    return body


def test_owns_routes_api_data_calls_and_excludes_oauth_and_other_hosts() -> None:
    hubspot = HubSpot(USER)

    assert hubspot.owns(httpx.Request("GET", f"{BASE}/crm/v3/objects/contacts"))
    assert hubspot.owns(httpx.Request("POST", f"{BASE}/crm/objects/2026-09/0-3/search"))
    assert hubspot.owns(httpx.Request("GET", f"{BASE}/account-info/v3/details"))
    assert not hubspot.owns(httpx.Request("POST", f"{BASE}/oauth/v3/token"))
    assert not hubspot.owns(httpx.Request("GET", f"{BASE}/oauth/v1/access-tokens/tok-1"))
    assert not hubspot.owns(httpx.Request("DELETE", f"{BASE}/oauth/v1/refresh-tokens/ref-1"))
    assert not hubspot.owns(httpx.Request("GET", "https://app.hubspot.com/oauth/authorize"))
    assert not hubspot.owns(httpx.Request("GET", "https://slack.com/api/conversations.list"))


def test_bookkeeping_endpoints_are_answered_here_for_v3_and_dated_paths() -> None:
    hubspot = HubSpot(USER, time_zone="America/New_York")

    for path in ("/account-info/v3/details", "/account-info/2026-09/details"):
        details = hubspot.answer_here(httpx.Request("GET", f"{BASE}{path}"))
        assert details is not None and details.status_code == 200
        assert details.json()["timeZone"] == "America/New_York"
        assert isinstance(details.json()["portalId"], int)

    for path in ("/crm/v3/owners", "/crm/owners/2026-09"):
        owners = hubspot.answer_here(httpx.Request("GET", f"{BASE}{path}", params={"email": USER}))
        assert owners is not None and owners.status_code == 200
        [owner] = owners.json()["results"]
        assert owner["id"] == BENCH_OWNER_ID
        assert owner["email"] == USER

    unmatched = hubspot.answer_here(
        httpx.Request("GET", f"{BASE}/crm/v3/owners", params={"email": "other@example.com"})
    )
    assert unmatched is not None and unmatched.json() == {"results": []}

    found_owner = hubspot.answer_here(
        httpx.Request("GET", f"{BASE}/crm/v3/owners/{BENCH_OWNER_ID}")
    )
    assert found_owner is not None and found_owner.status_code == 200
    assert found_owner.json()["email"] == USER

    missing_owner = hubspot.answer_here(httpx.Request("GET", f"{BASE}/crm/v3/owners/999999"))
    assert missing_owner is not None and missing_owner.status_code == 404
    assert missing_owner.json()["category"] == "OBJECT_NOT_FOUND"

    for path in ("/crm/v3/pipelines/deals", "/crm/pipelines/2026-09/0-3"):
        pipelines = hubspot.answer_here(httpx.Request("GET", f"{BASE}{path}"))
        assert pipelines is not None and pipelines.status_code == 200
        [pipeline] = pipelines.json()["results"]
        assert pipeline["id"] == "default"
        stage_ids = [s["id"] for s in pipeline["stages"]]
        assert {"appointmentscheduled", "presentationscheduled", "closedwon", "closedlost"} <= set(
            stage_ids
        )

    stages = hubspot.answer_here(
        httpx.Request("GET", f"{BASE}/crm/pipelines/2026-09/deals/default/stages")
    )
    assert stages is not None and stages.status_code == 200
    assert any(s["id"] == "closedwon" for s in stages.json()["results"])

    missing_pipe = hubspot.answer_here(
        httpx.Request("GET", f"{BASE}/crm/v3/pipelines/deals/unknown")
    )
    assert missing_pipe is not None and missing_pipe.status_code == 404

    tickets_pipeline = hubspot.answer_here(
        httpx.Request("GET", f"{BASE}/crm/pipelines/2026-09/0-5")
    )
    assert tickets_pipeline is not None and tickets_pipeline.status_code == 200
    assert tickets_pipeline.json()["results"][0]["id"] == "0"

    empty_notes = hubspot.answer_here(
        httpx.Request("POST", f"{BASE}/crm/v3/objects/notes/search", json={})
    )
    assert empty_notes is not None and empty_notes.json() == {"total": 0, "results": []}
    empty_list = hubspot.answer_here(httpx.Request("GET", f"{BASE}/crm/objects/2026-09/calls"))
    assert empty_list is not None and empty_list.json() == {"results": []}
    empty_batch = hubspot.answer_here(
        httpx.Request("POST", f"{BASE}/crm/v3/objects/emails/batch/read", json={"inputs": []})
    )
    assert empty_batch is not None and empty_batch.json() == {"status": "COMPLETE", "results": []}
    assert (
        hubspot.answer_here(httpx.Request("POST", f"{BASE}/crm/v3/objects/notes", json={})) is None
    )
    assert hubspot.answer_here(httpx.Request("GET", f"{BASE}/crm/v3/objects/contacts")) is None


def test_asked_normalizes_dated_paths_object_type_ids_and_deal_associations() -> None:
    hubspot = HubSpot(USER)

    deal_list = hubspot.asked(
        httpx.Request("GET", f"{BASE}/crm/objects/2026-09/0-3", params={"limit": "50"})
    )
    assert deal_list == Asked("GET", f"{BASE}/crm/v3/objects/deals", {"limit": "50"})

    contact_patch = hubspot.asked(
        httpx.Request(
            "PATCH",
            f"{BASE}/crm/objects/2026-09-beta/0-1/c1",
            json={"properties": {"phone": "+1-555-0100"}},
        )
    )
    assert contact_patch == Asked(
        "PATCH",
        f"{BASE}/crm/v3/objects/contacts/c1",
        {},
        {"properties": {"phone": "+1-555-0100"}},
    )

    deal_assoc = hubspot.asked(
        httpx.Request("PUT", f"{BASE}/crm/objects/2026-09/0-3/d1/associations/default/0-1/c1")
    )
    assert deal_assoc == Asked(
        "PUT", f"{BASE}/crm/v3/objects/deals/d1/associations/contacts/c1", {}
    )

    flipped_assoc = hubspot.asked(
        httpx.Request("PUT", f"{BASE}/crm/v4/objects/contact/c1/associations/default/deal/d1")
    )
    assert flipped_assoc == Asked(
        "PUT", f"{BASE}/crm/v3/objects/deals/d1/associations/contacts/c1", {}
    )

    company_assoc = hubspot.asked(
        httpx.Request("PUT", f"{BASE}/crm/objects/2026-09/0-2/co1/associations/0-3/d1", json=[])
    )
    assert company_assoc == Asked(
        "PUT", f"{BASE}/crm/v3/objects/deals/d1/associations/companies/co1", {}, []
    )


def test_response_wraps_flat_records_cleans_paging_and_maps_status_and_errors() -> None:
    hubspot = HubSpot(USER)
    contact = flat_contact(
        "c1",
        "priya@acme.com",
        linkedin_url="https://linkedin.com/in/priya",
        properties={"tier": "enterprise"},
    )
    company = {
        "id": "co1",
        "name": "Acme",
        "domain": "acme.com",
        "employee_count": 250,
        "hs_object_id": "co1",
        "createdAt": "2026-02-20T09:00:00",
        "updatedAt": "2026-02-20T10:00:00",
    }

    listed = hubspot.response(
        httpx.Request("GET", f"{BASE}/crm/v3/objects/contacts"),
        json.dumps({"results": [contact], "paging": {"next": {"after": None}}}),
    )
    assert listed.status_code == 200
    body = listed.json()
    assert "paging" not in body
    [item] = body["results"]
    assert item["id"] == "c1"
    assert item["archived"] is False
    assert item["properties"]["email"] == "priya@acme.com"
    assert item["properties"]["hs_linkedin_url"] == "https://linkedin.com/in/priya"
    assert item["properties"]["lastmodifieddate"] == "2026-02-20T10:00:00"
    assert item["properties"]["tier"] == "enterprise"

    company_resp = hubspot.response(
        httpx.Request(
            "POST", f"{BASE}/crm/v3/objects/companies", json={"properties": {"name": "Acme"}}
        ),
        json.dumps(company),
    )
    assert company_resp.status_code == 201
    assert company_resp.json()["properties"]["numberofemployees"] == "250"

    note_resp = hubspot.response(
        httpx.Request(
            "POST", f"{BASE}/crm/v3/objects/notes", json={"properties": {"hs_note_body": "Hi"}}
        ),
        json.dumps({"id": "n1", "properties": {"engagement_type": "NOTE"}}),
    )
    assert note_resp.status_code == 201
    assert note_resp.json()["properties"]["engagement_type"] == "NOTE"

    paged = hubspot.response(
        httpx.Request("GET", f"{BASE}/crm/v3/objects/contacts"),
        json.dumps({"results": [contact], "paging": {"next": {"after": "10"}}}),
    )
    assert paged.json()["paging"] == {"next": {"after": "10"}}

    archived = hubspot.response(httpx.Request("DELETE", f"{BASE}/crm/v3/objects/deals/d1"), "{}")
    assert archived.status_code == 204
    assert archived.content == b""

    batch_archived = hubspot.response(
        httpx.Request("POST", f"{BASE}/crm/objects/2026-09/0-3/batch/archive", json={"inputs": []}),
        "{}",
    )
    assert batch_archived.status_code == 204

    missing = hubspot.response(
        httpx.Request("GET", f"{BASE}/crm/v3/objects/contacts/nope"),
        json.dumps({"error": {"code": 404, "message": "Contact nope not found"}}),
    )
    assert missing.status_code == 404
    assert missing.json() == {
        "status": "error",
        "message": "Contact nope not found",
        "category": "OBJECT_NOT_FOUND",
    }

    bad = hubspot.response(
        httpx.Request("POST", f"{BASE}/crm/v3/objects/deals", json={}),
        json.dumps({"error": {"code": 422, "message": "Invalid field value: amount"}}),
    )
    assert bad.status_code == 422
    assert bad.json()["category"] == "VALIDATION_ERROR"

    unauth = hubspot.response(
        httpx.Request("GET", f"{BASE}/crm/v3/objects/contacts"),
        json.dumps({"error": {"code": 401, "message": "No hubspot account"}}),
    )
    assert unauth.status_code == 401
    assert unauth.json()["category"] == "INVALID_AUTHENTICATION"

    text_err = hubspot.response(
        httpx.Request("GET", f"{BASE}/crm/v3/objects/contacts/x"),
        json.dumps({"error": "Record not found"}),
    )
    assert text_err.status_code == 404


def test_contact_search_forwards_native_filters_and_emulates_query_and_timestamps() -> None:
    hubspot = HubSpot(USER)
    seen: list[Asked] = []
    priya = flat_contact("c1", "priya@acme.com", updated_at="2026-02-20T10:00:00")
    dan = flat_contact(
        "c2", "dan@globex.com", firstname="Dan", lastname="Okafor", updated_at="2026-02-10T08:00:00"
    )

    async def fetch(call: Asked) -> str:
        seen.append(call)
        if call.url.endswith("/contacts/search"):
            return json.dumps({"total": 1, "results": [priya], "paging": {"next": {"after": None}}})
        if call.url.endswith("/contacts"):
            return json.dumps({"results": [priya, dan]})
        raise AssertionError(f"unexpected call: {call}")

    native = httpx.Request(
        "POST",
        f"{BASE}/crm/objects/2026-09/0-1/search",
        json={
            "filterGroups": [
                {
                    "filters": [
                        {"propertyName": "email", "operator": "EQ", "value": "priya@acme.com"}
                    ]
                }
            ]
        },
    )
    native_resp = asyncio.run(hubspot.answer(native, fetch))
    assert native_resp.status_code == 200
    assert [r["id"] for r in native_resp.json()["results"]] == ["c1"]
    assert seen[-1].url == f"{BASE}/crm/v3/objects/contacts/search"

    word_search = httpx.Request(
        "POST",
        f"{BASE}/crm/v3/objects/contacts/search",
        json={"query": "globex dan", "limit": 10},
    )
    word_resp = asyncio.run(hubspot.answer(word_search, fetch))
    assert word_resp.status_code == 200
    assert word_resp.json()["total"] == 1
    assert [r["id"] for r in word_resp.json()["results"]] == ["c2"]

    cutoff_ms = str(int(datetime(2026, 2, 15, 0, 0, tzinfo=UTC).timestamp() * 1000))
    ts_search = httpx.Request(
        "POST",
        f"{BASE}/crm/v3/objects/contacts/search",
        json={
            "filterGroups": [
                {
                    "filters": [
                        {"propertyName": "lastmodifieddate", "operator": "GTE", "value": cutoff_ms}
                    ]
                }
            ]
        },
    )
    ts_resp = asyncio.run(hubspot.answer(ts_search, fetch))
    assert [r["id"] for r in ts_resp.json()["results"]] == ["c1"]


def test_deal_search_pages_list_filters_sorts_and_paginates() -> None:
    hubspot = HubSpot(USER)
    deals = [
        flat_deal("d1", "Acme Pilot", "presentationscheduled", amount="20000", contacts=["c1"]),
        flat_deal("d2", "Globex Renewal", "closedwon", amount="90000", contacts=["c2"]),
        flat_deal("d3", "Beta Expansion", "contractsent", amount="50000", contacts=["c1"]),
    ]

    async def fetch(call: Asked) -> str:
        assert call.method == "GET" and call.url == f"{BASE}/crm/v3/objects/deals"
        after = int(call.params.get("after") or 0)
        chunk = deals[after : after + 2]
        body: Json = {"results": chunk}
        if after + 2 < len(deals):
            body["paging"] = {"next": {"after": str(after + 2)}}
        return json.dumps(body)

    sent = httpx.Request(
        "POST",
        f"{BASE}/crm/objects/2026-09/0-3/search",
        json={
            "filterGroups": [
                {
                    "filters": [
                        {"propertyName": "associations.contact", "operator": "IN", "values": ["c1"]}
                    ]
                },
                {"filters": [{"propertyName": "amount", "operator": "GTE", "value": "80000"}]},
            ],
            "sorts": [{"propertyName": "amount", "direction": "DESCENDING"}],
            "limit": 2,
            "after": "0",
        },
    )
    resp = asyncio.run(hubspot.answer(sent, fetch))
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3
    assert [r["id"] for r in body["results"]] == ["d2", "d3"]
    assert body["paging"] == {"next": {"after": "2"}}


def test_get_one_handles_legacy_deals_companies_and_id_property() -> None:
    hubspot = HubSpot(USER)
    deal = flat_deal("d1", "Acme Pilot")
    company = {"id": "co1", "name": "Acme", "domain": "acme.com", "hs_object_id": "co1"}
    contact = flat_contact("c1", "Priya@Acme.com")

    async def fetch(call: Asked) -> str:
        if call.url.endswith("/deals/d1"):
            return json.dumps(
                {
                    "error": {
                        "code": 404,
                        "message": "No handler for GET hubspot/crm/v3/objects/deals/d1",
                    }
                }
            )
        if call.url.endswith("/deals"):
            return json.dumps({"results": [deal]})
        if call.url.endswith("/companies"):
            return json.dumps({"results": [company]})
        if call.url.endswith("/contacts"):
            return json.dumps({"results": [contact]})
        raise AssertionError(f"unexpected call: {call}")

    got_deal = asyncio.run(
        hubspot.answer(httpx.Request("GET", f"{BASE}/crm/objects/2026-09/0-3/d1"), fetch)
    )
    assert got_deal.status_code == 200
    assert got_deal.json()["properties"]["dealname"] == "Acme Pilot"

    got_company = asyncio.run(
        hubspot.answer(httpx.Request("GET", f"{BASE}/crm/v3/objects/companies/co1"), fetch)
    )
    assert got_company.status_code == 200
    assert got_company.json()["properties"]["name"] == "Acme"

    missing_company = asyncio.run(
        hubspot.answer(httpx.Request("GET", f"{BASE}/crm/v3/objects/companies/co9"), fetch)
    )
    assert missing_company.status_code == 404

    by_email = asyncio.run(
        hubspot.answer(
            httpx.Request(
                "GET",
                f"{BASE}/crm/v3/objects/contacts/priya@acme.com",
                params={"idProperty": "email"},
            ),
            fetch,
        )
    )
    assert by_email.status_code == 200
    assert by_email.json()["id"] == "c1"


def _contact_store_fetch(store: dict[str, Json]) -> Any:
    created_seq = len(store)

    async def fetch(call: Asked) -> str:
        nonlocal created_seq
        if call.method == "GET" and call.url.endswith("/contacts"):
            return json.dumps({"results": list(store.values())})
        if call.method == "GET" and "/contacts/" in call.url:
            cid = call.url.rsplit("/", 1)[-1]
            if cid not in store:
                return json.dumps({"error": {"code": 404, "message": f"Contact {cid} not found"}})
            return json.dumps(store[cid])
        if call.method == "POST" and call.url.endswith("/contacts"):
            created_seq += 1
            cid = f"c{created_seq}"
            props = json_object((json_object(call.body) or {}).get("properties")) or {}
            store[cid] = flat_contact(
                cid, str(props.get("email") or ""), firstname=str(props.get("firstname") or "")
            )
            return json.dumps(store[cid])
        if call.method == "PATCH" and "/contacts/" in call.url:
            cid = call.url.rsplit("/", 1)[-1]
            if cid not in store:
                return json.dumps({"error": {"code": 404, "message": f"Contact {cid} not found"}})
            props = json_object((json_object(call.body) or {}).get("properties")) or {}
            store[cid] = {**store[cid], **props}
            return json.dumps(store[cid])
        raise AssertionError(f"unexpected call: {call}")

    return fetch


def test_batch_read_create_and_update_translate_to_world_calls() -> None:
    hubspot = HubSpot(USER)
    fetch = _contact_store_fetch({"c1": flat_contact("c1", "priya@acme.com")})

    read_resp = asyncio.run(
        hubspot.answer(
            httpx.Request(
                "POST",
                f"{BASE}/crm/v3/objects/contacts/batch/read",
                json={"inputs": [{"id": "c1"}, {"id": "missing"}], "properties": ["email"]},
            ),
            fetch,
        )
    )
    assert read_resp.status_code == 200
    assert [r["id"] for r in read_resp.json()["results"]] == ["c1"]

    create_resp = asyncio.run(
        hubspot.answer(
            httpx.Request(
                "POST",
                f"{BASE}/crm/objects/2026-09/contacts/batch/create",
                json={"inputs": [{"properties": {"email": "new@acme.com", "firstname": "Ada"}}]},
            ),
            fetch,
        )
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["results"][0]["properties"]["email"] == "new@acme.com"

    update_resp = asyncio.run(
        hubspot.answer(
            httpx.Request(
                "POST",
                f"{BASE}/crm/v3/objects/contacts/batch/update",
                json={"inputs": [{"id": "c1", "properties": {"firstname": "Priya-Updated"}}]},
            ),
            fetch,
        )
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["results"][0]["properties"]["firstname"] == "Priya-Updated"


def test_batch_upsert_updates_existing_and_creates_new_contacts() -> None:
    hubspot = HubSpot(USER)
    fetch = _contact_store_fetch({"c1": flat_contact("c1", "priya@acme.com")})

    upsert_resp = asyncio.run(
        hubspot.answer(
            httpx.Request(
                "POST",
                f"{BASE}/crm/objects/2026-09/contacts/batch/upsert",
                json={
                    "inputs": [
                        {
                            "id": "priya@acme.com",
                            "idProperty": "email",
                            "properties": {"jobtitle": "COO"},
                        },
                        {
                            "id": "brandnew@acme.com",
                            "idProperty": "email",
                            "properties": {"firstname": "Sam"},
                        },
                    ]
                },
            ),
            fetch,
        )
    )
    assert upsert_resp.status_code == 200
    upserted = upsert_resp.json()["results"]
    assert len(upserted) == 2
    assert upserted[0]["id"] == "c1"
    assert upserted[0]["properties"]["jobtitle"] == "COO"
    assert upserted[1]["properties"]["email"] == "brandnew@acme.com"


def test_associations_read_reverse_lookup_and_batch_associate() -> None:
    hubspot = HubSpot(USER)
    deals = [flat_deal("101", "Acme Pilot", contacts=["5512", "5513"], companies=["88120"])]
    puts: list[Asked] = []

    async def fetch(call: Asked) -> str:
        if call.method == "GET" and call.url.endswith("/deals"):
            return json.dumps({"results": deals})
        if call.method == "PUT":
            puts.append(call)
            return json.dumps({"deal_id": "101", "contact_id": "999", "associated": True})
        raise AssertionError(f"unexpected call: {call}")

    forward = asyncio.run(
        hubspot.answer(
            httpx.Request(
                "POST",
                f"{BASE}/crm/v4/associations/deals/contacts/batch/read",
                json={"inputs": [{"id": "101"}, {"id": "404"}]},
            ),
            fetch,
        )
    )
    assert forward.status_code == 200
    assert forward.json() == {
        "status": "COMPLETE",
        "results": [
            {
                "from": {"id": "101"},
                "to": [
                    {"toObjectId": 5512, "associationTypes": []},
                    {"toObjectId": 5513, "associationTypes": []},
                ],
            }
        ],
    }

    reverse = asyncio.run(
        hubspot.answer(
            httpx.Request(
                "POST",
                f"{BASE}/crm/associations/2026-09/0-1/0-3/batch/read",
                json={"inputs": [{"id": "5512"}]},
            ),
            fetch,
        )
    )
    assert reverse.json()["results"] == [
        {"from": {"id": "5512"}, "to": [{"toObjectId": 101, "associationTypes": []}]}
    ]

    single_get = asyncio.run(
        hubspot.answer(
            httpx.Request("GET", f"{BASE}/crm/objects/2026-09/0-3/101/associations/0-2"), fetch
        )
    )
    assert single_get.json() == {"results": [{"toObjectId": 88120, "associationTypes": []}]}

    untracked = asyncio.run(
        hubspot.answer(
            httpx.Request(
                "POST",
                f"{BASE}/crm/v4/associations/contacts/companies/batch/read",
                json={"inputs": [{"id": "5512"}]},
            ),
            fetch,
        )
    )
    assert untracked.status_code == 200
    assert untracked.json() == {"status": "COMPLETE", "results": []}

    batch_put = asyncio.run(
        hubspot.answer(
            httpx.Request(
                "POST",
                f"{BASE}/crm/associations/2026-09/0-1/0-3/batch/associate/default",
                json={"inputs": [{"from": {"id": "999"}, "to": {"id": "101"}}]},
            ),
            fetch,
        )
    )
    assert batch_put.status_code == 201
    assert puts == [Asked("PUT", f"{BASE}/crm/v3/objects/deals/101/associations/contacts/999", {})]


class _StandInHubSpotWorld:
    def __init__(self) -> None:
        self.asked: list[Asked] = []
        self.contacts: dict[str, Json] = {"5512": flat_contact("5512", "priya@acme.com")}
        self.deals: dict[str, Json] = {
            "18273645": flat_deal("18273645", "Acme Pilot", contacts=["5512"], companies=["88120"])
        }

    def fetch(self, asked: Asked) -> str:
        self.asked.append(asked)
        if asked.method == "POST" and asked.url.endswith("/contacts/search"):
            return json.dumps(
                {
                    "total": 1,
                    "results": [self.contacts["5512"]],
                    "paging": {"next": {"after": None}},
                }
            )
        if asked.method == "GET" and asked.url.endswith("/contacts/5512"):
            return json.dumps(self.contacts["5512"])
        if asked.method == "PATCH" and asked.url.endswith("/contacts/5512"):
            props = json_object((json_object(asked.body) or {}).get("properties")) or {}
            self.contacts["5512"] = {**self.contacts["5512"], **props}
            return json.dumps(self.contacts["5512"])
        if asked.method == "GET" and asked.url.endswith("/deals"):
            return json.dumps({"results": list(self.deals.values())})
        if asked.method == "POST" and asked.url.endswith("/notes"):
            return json.dumps({"id": "990001", "properties": {"engagement_type": "NOTE"}})
        return json.dumps(
            {"error": {"code": 404, "message": f"Unhandled {asked.method} {asked.url}"}}
        )

    def score(self) -> Json:
        return {"partial_credit": 1.0, "passed": True, "assertions": []}


def test_connect_hubspot_and_atlas_client_work_end_to_end_through_bench_transport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", vault_key())
    world = _StandInHubSpotWorld()
    fake = FakeHubSpot(lambda: NOW)
    bench = BenchTransport(fake, world, [HubSpot(USER)])
    provider = Provider(fake.provider().app, httpx.AsyncClient(transport=bench))
    app = create_app(
        openai=FakeOpenAI().client(),
        clock=lambda: NOW,
        providers=Providers(provider),
        learn_your_voice=False,
        look_every=0.05,
    )

    with (
        rep_client(app) as desktop,
        desktop.websocket_connect("/ws") as socket,
        browser_beside(desktop) as browser,
    ):
        rpc = Rpc(socket)
        connect_hubspot(rpc, browser, fake, USER)
        [connection] = rpc.call("connection.list")["connections"]
        assert connection["provider"] == "hubspot"
        assert connection["address"] == USER
        assert connection["state"] == "connected"

    bench.on = True
    tokens = load_tokens(connection["id"])
    assert tokens is not None

    async def exercise_client() -> None:
        async with httpx.AsyncClient(transport=bench) as http:
            ids = await hs_client.contacts_by_email(http, tokens.access_token, "priya@acme.com")
            assert ids == ["5512"]
            read = await hs_client.batch_read(
                http, tokens.access_token, "contacts", ["5512"], properties=("email", "phone")
            )
            assert read[0]["properties"]["email"] == "priya@acme.com"
            stages = await hs_client.deal_stages(http, tokens.access_token)
            assert stages["closedwon"].closed is True
            linked = await hs_client.associations(
                http, tokens.access_token, "deals", "contacts", ["18273645"]
            )
            assert linked == {"18273645": ("5512",)}
            tz = await hs_client.time_zone(http, tokens.access_token)
            assert tz == ZoneInfo("UTC")
            owner = await hs_client.owner_name(http, tokens.access_token, BENCH_OWNER_ID)
            assert owner == "Bench User"
            updated = await hs_client.update(
                http, tokens.access_token, "contacts", "5512", {"phone": "+1-555-9999"}
            )
            assert updated["properties"]["phone"] == "+1-555-9999"
            note = await hs_client.create(
                http,
                tokens.access_token,
                "notes",
                {"properties": {"hs_note_body": "Followed up"}},
            )
            assert note["id"] == "990001"
            refreshed = await hs_client.refresh(
                fake.provider().app, http, tokens, now=NOW.timestamp()
            )
            assert refreshed.access_token != tokens.access_token

    asyncio.run(exercise_client())
    assert not [c for c in bench.calls if c.status >= 400]
    assert os.environ["ATLAS_HOME"] == str(tmp_path)
