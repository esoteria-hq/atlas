"""Unauthenticated public LinkedIn profile and company fetcher (OpenGraph + JSON-LD)."""

import asyncio
import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Literal, cast
from urllib.parse import unquote

import httpx

from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.web_pictures import USER_AGENT

type Json = dict[str, Any]
type EntityKind = Literal["in", "company"]
type BlockedAvailability = Literal["authwall", "rate_limited", "blocked", "not_found"]


@dataclass(frozen=True)
class _BlockInfo:
    availability: BlockedAvailability
    status_code: int
    notice: str
    retry_after_s: float | None = None


_SLUG_PATTERN = re.compile(r"^[a-zA-Z0-9._%-]{1,120}$")
_TIMEOUT_S = 15.0
_MAX_HTML_BYTES = 2 * 1024 * 1024
_AUTHWALL_LOCATIONS = ("/authwall", "/login", "/uas/login", "/checkpoint/")
_AUTHWALL_TITLE = re.compile(r"^\s*(sign\s+in|sign\s+up|join\s+linkedin)\b", re.IGNORECASE)
_AUTHWALL_HTML_MARKERS = ("authwall-join-form", "session_redirect", "/authwall", "join-form__form")
_ORG_TYPES = frozenset({"Organization", "Corporation", "LocalBusiness", "Company"})


def validate_slug(slug: str) -> str:
    """Validate a LinkedIn public profile or company slug against traversal and injection."""
    if not _SLUG_PATTERN.fullmatch(slug):
        raise ValueError(
            "Invalid LinkedIn slug: expected 1-120 characters matching [a-zA-Z0-9._%-]."
        )
    decoded = unquote(slug)
    if slug in {".", ".."} or ".." in slug or ".." in decoded or "/" in decoded or "\\" in decoded:
        raise ValueError("Invalid LinkedIn slug: path traversal characters are not permitted.")
    return slug


def public_url(kind: EntityKind, slug: str) -> str:
    """Canonical HTTPS LinkedIn URL for a validated public profile (`in`) or `company` slug."""
    if kind not in {"in", "company"}:
        raise ValueError("Entity kind must be 'in' or 'company'.")
    clean = validate_slug(slug)
    return f"https://www.linkedin.com/{kind}/{clean}"


def transport() -> httpx.AsyncBaseTransport:
    """Default HTTP transport for public LinkedIn fetches; tests may substitute a mock transport."""
    return httpx.AsyncHTTPTransport()


class _PublicLinkedInHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.og: dict[str, str] = {}
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self.jsonld_raw: list[str] = []
        self._in_title = False
        self._in_jsonld = False
        self._jsonld_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag_lower == "title":
            self._in_title = True
        elif tag_lower == "meta":
            content = attr_map.get("content", "").strip()
            if not content:
                return
            prop = attr_map.get("property", "").strip().lower()
            name = attr_map.get("name", "").strip().lower()
            if prop.startswith("og:"):
                self.og.setdefault(prop, content)
            elif name:
                self.meta.setdefault(name, content)
        elif tag_lower == "script":
            script_type = attr_map.get("type", "").split(";", 1)[0].strip().lower()
            if script_type == "application/ld+json":
                self._in_jsonld = True
                self._jsonld_buf = []

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower == "title":
            self._in_title = False
        elif tag_lower == "script" and self._in_jsonld:
            self._in_jsonld = False
            blob = "".join(self._jsonld_buf).strip()
            if blob:
                self.jsonld_raw.append(blob)
            self._jsonld_buf = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        elif self._in_jsonld:
            self._jsonld_buf.append(data)


def _flatten_jsonld(raw_blocks: list[str]) -> list[Json]:
    nodes: list[Json] = []

    def collect(value: object) -> None:
        if isinstance(value, list):
            for entry in cast(list[object], value):
                collect(entry)
        elif isinstance(value, dict):
            mapping = cast(Json, value)
            if isinstance(mapping.get("@graph"), list):
                collect(mapping["@graph"])
            nodes.append(mapping)

    for blob in raw_blocks:
        try:
            parsed: object = json.loads(blob)
        except ValueError:
            continue
        collect(parsed)
    return nodes


def _node_types(node: Json) -> set[str]:
    raw = node.get("@type")
    if isinstance(raw, str):
        return {raw}
    if isinstance(raw, list):
        return {str(item) for item in cast(list[object], raw) if isinstance(item, str)}
    return set()


