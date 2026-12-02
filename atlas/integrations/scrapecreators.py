"""ScrapeCreators' selected public TikTok reads; keys connect without a hidden paid check."""

import hashlib
import re
from collections.abc import Mapping
from typing import Any, cast

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.research_http import read_json

# A page is read whole: its cursor moves past all of it and each request is one credit, so a
# part left unshown could only be reached by paying for the page again.
PAGE_MOST = 100


def scrapecreators_app() -> OAuthApp:
    return OAuthApp(
        provider="scrapecreators",
        name="ScrapeCreators",
        client_id="",
        client_secret="",
        authorize_url="",
        token_url="",
        scopes=(),
    )


async def check_key(_: httpx.AsyncClient, key: str, settings: Mapping[str, str]) -> KeyAccount:
    if len(key) < 8 or len(key) > 4096 or any(c.isspace() for c in key):
        raise KeyRefused("Paste a complete ScrapeCreators API key without spaces.")
    fingerprint = hashlib.sha256(key.encode()).hexdigest()
    return KeyAccount(
        key=fingerprint,
        name="Key " + fingerprint[:12],
        notice="Unverified key. The first requested bounded read verifies access; "
        "no credits were spent while connecting.",
    )


def handle(value: str) -> str:
    value = value.removeprefix("@")
    if not re.fullmatch(r"[A-Za-z0-9_.]{1,24}", value):
        raise ValueError("Choose a public TikTok handle, not a URL.")
    return value


async def profile(http: httpx.AsyncClient, key: str, name: str) -> dict[str, Any]:
    name = handle(name)
    raw = await read_json(
        http,
        "https://api.scrapecreators.com/v1/tiktok/profile",
        params={"handle": name},
        headers={"x-api-key": key},
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete profile evidence.")
    raw = cast(dict[str, Any], raw)
    if raw.get("success") is not True or not isinstance(raw.get("user"), dict):
        raise ProviderError("failed", "ScrapeCreators could not read this public profile.")
    user = cast(dict[str, Any], raw["user"])
    identifier = str(user.get("id", ""))
    if not identifier.isdigit() or str(user.get("uniqueId", "")).lower() != name.lower():
        raise ProviderError("failed", "ScrapeCreators returned an inconsistent profile identity.")
    return {
        "profile": {
            "id": identifier,
            "url": "https://www.tiktok.com/@" + name,
            **{
                field: user[field]
                for field in ("uniqueId", "nickname", "signature", "verified")
                if field in user
            },
        },
        "stats": raw.get("stats"),
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
    }


async def videos(
    http: httpx.AsyncClient, key: str, name: str, cursor: str | None
) -> dict[str, Any]:
    name = handle(name)
    params: dict[str, str | int] = {"handle": name, "sort_by": "latest"}
    if cursor is not None:
        if not re.fullmatch(r"[0-9]{1,20}", cursor):
            raise ValueError("The TikTok continuation is invalid.")
        params["max_cursor"] = cursor
    raw = await read_json(
        http,
        "https://api.scrapecreators.com/v3/tiktok/profile/videos",
        params=params,
        headers={"x-api-key": key},
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete video evidence.")
    raw = cast(dict[str, Any], raw)
    if raw.get("success") is not True or not isinstance(raw.get("aweme_list"), list):
        raise ProviderError("failed", "ScrapeCreators could not read these public videos.")
    entries = cast(list[object], raw["aweme_list"])
    result: list[dict[str, Any]] = []
    for entry in entries[:PAGE_MOST]:
        if not isinstance(entry, dict):
            continue
        entry = cast(dict[str, Any], entry)
        identifier = str(entry.get("aweme_id", ""))
        if not re.fullmatch(r"[0-9]{1,25}", identifier):
            continue
        author = entry.get("author")
        author = cast(dict[str, Any], author) if isinstance(author, dict) else {}
        owner = handle(str(author.get("unique_id") or name))
        result.append(
            {
                "id": identifier,
                "url": "https://www.tiktok.com/@" + owner + "/video/" + identifier,
                "text": entry.get("desc"),
                "published_at": entry.get("create_time"),
                "author": owner,
                "statistics": entry.get("statistics"),
            }
        )
    return {
        "videos": result,
        "next_cursor": str(raw["max_cursor"])
        if raw.get("has_more") and raw.get("max_cursor")
        else None,
        "truncated": len(entries) > PAGE_MOST,
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
        "coverage_notice": (
            "TikTok can omit posts even after full pagination. Each page costs credits."
        ),
    }


def products(settings: Mapping[str, str]) -> list[str]:
    return [
        name
        for product, name in (
            ("tiktok", "TikTok"),
            ("linkedin", "LinkedIn public"),
            ("youtube_transcripts", "YouTube transcripts"),
        )
        if settings.get(product) == "yes"
    ]
