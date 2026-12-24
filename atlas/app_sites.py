"""Which app a web page belongs to: the hosts where the user signs in to each app Atlas can connect,
by its provider id (`atlas.store.connections.PROVIDER_NAMES`). Data only; it imports nothing of
Atlas."""

import re
from urllib.parse import SplitResult, unquote, urlsplit

# Each app's hosts; a host matches itself and every subdomain of it.
APP_SITES: dict[str, tuple[str, ...]] = {
    "airtable": ("airtable.com",),
    "apollo": ("app.apollo.io",),
    "asana": ("app.asana.com",),
    "atlassian": ("atlassian.net",),
    "attio": ("app.attio.com",),
    "box": ("app.box.com", "box.com"),
    "brex": ("dashboard.brex.com",),
    "canva": ("canva.com",),
    "clickup": ("app.clickup.com",),
    "close": ("app.close.com",),
    "copper": ("app.copper.com",),
    "dropbox": ("dropbox.com",),
    "expensify": ("expensify.com",),
    "figma": ("figma.com",),
    "fireflies": ("app.fireflies.ai",),
    "folk": ("app.folk.app",),
    "aws": ("console.aws.amazon.com",),
    "bigquery": ("console.cloud.google.com",),
    "datadog": (
        "app.datadoghq.com",
        "us3.datadoghq.com",
        "us5.datadoghq.com",
        "app.datadoghq.eu",
        "ap1.datadoghq.com",
    ),
    "github": ("github.com",),
    "google": (
        "mail.google.com",
        "calendar.google.com",
        "drive.google.com",
        "docs.google.com",
        "meet.google.com",
    ),
    "google_ads": ("ads.google.com",),
    "google_analytics": ("analytics.google.com",),
    "google_search_console": ("search.google.com",),
    # HubSpot's app at each of its data-hosting locations: na1 (app.hubspot.com), eu1, na2, na3
    # and ap1.
    "hubspot": (
        "app.hubspot.com",
        "app-eu1.hubspot.com",
        "app-na2.hubspot.com",
        "app-na3.hubspot.com",
        "app-ap1.hubspot.com",
    ),
    "instantly": ("app.instantly.ai",),
    "instagram": ("instagram.com",),
    "intercom": ("app.intercom.com",),
    "linear": ("linear.app",),
    "link": ("login.link.com",),
    "mercury": ("app.mercury.com",),
    "meta_ads": ("adsmanager.facebook.com", "business.facebook.com"),
    "microsoft": (
        "outlook.office.com",
        "outlook.office365.com",
        "outlook.cloud.microsoft",
        "outlook.live.com",
        "teams.microsoft.com",
        "onedrive.live.com",
        "sharepoint.com",
    ),
    "miro": ("miro.com",),
    "mixpanel": ("mixpanel.com", "eu.mixpanel.com", "in.mixpanel.com"),
    "monday": ("monday.com",),
    "navan": ("app.navan.com", "login.navan.com"),
    "notion": ("notion.so",),
    "nutshell": ("app.nutshell.com",),
    "pagerduty": ("app.pagerduty.com", "app.eu.pagerduty.com"),
    "pipedrive": ("pipedrive.com",),
    "plaid": ("dashboard.plaid.com",),
    "quickbooks": ("app.qbo.intuit.com", "qbo.intuit.com"),
    "ramp": ("app.ramp.com",),
    "salesforce": ("salesforce.com", "force.com"),
    "shopify": ("admin.shopify.com",),
    "slack": ("slack.com",),
    "smartlead": ("app.smartlead.ai",),
    "snowflake": ("app.snowflake.com",),
    "square": ("squareup.com", "app.squareup.com"),
    "stripe": ("dashboard.stripe.com",),
    "todoist": ("app.todoist.com",),
    "workday": ("workday.com", "myworkday.com"),
    "xero": ("go.xero.com", "login.xero.com"),
    "zoom": ("zoom.us", "app.zoom.us"),
    "zoho_books": (
        "books.zoho.com",
        "books.zoho.eu",
        "books.zoho.in",
        "books.zoho.com.au",
        "books.zoho.jp",
        "books.zohocloud.ca",
        "books.zoho.com.cn",
    ),
    "zoho_crm": (
        "crm.zoho.com",
        "crm.zoho.eu",
        "crm.zoho.in",
        "crm.zoho.com.au",
        "crm.zoho.jp",
        "crm.zohocloud.ca",
        "crm.zoho.com.cn",
    ),
    "zoho_desk": (
        "desk.zoho.com",
        "desk.zoho.eu",
        "desk.zoho.in",
        "desk.zoho.com.au",
        "desk.zoho.jp",
        "desk.zohocloud.ca",
        "desk.zoho.com.cn",
        "desk.zoho.sa",
        "desk.zoho.sg",
        "desk.zoho.ae",
    ),
}