def _format_address(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if not isinstance(value, dict):
        return None
    addr = cast(Json, value)
    parts = [
        str(addr[key]).strip()
        for key in ("addressLocality", "addressRegion", "addressCountry")
        if isinstance(addr.get(key), str) and str(addr[key]).strip()
    ]
    return ", ".join(parts) if parts else None


def _string_list(value: object) -> list[str]:
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    if isinstance(value, dict):
        name = cast(Json, value).get("name")
        return [name.strip()] if isinstance(name, str) and name.strip() else []
    if isinstance(value, list):
        found: list[str] = []
        for entry in cast(list[object], value):
            found.extend(_string_list(entry))
        return found
    return []


def _image_url(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        mapping = cast(Json, value)
        for key in ("contentUrl", "url"):
            candidate = mapping.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return None


def _follower_count(node: Json) -> int | None:
    stats = node.get("interactionStatistic")
    entries: list[object] = cast(list[object], stats) if isinstance(stats, list) else [stats]
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        mapping = cast(Json, entry)
        kind = str(mapping.get("interactionType") or "").lower()
        count_val = mapping.get("userInteractionCount")
        if ("follow" in kind or not kind) and isinstance(count_val, int):
            return count_val
    return None


def _employee_count(node: Json) -> int | None:
    raw = node.get("numberOfEmployees")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, dict):
        val = cast(Json, raw).get("value")
        if isinstance(val, int):
            return val
    return None


def _is_authwall_html(html_text: str, title: str, og: dict[str, str], nodes: list[Json]) -> bool:
    if any(_node_types(node) & ({"Person"} | _ORG_TYPES) for node in nodes):
        return False
    if _AUTHWALL_TITLE.search(title):
        return True
    lower = html_text.lower()
    return any(marker in lower for marker in _AUTHWALL_HTML_MARKERS) and "og:title" not in og


def _parse_public_profile_html(slug: str, url: str, html_text: str) -> Json | None:
    """Parse OpenGraph, `<title>`, and schema.org `Person` JSON-LD from public profile HTML.
    Returns None if the page is an authwall without public profile data."""
    parser = _PublicLinkedInHTMLParser()
    parser.feed(html_text)
    parser.close()

    title = " ".join("".join(parser.title_parts).split())
    nodes = _flatten_jsonld(parser.jsonld_raw)
    if _is_authwall_html(html_text, title, parser.og, nodes):
        return None

    person = next((n for n in nodes if "Person" in _node_types(n)), None)
    og_title = parser.og.get("og:title") or ""
    og_description = parser.og.get("og:description") or parser.meta.get("description") or ""
    og_image = parser.og.get("og:image")

    name = (
        str(person["name"]).strip()
        if person and isinstance(person.get("name"), str) and str(person["name"]).strip()
        else (og_title or title).split(" - ", 1)[0].split(" | ", 1)[0].strip()
    )
    job_titles = _string_list(person.get("jobTitle")) if person else []
    works_for = _string_list(person.get("worksFor")) if person else []
    alumni_of = _string_list(person.get("alumniOf")) if person else []
    location = _format_address(person.get("address")) if person else None
    followers = _follower_count(person) if person else None
    person_desc = person.get("description") if person else None
    description = (
        person_desc.strip()
        if isinstance(person_desc, str) and person_desc.strip()
        else og_description
    )
    image = og_image or (_image_url(person.get("image")) if person else None)

    profile: Json = {
        "slug": slug,
        "url": parser.og.get("og:url") or url,
        "name": name,
        "title": title or og_title,
        "og_title": og_title,
        "og_description": og_description,
    }
    if description:
        profile["description"] = description
    if job_titles:
        profile["job_title"] = job_titles[0] if len(job_titles) == 1 else ", ".join(job_titles)
    if works_for:
        profile["works_for"] = works_for
    if alumni_of:
        profile["alumni_of"] = alumni_of
    if location:
        profile["location"] = location
    if followers is not None:
        profile["followers"] = followers
    if image:
        profile["image"] = image
    return profile


def _first_str(mapping: Json | None, *keys: str) -> str | None:
    if not mapping:
        return None
    for key in keys:
        candidate = mapping.get(key)
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return None


def _parse_public_company_html(slug: str, url: str, html_text: str) -> Json | None:
    """Parse OpenGraph, `<title>`, and schema.org `Organization` JSON-LD from public company HTML.
    Returns None if the page is an authwall without public company data."""
    parser = _PublicLinkedInHTMLParser()
    parser.feed(html_text)
    parser.close()

    title = " ".join("".join(parser.title_parts).split())
    nodes = _flatten_jsonld(parser.jsonld_raw)
    if _is_authwall_html(html_text, title, parser.og, nodes):
        return None

    org = next((n for n in nodes if _node_types(n) & _ORG_TYPES), None)
    og_title = parser.og.get("og:title") or ""
    og_description = parser.og.get("og:description") or parser.meta.get("description") or ""
    name = _first_str(org, "name") or (og_title or title).split(" | ", 1)[0].strip()

    company: Json = {
        "slug": slug,
        "url": parser.og.get("og:url") or url,
        "name": name,
        "title": title or og_title,
        "og_title": og_title,
        "og_description": og_description,
    }
    optional: Json = {
        "description": _first_str(org, "description") or og_description or None,
        "website": _first_str(org, "sameAs", "url"),
        "location": _format_address(org.get("address")) if org else None,
        "employee_count": _employee_count(org) if org else None,
        "slogan": _first_str(org, "slogan"),
        "industry": _first_str(org, "industry"),
        "image": parser.og.get("og:image") or (_image_url(org.get("logo")) if org else None),
    }
    company.update({k: v for k, v in optional.items() if v is not None})
    return company


async def _fetch_html(url: str, *, http: httpx.AsyncClient | None = None) -> httpx.Response:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }

    async def _do(client: httpx.AsyncClient) -> httpx.Response:
        async with (
            asyncio.timeout(_TIMEOUT_S),
            client.stream("GET", url, headers=headers, follow_redirects=False) as response,
        ):
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > _MAX_HTML_BYTES:
                    raise ProviderError("failed", "Public LinkedIn page exceeded size limit.")
            return httpx.Response(
                response.status_code,
                headers=response.headers,
                content=bytes(body),
                request=response.request,
            )

    try:
        if http is not None:
            return await _do(http)
        async with httpx.AsyncClient(
            timeout=_TIMEOUT_S,
            follow_redirects=False,
            trust_env=False,
            transport=transport(),
        ) as owned:
            return await _do(owned)
    except (httpx.HTTPError, TimeoutError) as error:
        raise ProviderError(
            "failed", f"Could not fetch public LinkedIn page: {type(error).__name__}."
        ) from error


