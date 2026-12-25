"""The fake providers every test directory sees (loaded by `tests/conftest.py`): the movable clock
they run on, one fixture per fake (Google, Microsoft, Slack, the CRMs, Apollo, Instantly, Clay,
the finance apps and the apps of the apps table, by shelf), and `fake_providers`, every fake's
provider by its id, which the engine under test is built from (`tests/api/conftest.client`). A
test takes the fake it drives by name; a test module or directory may define its own `clock`."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from atlas.integrations.providers import Provider
    from tests.fakes.clock import MovableClock
    from tests.fakes.fake_apollo import FakeApollo
    from tests.fakes.fake_brex import FakeBrex
    from tests.fakes.fake_clay import FakeClay
    from tests.fakes.fake_expensify import FakeExpensify
    from tests.fakes.fake_google import FakeGoogle
    from tests.fakes.fake_hubspot import FakeHubSpot
    from tests.fakes.fake_instantly import FakeInstantly
    from tests.fakes.fake_link import FakeLink
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor
    from tests.fakes.fake_mercury import FakeMercury
    from tests.fakes.fake_microsoft import FakeMicrosoft
    from tests.fakes.fake_navan import FakeNavan
    from tests.fakes.fake_pipedrive import FakePipedrive
    from tests.fakes.fake_quickbooks import FakeQuickBooks
    from tests.fakes.fake_ramp import FakeRamp
    from tests.fakes.fake_rest_vendor import FakeRestVendor
    from tests.fakes.fake_salesforce import FakeSalesforce
    from tests.fakes.fake_slack import FakeSlack
    from tests.fakes.fake_stripe import FakeStripe
    from tests.fakes.fake_xero import FakeXero


@pytest.fixture
def clock() -> MovableClock:
    from tests.fakes.clock import MovableClock

    return MovableClock(datetime(2026, 10, 9, 15, 0, tzinfo=UTC))


@pytest.fixture
def fake_google(clock: MovableClock) -> FakeGoogle:
    from tests.fakes.fake_google import FakeGoogle

    return FakeGoogle(clock)


@pytest.fixture
def fake_microsoft(clock: MovableClock) -> FakeMicrosoft:
    from tests.fakes.fake_microsoft import FakeMicrosoft

    return FakeMicrosoft(clock)


@pytest.fixture
def fake_slack(clock: MovableClock) -> FakeSlack:
    from tests.fakes.fake_slack import FakeSlack

    return FakeSlack(clock)


@pytest.fixture
def fake_apollo(clock: MovableClock) -> FakeApollo:
    from tests.fakes.fake_apollo import FakeApollo

    return FakeApollo(clock)


@pytest.fixture
def fake_brex(clock: MovableClock) -> FakeBrex:
    from tests.fakes.fake_brex import FakeBrex

    return FakeBrex(clock)


@pytest.fixture
def fake_mercury(clock: MovableClock) -> FakeMercury:
    from tests.fakes.fake_mercury import FakeMercury

    return FakeMercury(clock)


@pytest.fixture
def fake_expensify(clock: MovableClock) -> FakeExpensify:
    from tests.fakes.fake_expensify import FakeExpensify

    return FakeExpensify(clock)


@pytest.fixture
def fake_navan(clock: MovableClock) -> FakeNavan:
    from tests.fakes.fake_navan import FakeNavan

    return FakeNavan(clock)


@pytest.fixture
def fake_ramp(clock: MovableClock) -> FakeRamp:
    from tests.fakes.fake_ramp import FakeRamp

    return FakeRamp(clock)


@pytest.fixture
def fake_stripe(clock: MovableClock, request: pytest.FixtureRequest) -> FakeStripe:
    """Stripe, with Esoteria's Stripe App in the key file unless the test passes False."""
    from tests.fakes.fake_stripe import FakeStripe

    return FakeStripe(clock, app=getattr(request, "param", True))


