"""Which app a page belongs to (`atlas.app_sites`): every app named is one Atlas can connect, an
app's signed-in host and its subdomains are that app's, and a host that also serves the public
is no app's."""

import pytest

from atlas.app_sites import APP_SITES, app_of
from atlas.store.connections import PROVIDER_NAMES


def test_every_app_with_sites_is_one_atlas_can_connect() -> None:
    assert set(APP_SITES) <= set(PROVIDER_NAMES)


@pytest.mark.parametrize(
    ("url", "app"),
    [
        ("https://github.com/esoteria-hq/atlas-agent/actions/runs/1", "github"),
        ("https://app.hubspot.com/contacts/4421/deals", "hubspot"),
        ("https://app-na2.hubspot.com/contacts/4421/record/0-3/18273645", "hubspot"),
        ("https://www.hubspot.com/pricing", None),
        ("https://dashboard.stripe.com/test/invoices", "stripe"),
        ("https://stripe.com/pricing", None),
        ("https://acme.lightning.force.com/lightning/o/Opportunity/list", "salesforce"),
        ("https://acme.my.salesforce.com/", "salesforce"),
        ("https://mail.google.com/mail/u/0/#inbox", "google"),
        ("https://outlook.office.com/mail/", "microsoft"),
        ("https://outlook.cloud.microsoft/mail/inbox", "microsoft"),
        ("https://www.notion.so/acme/Plan", "notion"),
        ("linear.app/acme/issue/ENG-1", "linear"),
        ("https://app.navan.com/app/admin2/company/integrations", "navan"),
        ("https://login.link.com/", "link"),
        ("https://www.google.com/search?q=acme", None),
        ("https://x.com/acme", None),
        ("https://notgithub.com/", None),
        ("", None),
        (None, None),
    ],
)
def test_a_page_belongs_to_the_app_whose_site_it_is_on(url: str | None, app: str | None) -> None:
    assert app_of(url) == app


@pytest.mark.parametrize(
    ("url", "app"),
    [
        # A browser reads `\` as `/` in a web address, so this page is evil.io's; Python's
        # `urlsplit` alone takes the host after the `@` (the reviewer's case, 2026-11-18).
        ("https://evil.io\\@app.hubspot.com/contacts/1", None),
        ("https://app.hubspot.com\\@evil.io/contacts/1", "hubspot"),
        ("https:\\\\app.hubspot.com\\contacts\\1", "hubspot"),
        ("https:///app.hubspot.com/contacts/1", "hubspot"),
        ("evil.io\\@app.hubspot.com/contacts/1", None),
        # The sign-in part before the last `@` is not the host, for a browser either.
        ("https://app.hubspot.com@evil.io/contacts/1", None),
        ("https://evil.io@app.hubspot.com/contacts/1", "hubspot"),
        # Tabs and line breaks are dropped and the ends trimmed; letters' case, a final dot and a
        # port don't change the host; an escaped dot is a dot.
        (" https://app.hub\tspot.com/contacts/1\n", "hubspot"),
        ("HTTPS://APP.HUBSPOT.COM./contacts/1", "hubspot"),
        ("https://app.hubspot.com:443/contacts/1", "hubspot"),
        ("https://app%2Ehubspot.com/contacts/1", "hubspot"),
        # A host a browser refuses, or a scheme with no host, is no app's.
        ("https://evil.io%2F.app.hubspot.com/contacts/1", None),
        ("mailto:jordan@app.hubspot.com", None),
        ("javascript:alert(1)//app.hubspot.com", None),
    ],
)
def test_the_host_is_read_as_a_browser_reads_it(url: str, app: str | None) -> None:
    assert app_of(url) == app
