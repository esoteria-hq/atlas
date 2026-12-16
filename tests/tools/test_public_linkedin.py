"""Tests for unauthenticated public LinkedIn fetcher and ReadLinkedIn* fallback."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from atlas import paths
from atlas.integrations import public_linkedin
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.scrapecreators import scrapecreators_app
from atlas.integrations.tokens import save_key
from atlas.memory.store import MemoryStore
from atlas.store.connections import save_connection, save_settings
from atlas.store.db import connect
from atlas.tools import linkedin
from atlas.tools.registry import ServiceContext, ToolContext
from atlas.tools.untrusted import FROM_THE_WEB

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]

_PROFILE_HTML = """<!doctype html>
<html>
<head>
  <title>Jane Doe - VP Engineering at Acme | LinkedIn</title>
  <meta property="og:title" content="Jane Doe - VP Engineering at Acme | LinkedIn" />
  <meta content="Building reliable distributed systems in Seattle." property="og:description" />
  <meta property="og:image" content="https://media.licdn.com/dms/image/jane.jpg" />
  <meta property="og:url" content="https://www.linkedin.com/in/jane-doe" />
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "Person",
        "name": "Jane Doe",
        "jobTitle": ["VP Engineering"],
        "worksFor": [{"@type": "Organization", "name": "Acme Corp"}],
        "address": {"@type": "PostalAddress", "addressLocality": "Seattle, WA"},
        "description": "Engineering leader focused on cloud infrastructure.",
        "sameAs": "https://www.linkedin.com/in/jane-doe",
        "interactionStatistic": {
          "@type": "InteractionCounter",
          "interactionType": "https://schema.org/FollowAction",
          "userInteractionCount": 4200
        }
      }
    ]
  }
  </script>
</head>
<body><h1>Jane Doe</h1></body>
</html>"""

_COMPANY_HTML = """<!doctype html>
<html>
<head>
  <title>Acme Corp | LinkedIn</title>
  <meta property="og:title" content="Acme Corp | LinkedIn" />
  <meta
    property="og:description"
    content="Acme Corp | 12,345 followers on LinkedIn. Enterprise widgets."
  />
  <meta property="og:image" content="https://media.licdn.com/dms/image/acme.png" />
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "Organization",
    "name": "Acme Corp",
    "description": "Enterprise widgets for modern teams.",
    "url": "https://acme.example",
    "sameAs": "https://acme.example",
    "slogan": "Widgets that work",
    "address": {
      "@type": "PostalAddress",
      "addressLocality": "San Francisco",
      "addressCountry": "US"
    },
    "numberOfEmployees": {"@type": "QuantitativeValue", "value": 250}
  }
  </script>