# The schemes whose addresses a browser (the WHATWG URL standard) reads with a host, `\` as `/`
# and any slashes after the colon skipped.
_WEB_SCHEMES = ("http", "https", "ws", "wss", "ftp")
_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*):")
# The ASCII a browser drops anywhere in an address (tab and line breaks), and what it trims from
# its ends (control characters and space).
_DROPPED = str.maketrans("", "", "\t\n\r")
_TRIMMED = "".join(chr(code) for code in range(0x21))
# A host name as Atlas matches one: letters, digits, dots and hyphens, once a browser decoded it.
_HOST = re.compile(r"[a-z0-9.-]+")
# Web URLs or bare hostnames mentioned in prose or instructions (never email local@host).
_URL_OR_HOST = re.compile(
    r"(?:https?://[^\s<>\"'`)\]}]+|(?<![@\w./-])(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/[^\s<>\"'`)\]}]*)?)",
    re.IGNORECASE,
)
_TRAILING_PUNCTUATION = ".,;:!?)'\"]}`>"


def as_browsed(url: str) -> SplitResult | None:
    """`url` split as a browser reads it: a web address's `\\` read as `/`, so
    `https://evil.io\\@app.hubspot.com/` is evil.io's page, as a browser opens it, not HubSpot's,
    as `urlsplit` alone reads it; an address with no scheme (`linear.app/acme`) read as a web
    one. None for an address of another scheme with no host (`mailto:`, `javascript:`), or one
    that can't be split."""
    url = url.translate(_DROPPED).strip(_TRIMMED)
    scheme = _SCHEME.match(url)
    # "app.hubspot.com:443/x" names a port, not a scheme.
    if scheme and url[scheme.end() :][:1].isdigit():
        scheme = None
    try:
        if scheme is None or scheme.group(1).lower() in _WEB_SCHEMES:
            after = url[scheme.end() :] if scheme else url
            return urlsplit("//" + after.replace("\\", "/").lstrip("/"))
        return urlsplit(url) if url[scheme.end() :].startswith("//") else None
    except ValueError:  # a bracketed host that isn't one ("http://[acme")
        return None


def host_of(url: str | None) -> str | None:
    """The host of the page at `url`, as a browser reads it (`as_browsed`): lowercase, escapes
    decoded, with no final dot; None when there is none or a browser would refuse it."""
    split = as_browsed(url) if url else None
    host = unquote(split.hostname or "").lower().removesuffix(".") if split else ""
    return host if _HOST.fullmatch(host) else None


def app_of(url: str | None) -> str | None:
    """The provider id of the app whose site `url` is on; None for any other page or none."""
    host = host_of(url)
    if host is None:
        return None
    for app, hosts in APP_SITES.items():
        if any(host == site or host.endswith(f".{site}") for site in hosts):
            return app
    return None


def apps_in_text(text: str) -> tuple[str, ...]:
    """Deduplicated provider ids for web URLs or hosts mentioned in `text`, in order of
    appearance."""
    if not text:
        return ()
    found: list[str] = []
    for match in _URL_OR_HOST.finditer(text):
        token = match.group(0).rstrip(_TRAILING_PUNCTUATION)
        if not token:
            continue
        app = app_of(token)
        if app is not None and app not in found:
            found.append(app)
    return tuple(found)
