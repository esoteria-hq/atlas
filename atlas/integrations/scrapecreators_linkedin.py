"""Limited incognito-visible LinkedIn profile evidence; no membership or career enrichment."""

import re
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.research_http import read_json
from atlas.integrations.scrapecreators import PAGE_MOST


def public_url(kind: str, slug: str) -> str:
    if kind not in {"in", "company"} or not re.fullmatch(r"[A-Za-z0-9_-]{1,150}", slug):
        raise ValueError("Choose a public LinkedIn profile or company slug, not a private URL.")
    return "https://www.linkedin.com/" + kind + "/" + slug + "/"


def public_post(raw: dict[str, Any]) -> dict[str, Any]:
    link = raw.get("url") or raw.get("link")
    if not isinstance(link, str) or len(link) > 2000:
        raise ValueError("LinkedIn post lacks a public source link.")
    parsed = urlsplit(link)
    identifier = re.search(r"activity[-:]([0-9]{1,25})(?:[-/]|$)", parsed.path)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"linkedin.com", "www.linkedin.com"}
        or parsed.username
        or parsed.password
        or parsed.port
        or parsed.query
        or parsed.fragment
        or not parsed.path.startswith(("/posts/", "/feed/update/"))
        or identifier is None
    ):
        raise ValueError("LinkedIn post lacks a canonical public identity.")
    if raw.get("id") is not None and str(raw["id"]) != identifier[1]:
        raise ValueError("LinkedIn post identity does not match its link.")
    return {
        "id": identifier[1],
        "url": "https://www.linkedin.com" + parsed.path,
        "text": raw.get("text") or raw.get("title"),
        "published_at": raw.get("datePublished"),
        "activity_type": raw.get("activityType"),
    }


async def profile(http: httpx.AsyncClient, key: str, slug: str, limit: int) -> dict[str, Any]:
    url = public_url("in", slug)
    raw = await read_json(
        http,
        "https://api.scrapecreators.com/v1/linkedin/profile",
        params={"url": url},
        headers={"x-api-key": key},
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete public profile evidence.")
    raw = cast(dict[str, Any], raw)
    if raw.get("success") is not True or not isinstance(raw.get("name"), str):
        raise ProviderError("not_found", "This public LinkedIn profile is unavailable.")
    entries = raw.get("recentPosts", [])
    entries = cast(list[object], entries) if isinstance(entries, list) else []
    posts: list[dict[str, Any]] = []
    problems: list[str] = []
    for entry in entries[:limit]:
        try:
            if not isinstance(entry, dict):
                raise ValueError()
            posts.append(public_post(cast(dict[str, Any], entry)))
        except ValueError:
            problems.append("One recent post lacks a public source identity.")
    return {
        "profile": {
            "id": slug,
            "id_type": "public_slug",
            "url": url,
            **{
                field: raw[field]
                for field in ("name", "about", "location", "followers", "connections")
                if field in raw
            },
        },
        "posts": posts,
        "problems": problems,
        "truncated": len(entries) > limit,
        "unavailable_fields": ["job_title", "work_history"],
        "coverage_notice": "Only public incognito-visible fields. Job title and work history "
        "are unavailable through this capability; absent fields are unknown.",
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
    }


async def company(http: httpx.AsyncClient, key: str, slug: str) -> dict[str, Any]:
    url = public_url("company", slug)
    raw = await read_json(
        http,
        "https://api.scrapecreators.com/v1/linkedin/company",
        params={"url": url},
        headers={"x-api-key": key},
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete public company evidence.")
    raw = cast(dict[str, Any], raw)
    identifier = str(raw.get("id", ""))
    if raw.get("success") is not True or not re.fullmatch(r"[0-9]{1,25}", identifier):
        raise ProviderError("not_found", "This public LinkedIn company is unavailable.")
    return {
        "company": {
            "id": identifier,
            "public_slug": slug,
            "url": url,
            **{
                field: raw[field]
                for field in (
                    "name",
                    "description",
                    "location",
                    "employeeCount",
                    "website",
                    "slogan",
                )
                if field in raw
            },
        },
        "coverage_notice": "Only publicly available company fields; absent data is unknown.",
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
    }


async def posts(http: httpx.AsyncClient, key: str, slug: str, page: int) -> dict[str, Any]:
    url = public_url("company", slug)
    if not 1 <= page <= 7:
        raise ValueError("LinkedIn company posts are available for at most seven provider pages.")
    raw = await read_json(
        http,
        "https://api.scrapecreators.com/v1/linkedin/company/posts",
        params={"url": url, "page": page},
        headers={"x-api-key": key},
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete company-post evidence.")
    raw = cast(dict[str, Any], raw)
    if raw.get("success") is not True or not isinstance(raw.get("posts"), list):
        raise ProviderError("failed", "Public LinkedIn company posts are unavailable.")
    entries = cast(list[object], raw["posts"])
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    for entry in entries[:PAGE_MOST]:
        try:
            if not isinstance(entry, dict):
                raise ValueError()
            found.append(public_post(cast(dict[str, Any], entry)))
        except ValueError:
            problems.append("One post lacks a matching public identity.")
    return {
        "posts": found,
        "problems": problems,
        "source_url": url,
        "truncated": len(entries) > PAGE_MOST,
        "next_cursor": str(page + 1) if entries and page < 7 else None,
        "coverage_notice": "One bounded provider page; LinkedIn permits at most seven. "
        "A next-page cursor does not guarantee another page has posts.",
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
    }
