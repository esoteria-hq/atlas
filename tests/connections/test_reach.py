"""Reaching built-in connections: every provider the wire names can be connected and reached
through its own clients and named to the model, unless it is an app switched off.
A kind of work reaches only the providers that do it."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import get_args

import pytest

from atlas import apps, paths
from atlas.api.contracts.connections import KeyProvider, Provider
from atlas.connections.reach import NotConnected, Using, described, reach_for, reachable
from atlas.integrations.providers import providers_from_config
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.fakes.fake_reddit_research import configure
from tests.fakes.key_file import hold_clients

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)


async def test_builtin_wire_providers_can_be_connected_and_reached_unless_switched_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hold_clients(monkeypatch)
    configure()
    paths.config_file().write_text(
        paths.config_file().read_text().replace("approved-app", "reddit_client_id-value")
    )
    database = connect()
    # Stripe is in both: one provider, connected by a sign-in or a key.
    wire = tuple(
        p
        for p in dict.fromkeys(get_args(Provider.__value__) + get_args(KeyProvider.__value__))
        if p != "custom_mcp"
    )
    for made, provider in enumerate(wire):
        save_connection(
            database,
            provider=provider,
            address=f"rep@{provider}.test",
            name="Rep",
            scopes=(),
            now=float(made),
        )
    providers = providers_from_config()

    using = Using(database, providers, lambda: NOW)
    reaches, mail = reachable(using), reachable(using, "mail")
    await providers.aclose()

    assert [reach.connection.provider for reach in reaches] == [
        provider for provider in wire if apps.switched_off(provider) is None
    ]
    assert [reach.product("mail") for reach in mail] == ["Gmail", "Outlook"]
    assert described(reaches) == (
        "rep@dataverse.test (Microsoft Dataverse), rep@zoho_books.test (Zoho Books),"
        " rep@zoho_crm.test (Zoho CRM), rep@zoho_desk.test (Zoho Desk), "
        "rep@google.test (Google), rep@microsoft.test (Microsoft), rep@slack.test (Slack),"
        " rep@notion.test (Notion), rep@linear.test (Linear), rep@figma.test (Figma),"
        " rep@hubspot.test (HubSpot),"
        " rep@salesforce.test (Salesforce), rep@pipedrive.test (Pipedrive),"
        " rep@github.test (GitHub), rep@apollo.test (Apollo), rep@reddit.test (Reddit),"
        " rep@attio.test (Attio), rep@close.test (Close), rep@folk.test (folk),"
        " rep@streak.test (Streak), rep@copper.test (Copper), rep@hunter.test (Hunter),"
        " rep@prospeo.test (Prospeo), rep@rocketreach.test (RocketReach),"
        " rep@anymailfinder.test (Anymail Finder), rep@findymail.test (Findymail),"
        " rep@tomba.test (Tomba), rep@theirstack.test (TheirStack),"
        " rep@storeleads.test (Store Leads), rep@n8n.test (n8n), rep@calendly.test (Calendly),"
        " rep@dropbox.test (Dropbox), rep@gamma.test (Gamma), rep@canva.test (Canva),"
        " rep@miro.test (Miro),"
        " rep@atlassian.test (Atlassian),"
        " rep@asana.test (Asana), rep@monday.test (monday.com), rep@clickup.test (ClickUp),"
        " rep@todoist.test (Todoist), rep@airtable.test (Airtable), rep@brex.test (Brex),"
        " rep@mercury.test (Mercury), rep@expensify.test (Expensify),"
        " rep@navan.test (Navan), rep@ramp.test (Ramp), rep@stripe.test (Stripe),"
        " rep@link.test (Link), rep@quickbooks.test (QuickBooks), rep@xero.test (Xero),"
        " rep@exa.test (Exa), rep@apify.test (Apify), rep@bright_data.test (Bright Data),"
        " rep@agentmail.test (AgentMail), rep@twilio.test (Twilio),"
        " rep@whatsapp_business.test (WhatsApp Business), rep@glean.test (Glean),"
        " rep@firecrawl.test (Firecrawl), rep@mailgun.test (Mailgun),"
        " rep@instantly.test (Instantly),"
        " rep@clay.test (Clay), rep@scrapecreators.test (ScrapeCreators),"
        " rep@youtube.test (YouTube Data API), rep@x_official.test (X official),"
        " rep@xquik.test (Xquik), rep@nutshell.test (Nutshell), rep@icypeas.test (Icypeas),"
        " rep@signalhire.test (SignalHire), rep@coresignal.test (Coresignal)"
    )


async def test_a_connection_to_an_app_switched_off_is_never_reached_though_made_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = connect()
    save_connection(
        database, provider="hunter", address="rep@hunter.test", name="Rep", scopes=(), now=1.0
    )
    hunter = apps.app_named("hunter")
    assert hunter is not None
    monkeypatch.setattr(apps, "APPS", (replace(hunter, switched_off="Not allowed yet."),))
    providers = providers_from_config()

    using = Using(database, providers, lambda: NOW)
    reaches, its_work = reachable(using), reachable(using, "apps")
    await providers.aclose()

    assert (reaches, its_work) == ([], [])


async def test_an_account_named_as_the_connected_list_reads_it_is_reached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hold_clients(monkeypatch)
    database = connect()
    save_connection(
        database, provider="google", address="jordan@acme.test", name="Jordan", scopes=(), now=1.0
    )
    save_connection(
        database,
        provider="microsoft",
        address="jordan@acme.test",
        name="Jordan",
        scopes=(),
        now=2.0,
    )
    providers = providers_from_config()
    using = Using(database, providers, lambda: NOW)

    as_listed = [reach_for(using, said, "mail") for said in described(reachable(using)).split(", ")]
    bare = reach_for(using, " Jordan@Acme.test ", "mail")
    with pytest.raises(NotConnected) as other_provider:
        reach_for(using, "jordan@acme.test (Slack)", "mail")
    await providers.aclose()

    assert [reach.connection.provider for reach in as_listed] == ["google", "microsoft"]
    assert bare.connection.provider == "google"
    assert "jordan@acme.test (Slack) isn't connected" in str(other_provider.value)
