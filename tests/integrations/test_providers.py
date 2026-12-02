"""The providers a server offers: each one whose OAuth client the key file holds, in the
Connectors page's order (.scratch/small-decisions/spec.md, One order for the sign-ins), and every
built-in provider the wire names but an app switched off can be one of them.
A finance provider switched off is not. An app at the rep's own address reaches only public
https hosts; the client for public addresses is made only when first wanted."""

import asyncio
from typing import Any, get_args

import httpx
import pytest

from atlas import apps, paths
from atlas.api.app import create_app
from atlas.api.contracts.connections import Provider
from atlas.integrations.providers import Providers, providers_from_config
from atlas.integrations.public_address import NotPublic
from tests.api.finance_chat import switch_finance
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_reddit_research import configure
from tests.fakes.key_file import hold_clients


def offered(fake_openai: FakeOpenAI) -> set[str]:
    """The sign-ins Settings and onboarding are offered, checked to be in the Connectors page's
    order."""
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        providers: list[str] = rpc.call("connection.list")["providers"]
        page = [connector["id"] for connector in rpc.call("connector.list")["connectors"]]
    assert providers == [name for name in page if name in providers], (
        "in the Connectors page's order"
    )
    return set(providers)


def test_a_server_whose_key_file_holds_every_client_offers_every_builtin_provider_the_wire_names(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clients(monkeypatch)
    configure()
    reddit = paths.config_file().read_text().replace("approved-app", "reddit_client_id-value")
    switch_finance(ramp=True, stripe=True, link=True, quickbooks=True, xero=True)
    paths.config_file().write_text(reddit + paths.config_file().read_text())

    providers = offered(fake_openai)

    assert providers == {
        "google",
        "microsoft",
        "slack",
        "notion",
        "linear",
        "figma",
        "hubspot",
        "salesforce",
        "pipedrive",
        "github",
        "apollo",
        "reddit",
        "attio",
        "close",
        "folk",
        "streak",
        "copper",
        "hunter",
        "prospeo",
        "rocketreach",
        "anymailfinder",
        "findymail",
        "tomba",
        "theirstack",
        "storeleads",
        "n8n",
        *("calendly", "dropbox", "gamma", "canva", "miro", "atlassian", "asana", "monday"),
        *("clickup", "todoist", "airtable"),
        "dataverse",
        "zoho_books",
        "zoho_crm",
        "zoho_desk",
        "brex",
        "mercury",
        "expensify",
        "navan",
        "ramp",
        "stripe",
        "link",
        "quickbooks",
        "xero",
    }
    # Day.ai, Affinity, ActiveCampaign, Lusha, LeadMagic, Dropcontact, Bouncer and Explorium are
    # on the wire, built, and switched off until each permits apps like Atlas.
    wire = tuple(p for p in get_args(Provider.__value__) if p != "custom_mcp")
    assert providers == {provider for provider in wire if apps.switched_off(provider) is None}
    switched_off = {"dayai", "affinity", "activecampaign", "lusha", "leadmagic", "dropcontact"}
    assert switched_off | {"bouncer", "explorium"} <= set(wire)


def test_a_provider_whose_client_secret_is_missing_is_not_offered(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clients(monkeypatch, "microsoft")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "google-id")
    monkeypatch.setenv("ATLAS_STRIPE_CLIENT_ID", "ca_esoteria")
    switch_finance(stripe=True)

    # Apollo, the apps that sign in through their MCP servers, Tomba and the finance MCP servers
    # need no client in the key file: each profile registers itself there. Copper's sign-in is
    # Esoteria's app there. Ramp is switched off until it allowlists Atlas. Stripe, switched on,
    # takes a key without Esoteria's app, but no sign-in.
    assert offered(fake_openai) == {
        "microsoft",
        "apollo",
        "attio",
        "close",
        "folk",
        "streak",
        "hunter",
        "prospeo",
        "rocketreach",
        "anymailfinder",
        "findymail",
        "tomba",
        "theirstack",
        "storeleads",
        "n8n",
        # Asana, Dropbox and Canva sign in only as the app Esoteria registers with each, whose
        # client they lack.
        *("calendly", "gamma", "miro", "atlassian", "monday", "clickup", "todoist", "airtable"),
        "brex",
        "mercury",
        "expensify",
        "navan",
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    "url",
    [
        # The server's own loopback, the cloud's metadata address, a private network, and plain
        # http to a public name.
        "https://127.0.0.1:8443/mcp-server/http",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.7/mcp-oauth/token",
        "https://localhost/mcp-server/http",
        "http://acme.app.n8n.cloud/mcp-server/http",
    ],
)
async def test_an_app_at_the_reps_own_address_sends_nothing_to_a_host_that_isnt_public(
    url: str,
) -> None:
    providers = providers_from_config()
    n8n = providers.get("n8n")
    assert n8n is not None

    try:
        with pytest.raises(NotPublic):
            await n8n.http.post(url, json={})
    finally:
        await providers.aclose()


def test_providers_make_their_public_client_only_when_it_is_first_wanted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[object] = []
    client = httpx.AsyncClient

    def counted(**options: Any) -> httpx.AsyncClient:
        made.append(options)
        return client(**options)

    monkeypatch.setattr(httpx, "AsyncClient", counted)
    providers = Providers()
    assert made == []

    first = providers.public_http

    assert providers.public_http is first
    assert len(made) == 1
    asyncio.run(providers.aclose())


def test_a_provider_the_rep_signs_in_to_is_connectable_only_once_set_up_here() -> None:
    # Live 2026-10-20 a chat's Connect card asked for HubSpot where it couldn't be signed in to.
    nothing_set_up = Providers()
    assert not nothing_set_up.connectable("hubspot")
    # One connected by a key always is, Stripe (a key where it can't sign in) included.
    assert nothing_set_up.connectable("instantly")
    assert nothing_set_up.connectable("stripe")