def _blocked_result(entity_key: Literal["profile", "company"], url: str, block: _BlockInfo) -> Json:
    result: Json = {
        "source": "public_web",
        "availability": block.availability,
        "status_code": block.status_code,
        "url": url,
        entity_key: None,
        "coverage_notice": block.notice,
    }
    if block.retry_after_s is not None:
        result["retry_after"] = block.retry_after_s
    return result


def _block_info(
    entity_key: Literal["profile", "company"], response: httpx.Response
) -> _BlockInfo | None:
    status = response.status_code
    if status == 200:
        return None
    if status in {301, 302, 303, 307, 308}:
        location = response.headers.get("location", "").lower()
        is_wall = any(marker in location for marker in _AUTHWALL_LOCATIONS)
        return _BlockInfo(
            "authwall" if is_wall else "blocked",
            status,
            "LinkedIn redirected this unauthenticated request to an authwall. No cookies were "
            "sent. Connect ScrapeCreators for more reliable public reads."
            if is_wall
            else f"LinkedIn redirected this unauthenticated page ({status}).",
        )
    if status == 429:
        return _BlockInfo(
            "rate_limited",
            status,
            "LinkedIn rate-limited this unauthenticated request (HTTP 429). Try again later or "
            "connect ScrapeCreators.",
            retry_after_s=retry_after(response),
        )
    if status == 999:
        return _BlockInfo(
            "blocked",
            status,
            "LinkedIn denied this unauthenticated request (HTTP 999). No cookies were sent. "
            "Connect ScrapeCreators for reliable public reads.",
        )
    if status in {404, 410}:
        return _BlockInfo(
            "not_found",
            status,
            f"Public LinkedIn {entity_key} was not found (HTTP {status}).",
        )
    return _BlockInfo(
        "blocked",
        status,
        f"LinkedIn answered HTTP {status} for this unauthenticated page.",
    )


def _status_block(
    entity_key: Literal["profile", "company"], url: str, response: httpx.Response
) -> Json | None:
    block = _block_info(entity_key, response)
    return _blocked_result(entity_key, url, block) if block is not None else None


async def fetch_public_profile(slug: str, *, http: httpx.AsyncClient | None = None) -> Json:
    """Fetch and parse a public LinkedIn person page without cookies or credentials."""
    clean = validate_slug(slug)
    url = public_url("in", clean)
    response = await _fetch_html(url, http=http)
    if blocked := _status_block("profile", url, response):
        return blocked
    parsed = _parse_public_profile_html(clean, url, response.text)
    if parsed is None:
        return _blocked_result(
            "profile",
            url,
            _BlockInfo(
                "authwall",
                response.status_code,
                "LinkedIn returned an authwall instead of public profile metadata. No cookies "
                "were sent. Connect ScrapeCreators for more reliable public reads.",
            ),
        )
    return {
        "source": "public_web",
        "availability": "available",
        "status_code": response.status_code,
        "url": url,
        "profile": parsed,
        "coverage_notice": (
            "Read unauthenticated public LinkedIn web metadata (OpenGraph, title, JSON-LD) with "
            "zero cookies. Absent fields are unknown; recent posts are unavailable without "
            "ScrapeCreators."
        ),
    }


async def fetch_public_company(slug: str, *, http: httpx.AsyncClient | None = None) -> Json:
    """Fetch and parse a public LinkedIn company page without cookies or credentials."""
    clean = validate_slug(slug)
    url = public_url("company", clean)
    response = await _fetch_html(url, http=http)
    if blocked := _status_block("company", url, response):
        return blocked
    parsed = _parse_public_company_html(clean, url, response.text)
    if parsed is None:
        return _blocked_result(
            "company",
            url,
            _BlockInfo(
                "authwall",
                response.status_code,
                "LinkedIn returned an authwall instead of public company metadata. No cookies "
                "were sent. Connect ScrapeCreators for more reliable public reads.",
            ),
        )
    return {
        "source": "public_web",
        "availability": "available",
        "status_code": response.status_code,
        "url": url,
        "company": parsed,
        "coverage_notice": (
            "Read unauthenticated public LinkedIn company metadata (OpenGraph, title, JSON-LD) "
            "with zero cookies. Absent fields are unknown."
        ),
    }