@pytest.fixture
def fake_quickbooks(clock: MovableClock, request: pytest.FixtureRequest) -> FakeQuickBooks:
    """QuickBooks, with Esoteria's Intuit app in the key file unless the test passes False."""
    from tests.fakes.fake_quickbooks import FakeQuickBooks

    return FakeQuickBooks(clock, app=getattr(request, "param", True))


@pytest.fixture
def fake_link(clock: MovableClock, request: pytest.FixtureRequest) -> FakeLink:
    """Link, with Esoteria's Link client in the key file unless the test passes False."""
    from tests.fakes.fake_link import FakeLink

    return FakeLink(clock, app=getattr(request, "param", True))


@pytest.fixture
def fake_xero(clock: MovableClock, request: pytest.FixtureRequest) -> FakeXero:
    """Xero, with Esoteria's Xero app in the key file unless the test passes False."""
    from tests.fakes.fake_xero import FakeXero

    return FakeXero(clock, app=getattr(request, "param", True))


@pytest.fixture
def fake_hunter(clock: MovableClock) -> FakeMcpVendor:
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor
    from tests.fakes.mcp_vendors import HUNTER

    return FakeMcpVendor(clock, HUNTER)


@pytest.fixture
def fake_crm_apps(clock: MovableClock) -> dict[str, FakeMcpVendor]:
    """Attio, Close, folk, Streak, Day.ai and Affinity, the CRMs that sign in through their MCP
    servers, by app id."""
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor
    from tests.fakes.mcp_vendors import AFFINITY, ATTIO, CLOSE, DAYAI, FOLK, STREAK

    crms = (ATTIO, CLOSE, FOLK, STREAK, DAYAI, AFFINITY)
    return {vendor.app: FakeMcpVendor(clock, vendor) for vendor in crms}


@pytest.fixture
def fake_prospecting_apps(clock: MovableClock) -> dict[str, FakeMcpVendor]:
    """Prospeo, RocketReach, Anymail Finder, Findymail, Lusha, LeadMagic, Dropcontact, Bouncer,
    TheirStack, Store Leads and Explorium, the finders and research apps besides Hunter that sign
    in through their MCP servers, and SignalHire, reached through its MCP server with a key, by app
    id."""
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor
    from tests.fakes.mcp_prospecting_vendors import PROSPECTING_VENDORS

    return {vendor.app: FakeMcpVendor(clock, vendor) for vendor in PROSPECTING_VENDORS}


@pytest.fixture
def fake_vendor_mcp_apps(clock: MovableClock) -> dict[str, FakeMcpVendor]:
    """The apps switched on among the 13 reached through their own MCP servers, by app id:
    Atlassian, Asana, Dropbox and Canva (each one's provider holding Esoteria's client, as a server
    whose key file holds it does), monday, ClickUp, Todoist, Airtable, Calendly, Gamma and Miro."""
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor
    from tests.fakes.vendor_mcp_apps import VENDOR_MCP_VENDORS

    return {vendor.app: FakeMcpVendor(clock, vendor) for vendor in VENDOR_MCP_VENDORS}


@pytest.fixture
def fake_api_apps(clock: MovableClock) -> dict[str, FakeRestVendor]:
    """The apps reached through their own APIs, by app id: Copper and Tomba, signing in (Copper's
    provider holds Esoteria's client, as a server whose key file holds it does), and Nutshell,
    Icypeas, FullEnrich, ZeroBounce, Coresignal and Smartlead, taking the keys each test gives
    them."""
    from tests.fakes.fake_rest_vendor import FakeRestVendor
    from tests.fakes.rest_vendors import API_VENDORS

    return {vendor.app: FakeRestVendor(clock, vendor) for vendor in API_VENDORS}


@pytest.fixture
def fake_n8n(clock: MovableClock) -> dict[str, FakeMcpVendor]:
    """Two users' n8n, each at its own address (n8n's cloud, and a company's own), by that
    address."""
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor
    from tests.fakes.mcp_own_address_vendors import N8N_ACME, N8N_GLOBEX, n8n_at

    return {instance: FakeMcpVendor(clock, n8n_at(instance)) for instance in (N8N_ACME, N8N_GLOBEX)}


