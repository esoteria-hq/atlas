"""Pipedrive's searches ask for at most the 100 a page it answers, however many are wanted."""

from datetime import UTC, datetime

import httpx
import pytest

from atlas.integrations import pipedrive
from atlas.integrations.oauth import bearer
from tests.fakes.clock import MovableClock
from tests.fakes.fake_pipedrive import FakePipedrive, PipedriveUser
from tests.fakes.pipedrive_crm import organization, person

_WHEN = datetime(2026, 10, 2, 9, 0, tzinfo=UTC)


@pytest.mark.anyio
async def test_asking_pipedrive_for_more_than_100_searches_for_100() -> None:
    fake = FakePipedrive(MovableClock(datetime(2026, 10, 9, 15, 0, tzinfo=UTC)))
    token = fake.signed_in(PipedriveUser(9101, "maya@northwind.io", "Maya Chen")).access_token
    auth = bearer(token)
    fake.crm.add(
        organization(4401, "Acme", owner=9101, modified=_WHEN),
        person(5101, "Priya Shah", "priya@acme.com", owner=9101, org=4401, modified=_WHEN),
    )

    async with httpx.AsyncClient(transport=fake) as http:
        persons = await pipedrive.search_persons(http, auth, fake.api_domain, "Priya", limit=500)
        organizations = await pipedrive.search_organizations(
            http, auth, fake.api_domain, "Acme", limit=500
        )

    assert [found["name"] for found in persons] == ["Priya Shah"]
    assert [found["name"] for found in organizations] == ["Acme"]
    assert [search["limit"] for search in fake.searches] == ["100"]
    assert [search["limit"] for search in fake.organization_searches] == ["100"]
