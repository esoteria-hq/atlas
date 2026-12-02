"""A provider that caps a connection's requests in flight at once (Xero: five an organisation) never
has more of Atlas's in flight at once, however many reads reach it together."""

import asyncio
from datetime import UTC, datetime

import pytest

from atlas.connections.reach import Using, reachable
from atlas.crm_account import CrmAccount
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import Tokens, save_tokens
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.fakes.fake_xero import FakeXero, Organisation, XeroUser

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 10, 12, 9, 0, tzinfo=UTC)
ACME = Organisation("b1a2c3d4-0000-4000-8000-00000000acme", "Acme Ltd")
MAYA = XeroUser("xero-maya", "maya@acme.com", "Maya", "Patel")


async def test_no_more_than_five_requests_reach_a_xero_organisation_at_once() -> None:
    fake = FakeXero(lambda: NOW)
    fake.add_organisation(ACME)
    fake.add_user(MAYA, ACME.tenant_id)
    access, refresh = fake.signed_in(MAYA, ACME)
    database = connect()
    connection = save_connection(
        database,
        provider="xero",
        address=MAYA.email,
        name="Maya Patel",
        scopes=(),
        now=NOW.timestamp(),
        crm=CrmAccount(ACME.tenant_id, ACME.name, "", MAYA.sub),
    )
    save_tokens(connection.id, Tokens(access, refresh, NOW.timestamp() + 1800, ()))
    providers = Providers(fake.provider())
    [reach] = reachable(Using(database, providers, lambda: NOW), "finance")

    answers = await asyncio.gather(
        *(reach.finance().read(reach, "organisation", {}) for _ in range(8))
    )
    await providers.aclose()

    assert [answer["Name"] for answer in answers] == ["Acme Ltd"] * 8
    assert fake.most_at_once == 5