@pytest.fixture
def fake_activecampaign(clock: MovableClock) -> FakeMcpVendor:
    """A user's ActiveCampaign account, at the MCP server address its Settings show."""
    from tests.fakes.fake_mcp_vendor import FakeMcpVendor
    from tests.fakes.mcp_own_address_vendors import ACTIVECAMPAIGN

    return FakeMcpVendor(clock, ACTIVECAMPAIGN)


@pytest.fixture
def fake_instantly() -> FakeInstantly:
    from tests.fakes.fake_instantly import FakeInstantly

    return FakeInstantly()


@pytest.fixture
def fake_clay() -> FakeClay:
    from tests.fakes.fake_clay import FakeClay

    return FakeClay()


@pytest.fixture
def fake_hubspot(clock: MovableClock) -> FakeHubSpot:
    from tests.fakes.fake_hubspot import FakeHubSpot

    return FakeHubSpot(clock)


@pytest.fixture
def fake_salesforce(clock: MovableClock) -> FakeSalesforce:
    from tests.fakes.fake_salesforce import FakeSalesforce

    return FakeSalesforce(clock)


@pytest.fixture
def fake_pipedrive(clock: MovableClock) -> FakePipedrive:
    from tests.fakes.fake_pipedrive import FakePipedrive

    return FakePipedrive(clock)


@pytest.fixture
def fake_providers(
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
    fake_slack: FakeSlack,
    fake_hubspot: FakeHubSpot,
    fake_salesforce: FakeSalesforce,
    fake_pipedrive: FakePipedrive,
    fake_apollo: FakeApollo,
    fake_instantly: FakeInstantly,
    fake_clay: FakeClay,
    fake_brex: FakeBrex,
    fake_mercury: FakeMercury,
    fake_expensify: FakeExpensify,
    fake_navan: FakeNavan,
    fake_ramp: FakeRamp,
    fake_stripe: FakeStripe,
    fake_quickbooks: FakeQuickBooks,
    fake_xero: FakeXero,
    fake_link: FakeLink,
    fake_hunter: FakeMcpVendor,
    fake_crm_apps: dict[str, FakeMcpVendor],
    fake_prospecting_apps: dict[str, FakeMcpVendor],
    fake_vendor_mcp_apps: dict[str, FakeMcpVendor],
    fake_n8n: dict[str, FakeMcpVendor],
    fake_activecampaign: FakeMcpVendor,
    fake_api_apps: dict[str, FakeRestVendor],
) -> dict[str, Provider]:
    """Every fake's provider, by its id: each native connector's fake, and each app's (the two at
    the user's own address, n8n and ActiveCampaign, one provider each for all their addresses).
    Named here, not looked up, so a test parametrizing a fake (`fake_stripe` without Esoteria's
    app) reaches the engine's."""
    from tests.fakes.mcp_own_address_vendors import own_address_provider

    made = [
        *(
            fake.provider()
            for fake in (
                fake_google,
                fake_microsoft,
                fake_slack,
                fake_hubspot,
                fake_salesforce,
                fake_pipedrive,
                fake_apollo,
                fake_instantly,
                fake_clay,
                fake_brex,
                fake_mercury,
                fake_expensify,
                fake_navan,
                fake_ramp,
                fake_stripe,
                fake_quickbooks,
                fake_xero,
                fake_link,
                fake_hunter,
            )
        ),
        *(
            fake.provider()
            for fakes in (fake_crm_apps, fake_prospecting_apps, fake_vendor_mcp_apps, fake_api_apps)
            for fake in fakes.values()
        ),
        own_address_provider("n8n", fake_n8n.values()),
        own_address_provider("activecampaign", [fake_activecampaign]),
    ]
    return {provider.app.provider: provider for provider in made}