</head>
<body><h1>Acme Corp</h1></body>
</html>"""

_AUTHWALL_HTML = """<!doctype html>
<html>
<head><title>Sign Up | LinkedIn</title></head>
<body><form class="authwall-join-form" action="/uas/login">Join LinkedIn</form></body>
</html>"""


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as db:
        yield db


@pytest.mark.parametrize(
    "bad_slug",
    [
        "",
        "   ",
        ".",
        "..",
        "../admin",
        "jane/doe",
        "jane\\doe",
        "jane..doe",
        "jane%2fdoe",
        "jane%2e%2edoe",
        "jane?trk=1",
        "jane#top",
        "jane doe",
        "https://www.linkedin.com/in/jane-doe",
        "a" * 121,
    ],
)
def test_validate_slug_rejects_invalid_and_traversal_inputs(bad_slug: str) -> None:
    with pytest.raises(ValueError, match="slug"):
        public_linkedin.validate_slug(bad_slug)


@pytest.mark.parametrize(
    "good_slug", ["jane-doe", "jane.doe_1", "jos%C3%A9-garc%C3%ADa", "a" * 120]
)
def test_validate_slug_accepts_valid_slugs(good_slug: str) -> None:
    assert public_linkedin.validate_slug(good_slug) == good_slug
    assert public_linkedin.public_url("in", good_slug) == f"https://www.linkedin.com/in/{good_slug}"
    assert (
        public_linkedin.public_url("company", good_slug)
        == f"https://www.linkedin.com/company/{good_slug}"
    )


async def test_fetch_public_profile_parses_og_title_and_jsonld_with_zero_cookies() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert "cookie" not in {k.lower() for k in request.headers}
        return httpx.Response(200, text=_PROFILE_HTML, headers={"content-type": "text/html"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        result = await public_linkedin.fetch_public_profile("jane-doe", http=http)

    assert len(seen) == 1
    assert str(seen[0].url) == "https://www.linkedin.com/in/jane-doe"
    assert result["source"] == "public_web"
    assert result["availability"] == "available"
    profile = result["profile"]
    assert profile["slug"] == "jane-doe"
    assert profile["name"] == "Jane Doe"
    assert profile["title"] == "Jane Doe - VP Engineering at Acme | LinkedIn"
    assert profile["job_title"] == "VP Engineering"
    assert profile["works_for"] == ["Acme Corp"]
    assert profile["location"] == "Seattle, WA"
    assert profile["followers"] == 4200
    assert profile["image"] == "https://media.licdn.com/dms/image/jane.jpg"
    assert "distributed systems" in profile["og_description"]


async def test_fetch_public_company_parses_og_title_and_jsonld() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://www.linkedin.com/company/acme-corp"
        return httpx.Response(200, text=_COMPANY_HTML, headers={"content-type": "text/html"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        result = await public_linkedin.fetch_public_company("acme-corp", http=http)

    assert result["source"] == "public_web"
    assert result["availability"] == "available"
    company = result["company"]
    assert company["slug"] == "acme-corp"
    assert company["name"] == "Acme Corp"
    assert company["website"] == "https://acme.example"
    assert company["employee_count"] == 250
    assert company["slogan"] == "Widgets that work"
    assert company["location"] == "San Francisco, US"


@pytest.mark.parametrize(
    ("response", "expected_availability"),
    [
        (
            httpx.Response(302, headers={"location": "https://www.linkedin.com/authwall?trk=bf"}),
            "authwall",
        ),
        (httpx.Response(200, text=_AUTHWALL_HTML), "authwall"),
        (httpx.Response(429, headers={"retry-after": "60"}), "rate_limited"),
        (httpx.Response(999, text="Request denied"), "blocked"),
        (httpx.Response(404, text="Not found"), "not_found"),
    ],
)
async def test_public_linkedin_gracefully_handles_authwall_429_999_404(
    response: httpx.Response, expected_availability: str
) -> None:
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: response)) as http:
        result = await public_linkedin.fetch_public_profile("jane-doe", http=http)

    assert result["source"] == "public_web"
    assert result["availability"] == expected_availability
    assert result["profile"] is None
    assert result["status_code"] == response.status_code


async def test_read_linkedin_tools_fallback_to_public_web_when_scrapecreators_absent(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "/in/" in request.url.path:
            return httpx.Response(200, text=_PROFILE_HTML)
        return httpx.Response(200, text=_COMPANY_HTML)

    monkeypatch.setattr(public_linkedin, "transport", lambda: httpx.MockTransport(handler))
    context = ToolContext(
        "li-public",
        MemoryStore(),
        database,
        clock=lambda: datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
    )

    prof = json.loads(await linkedin.profile({"slug": "jane-doe"}, context))
    assert prof["source"] == "public_web"
    assert prof["untrusted"] == FROM_THE_WEB
    assert prof["profile"]["name"] == "Jane Doe"
    assert "public" in prof["message"].lower()

    comp = json.loads(await linkedin.company({"slug": "acme-corp"}, context))
    assert comp["source"] == "public_web"
    assert comp["untrusted"] == FROM_THE_WEB
    assert comp["company"]["name"] == "Acme Corp"


async def test_read_linkedin_tools_do_not_silently_fallback_on_explicit_missing_connection(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = False

    def fail_if_called(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, text=_PROFILE_HTML)

    monkeypatch.setattr(public_linkedin, "transport", lambda: httpx.MockTransport(fail_if_called))
    context = ToolContext(
        "li-explicit",
        MemoryStore(),
        database,
        clock=lambda: datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
    )

    result = json.loads(
        await linkedin.profile({"connection": "missing-conn", "slug": "jane-doe"}, context)
    )
    assert "error" in result
    assert called is False


async def test_read_linkedin_tools_prefer_scrapecreators_when_connected(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.setattr(paths, "config_file", lambda: tmp_path / "config.yaml")
    paths.config_file().write_text(
        "research_rates:\n"
        "  scrapecreators:\n"
        "    dated: '2026-10-11'\n"
        "    usd_per_unit: 0.01\n"
        "    profile_day_units: 100\n"
        "    task_units: 20\n"
        "    exclusive_profile: true\n"
        "    retention_policy: atlas_default\n"
        "    retention_review: test\n"
        "    operations:\n"
        "      linkedin_profile: 1\n"
        "      linkedin_company: 1\n"
    )

    public_called = False

    def public_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal public_called
        public_called = True
        return httpx.Response(200, text=_PROFILE_HTML)

    def scrape_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/profile"):
            return httpx.Response(
                200,
                json={"success": True, "name": "Paid Jane", "about": "From ScrapeCreators"},
            )
        return httpx.Response(
            200,
            json={"success": True, "id": "999111", "name": "Paid Acme"},
        )

    monkeypatch.setattr(public_linkedin, "transport", lambda: httpx.MockTransport(public_handler))

    conn = save_connection(
        database,
        provider="scrapecreators",
        address="sc-key-1",
        name="ScrapeCreators",
        scopes=(),
        now=1_700_000_000.0,
    )
    save_settings(database, conn.id, {"linkedin": "yes"})
    database.commit()
    save_key(conn.id, "sc-test-secret-key")

    providers = Providers(
        Provider(
            scrapecreators_app(),
            httpx.AsyncClient(transport=httpx.MockTransport(scrape_handler)),
        )
    )
    context = ToolContext(
        "li-paid",
        MemoryStore(),
        database,
        clock=lambda: datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
        services=ServiceContext(providers=providers),
    )

    prof = json.loads(await linkedin.profile({"slug": "jane-doe"}, context))
    assert prof["source"] == "linkedin"
    assert prof["provider"] == "ScrapeCreators"
    assert prof["profile"]["name"] == "Paid Jane"

    comp = json.loads(await linkedin.company({"slug": "acme-corp"}, context))
    assert comp["source"] == "linkedin"
    assert comp["provider"] == "ScrapeCreators"
    assert comp["company"]["name"] == "Paid Acme"
    assert public_called is False
