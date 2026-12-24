"""Reaching built-in connections: every provider the wire names can be connected and reached through
its own clients and named to the model, unless it is an app switched off."""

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
    wire = tuple(
        p
        for p in dict.fromkeys(get_args(Provider.__value__) + get_args(KeyProvider.__value__))
        if p != "custom_mcp"
    )
    for made, provider in enumerate(wire):
        save_connection(
            database,
            provider=provider,
            address=f"user@{provider}.test",
            name="User",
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
        "user@dataverse.test (Microsoft Dataverse), user@zoho_books.test (Zoho Books),"
        " user@zoho_crm.test (Zoho CRM), user@zoho_desk.test (Zoho Desk), "
        "user@google.test (Google), user@microsoft.test (Microsoft), user@slack.test (Slack),"
        " user@notion.test (Notion), user@linear.test (Linear), user@figma.test (Figma),"
        " user@hubspot.test (HubSpot),"
        " user@salesforce.test (Salesforce), user@pipedrive.test (Pipedrive),"
        " user@github.test (GitHub), user@apollo.test (Apollo), user@reddit.test (Reddit),"
        " user@attio.test (Attio), user@close.test (Close), user@folk.test (folk),"
        " user@streak.test (Streak), user@activecampaign.test (ActiveCampaign),"
        " user@copper.test (Copper), user@hunter.test (Hunter),"
        " user@prospeo.test (Prospeo), user@rocketreach.test (RocketReach),"
        " user@anymailfinder.test (Anymail Finder), user@findymail.test (Findymail),"
        " user@tomba.test (Tomba), user@theirstack.test (TheirStack),"
        " user@storeleads.test (Store Leads), user@monid.test (Monid), user@treg.test (Treg),"
        " user@n8n.test (n8n),"
        " user@calendly.test (Calendly), user@fireflies.test (Fireflies),"
        " user@dropbox.test (Dropbox), user@gamma.test (Gamma), user@canva.test (Canva),"
        " user@miro.test (Miro),"
        " user@atlassian.test (Atlassian),"
        " user@asana.test (Asana), user@monday.test (monday.com), user@clickup.test (ClickUp),"
        " user@todoist.test (Todoist), user@airtable.test (Airtable), user@brex.test (Brex),"
        " user@mercury.test (Mercury), user@expensify.test (Expensify),"
        " user@navan.test (Navan), user@ramp.test (Ramp), user@stripe.test (Stripe),"
        " user@link.test (Link), user@quickbooks.test (QuickBooks), user@xero.test (Xero),"
        " user@gusto.test (Gusto), user@docusign.test (DocuSign), user@x.test (X),"
        " user@linkedin_publish.test (LinkedIn Publishing),"
        " user@exa.test (Exa), user@apify.test (Apify), user@bright_data.test (Bright Data),"
        " user@agentmail.test (AgentMail), user@twilio.test (Twilio),"
        " user@whatsapp_business.test (WhatsApp Business), user@glean.test (Glean),"
        " user@firecrawl.test (Firecrawl), user@mailgun.test (Mailgun),"
        " user@instantly.test (Instantly),"
        " user@clay.test (Clay), user@scrapecreators.test (ScrapeCreators),"
        " user@youtube.test (YouTube Data API), user@x_official.test (X official),"
        " user@xquik.test (Xquik), user@nutshell.test (Nutshell), user@icypeas.test (Icypeas),"
        " user@blitz.test (Blitz), user@signalhire.test (SignalHire),"
        " user@coresignal.test (Coresignal), user@okta.test (Okta),"
        " user@datadog.test (Datadog), user@pagerduty.test (PagerDuty),"
        " user@aws.test (AWS), user@intercom.test (Intercom),"
        " user@bigquery.test (BigQuery), user@snowflake.test (Snowflake),"
        " user@shopify.test (Shopify), user@google_analytics.test (Google Analytics),"
        " user@google_search_console.test (Google Search Console),"
        " user@google_ads.test (Google Ads), user@meta_ads.test (Meta Ads),"
        " user@square.test (Square), user@instagram.test (Instagram),"
        " user@plaid.test (Plaid), user@mixpanel.test (Mixpanel),"
        " user@box.test (Box), user@zoom.test (Zoom), user@workday.test (Workday)"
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


async def test_an_account_named_by_its_connection_id_is_reached_only_when_in_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hold_clients(monkeypatch)
    database = connect()
    google = save_connection(
        database, provider="google", address="jordan@acme.test", name="Jordan", scopes=(), now=1.0
    )
    microsoft = save_connection(
        database,
        provider="microsoft",
        address="jordan@acme.test",
        name="Jordan",
        scopes=(),
        now=2.0,
    )
    providers = providers_from_config()
    using = Using(database, providers, lambda: NOW)
    narrowed = Using(database, providers, lambda: NOW, connection_ids=frozenset({google.id}))

    found_google = reach_for(using, google.id, "mail")
    found_microsoft = reach_for(using, microsoft.id, "mail")
    with pytest.raises(NotConnected):
        reach_for(narrowed, microsoft.id, "mail")
    await providers.aclose()

    assert found_google.connection.id == google.id
    assert found_microsoft.connection.id == microsoft.id


async def test_reach_records_sign_out_reason_and_repeat_google_guidance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.connections.reach import reach_by_id
    from atlas.integrations.errors import ProviderError
    from atlas.integrations.sign_out_reasons import GOOGLE_SECURITY_CHECKUP_URL
    from atlas.integrations.tokens import Tokens, save_tokens
    from atlas.store.connections import find_connection, mark_needs_reconnect

    hold_clients(monkeypatch)
    database = connect()
    day = 86400.0
    first = save_connection(
        database, provider="google", address="maya@acme.test", name="Maya", scopes=(), now=1000.0
    )
    mark_needs_reconnect(database, first, "Google revoked it.", reason="revoked", now=1000.0 + day)
    second = save_connection(
        database,
        provider="google",
        address="maya@acme.test",
        name="Maya",
        scopes=(),
        now=1000.0 + 2 * day,
    )
    save_tokens(second.id, Tokens("tok", "ref", 1000.0 + 10 * day, ()))
    providers = providers_from_config()
    using = Using(database, providers, lambda: datetime.fromtimestamp(1000.0 + 3 * day, UTC))
    reach = reach_by_id(using, second.id)
    assert reach is not None

    async def revoked(_token: str) -> None:
        raise ProviderError(
            "needs_reconnect",
            "Google revoked Atlas's sign-in. Reconnect to restore access.",
            sign_out_reason="revoked",
        )

    with pytest.raises(ProviderError) as exc:
        await reach.call(revoked)
    await providers.aclose()

    assert exc.value.sign_out_reason == "revoked"
    assert GOOGLE_SECURITY_CHECKUP_URL in str(exc.value)
    stored = find_connection(database, second.id)
    assert stored is not None and stored.sign_out_reason == "revoked"


async def test_reach_records_blocked_scopes_on_403_not_allowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.connections.reach import reach_by_id
    from atlas.integrations.errors import ProviderError
    from atlas.integrations.tokens import Tokens, save_tokens
    from atlas.store.connections import find_connection

    hold_clients(monkeypatch)
    database = connect()
    saved = save_connection(
        database,
        provider="google",
        address="maya@acme.test",
        name="Maya",
        scopes=("openid", "https://www.googleapis.com/auth/gmail.modify"),
        now=100.0,
    )
    save_tokens(saved.id, Tokens("tok", "ref", NOW.timestamp() + 3600, saved.scopes))
    providers = providers_from_config()
    reach = reach_by_id(Using(database, providers, lambda: NOW), saved.id)
    assert reach is not None

    async def denied(_token: str) -> None:
        raise ProviderError(
            "not_allowed", "The user didn't allow Atlas this in Google.", status=403
        )

    with pytest.raises(ProviderError) as exc:
        await reach.call(denied)
    await providers.aclose()

    assert "did not grant" in str(exc.value)
    assert "Connectors settings" in str(exc.value)
    updated = find_connection(database, saved.id)
    assert updated is not None
    assert "https://www.googleapis.com/auth/calendar" in updated.blocked_scopes
