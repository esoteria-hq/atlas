"""The fake HubSpot answers the dated paths HubSpot's published catalogue calls
(`/crm/objects/<date>/<object>/…`) as it answers the undated ones: a failure set with `fail`
answers their searches too, and their writes are changes like any other (`writes`,
`refuse_changes`)."""

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx

from tests.fakes.fake_hubspot import FakeHubSpot, HubSpotUser
from tests.fakes.hubspot_crm import deal

NOW = datetime(2026, 10, 9, 15, tzinfo=UTC)
MAYA = HubSpotUser("301", 9001, "maya@northwind.io", "Maya", "Chen")
DEALS = "/crm/objects/2026-09/0-3"
SEARCH = {"query": "Acme", "properties": ["dealname", "amount"], "limit": 10}


def _fake() -> FakeHubSpot:
    fake = FakeHubSpot(lambda: NOW)
    fake.crm.add(deal("18273645", "Acme expansion", "contractsent", modified=NOW, amount="4213"))
    return fake


def _call(fake: FakeHubSpot, method: str, path: str, body: Any = None) -> httpx.Response:
    token = fake.signed_in(MAYA).access_token

    async def call() -> httpx.Response:
        async with httpx.AsyncClient(transport=fake, base_url="https://api.hubapi.com") as client:
            headers = {"Authorization": f"Bearer {token}"}
            return await client.request(method, path, json=body, headers=headers)

    return asyncio.run(call())


def test_a_failure_answers_a_dated_search_as_it_answers_an_undated_one() -> None:
    fake = _fake()
    fake.fail("deals", 502)

    assert _call(fake, "POST", f"{DEALS}/search", SEARCH).status_code == 502
    assert _call(fake, "POST", "/crm/v3/objects/deals/search", SEARCH).status_code == 502


def test_a_dated_search_and_read_find_the_record_and_count_as_searches() -> None:
    fake = _fake()

    found = _call(fake, "POST", f"{DEALS}/search", SEARCH).json()
    read = _call(fake, "GET", f"{DEALS}/18273645?properties=amount").json()

    assert [each["id"] for each in found["results"]] == ["18273645"]
    assert read["properties"]["amount"] == "4213"
    assert fake.searches("deals") == [SEARCH]


def test_a_dated_update_and_create_are_changes() -> None:
    fake = _fake()

    updated = _call(fake, "PATCH", f"{DEALS}/18273645", {"properties": {"amount": "5000"}})
    made = _call(fake, "POST", "/crm/objects/2026-09/notes", {"properties": {"hs_note_body": "Hi"}})

    assert (updated.status_code, made.status_code) == (200, 201)
    assert [(each.method, each.url.path) for each in fake.writes] == [
        ("PATCH", f"{DEALS}/18273645"),
        ("POST", "/crm/objects/2026-09/notes"),
    ]
    read = _call(fake, "GET", f"{DEALS}/18273645?properties=amount").json()
    assert read["properties"]["amount"] == "5000"


def test_a_refusal_refuses_a_dated_change() -> None:
    fake = _fake()
    fake.refuse_changes("Amount must be positive.")

    refused = _call(fake, "PATCH", f"{DEALS}/18273645", {"properties": {"amount": "-1"}})

    assert refused.status_code == 400
    assert refused.json()["message"] == "Amount must be positive."
