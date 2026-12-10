"""CRM changes identify the account when two connections use the same provider: the page's CRM
link names the account its record is in."""

import json
import sqlite3
from contextlib import closing

import pytest

from atlas.crm_account import CrmAccount
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import save_tokens
from atlas.memory.store import MemoryStore
from atlas.store.connections import Connection, save_connection
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from atlas.store.sessions import create_session
from atlas.tools.crm_change import crm_change
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import ServiceContext
from tests.crm_week.hubspot import MAYA_IN_HUBSPOT, MAYAS_RECORDS
from tests.fakes.clock import MovableClock
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.tools.crm_cards import PRIYA, person


@pytest.mark.anyio
@pytest.mark.parametrize("linked", ["hubspot:2", "connection"])
async def test_a_change_goes_to_the_account_the_page_links_among_two_of_one_crm(
    fake_hubspot: FakeHubSpot, clock: MovableClock, linked: str
) -> None:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    with closing(connect()) as database:
        create_session(database, "selection", source="chat", model="fake", now=0)
        first, second = _connected(
            database, fake_hubspot, [("1", "northwind.io"), ("2", "oldco.io")]
        )
        account = second.id if linked == "connection" else linked
        _priya_in(account)
        providers = Providers(fake_hubspot.provider())
        try:
            context = ToolContext(
                "selection",
                MemoryStore(),
                database,
                clock=clock,
                services=ServiceContext(providers=providers),
            )
            args = {"record": "priya@acme.com", "changes": {"title": "VP"}}
            chosen = json.loads(await crm_change(args, context))
            elsewhere = json.loads(await crm_change({**args, "crm": first.id}, context))
        finally:
            await providers.aclose()

    assert "approval_id" in chosen
    assert elsewhere == {
        "error": f"Priya Shah isn't linked to a record in {first.id}, so there's nothing there to"
        " change. Atlas changes only records it has read from the user's CRM. Leave crm out:"
        " the record's page names its account."
    }
    assert not fake_hubspot.writes


@pytest.mark.anyio
async def test_one_account_connected_twice_names_each_and_accepts_its_connection_id(
    fake_hubspot: FakeHubSpot, clock: MovableClock
) -> None:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    with closing(connect()) as database:
        create_session(database, "selection", source="chat", model="fake", now=0)
        connections = _connected(database, fake_hubspot, [("1", "northwind.io")] * 2)
        _priya_in("hubspot:1")
        providers = Providers(fake_hubspot.provider())
        try:
            context = ToolContext(
                "selection",
                MemoryStore(),
                database,
                clock=clock,
                services=ServiceContext(providers=providers),
            )
            args = {"record": PRIYA, "changes": {"title": "VP"}}
            refused = json.loads(await crm_change(args, context))
            chosen = json.loads(await crm_change({**args, "crm": connections[0].id}, context))
        finally:
            await providers.aclose()

    assert all(c.id in refused["error"] for c in connections)
    assert "approval_id" in chosen
    assert not fake_hubspot.writes


@pytest.mark.anyio
async def test_a_crm_named_by_an_accounts_address_is_that_account_and_an_unknown_one_is_refused(
    fake_hubspot: FakeHubSpot, clock: MovableClock
) -> None:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    with closing(connect()) as database:
        create_session(database, "selection", source="chat", model="fake", now=0)
        first, second = _connected(
            database,
            fake_hubspot,
            [("1", "northwind.io"), ("2", "oldco.io")],
            addresses=["maya@northwind.io", "maya@oldco.io"],
        )
        _priya_in("hubspot:2")
        providers = Providers(fake_hubspot.provider())
        try:
            context = ToolContext(
                "selection",
                MemoryStore(),
                database,
                clock=clock,
                services=ServiceContext(providers=providers),
            )
            args = {"record": PRIYA, "changes": {"title": "VP"}}
            chosen = json.loads(await crm_change({**args, "crm": "Maya@OldCo.io"}, context))
            elsewhere = json.loads(await crm_change({**args, "crm": "maya@northwind.io"}, context))
            unknown = json.loads(await crm_change({**args, "crm": "maya@acme.com"}, context))
        finally:
            await providers.aclose()

    assert "approval_id" in chosen
    assert "isn't linked to a record in maya@northwind.io" in elsewhere["error"]
    assert "maya@acme.com" in unknown["error"]
    assert all(c.id in unknown["error"] for c in (first, second))
    assert not fake_hubspot.writes


def _priya_in(account: str) -> None:
    page = person("Priya Shah", "priya@acme.com", account, "contact:5512", "user")
    write([Change(PRIYA, page)], by="atlas", why="reading")


def _connected(
    database: sqlite3.Connection,
    fake_hubspot: FakeHubSpot,
    accounts: list[tuple[str, str]],
    *,
    addresses: list[str] | None = None,
) -> list[Connection]:
    connections: list[Connection] = []
    for n, (account_id, account_name) in enumerate(accounts):
        connection = save_connection(
            database,
            provider="hubspot",
            address=addresses[n] if addresses else "maya@northwind.io",
            name="Maya",
            scopes=(),
            now=0,
            key=f"{account_id}:{301 + n}",
            crm=CrmAccount(account_id, account_name, "", "301"),
        )
        fake_hubspot.user(MAYA_IN_HUBSPOT)
        save_tokens(connection.id, fake_hubspot.signed_in(MAYA_IN_HUBSPOT))
        connections.append(connection)
    return connections
