"""Public X identities and app credentials; no cookies, writes or implicit provider fallback."""

import hashlib
import re
from collections.abc import Mapping
from typing import Any, cast

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.research_http import read_json


def x_app(provider: str) -> OAuthApp:
    return OAuthApp(
        provider=provider,
        name="X official" if provider == "x_official" else "Xquik",
        client_id="",
        client_secret="",
        authorize_url="",
        token_url="",
        scopes=(),
    )


async def check_official(_: httpx.AsyncClient, key: str, settings: Mapping[str, str]) -> KeyAccount:
    if not 8 <= len(key) <= 4096 or any(c.isspace() for c in key):
        raise KeyRefused("Paste the complete app bearer token without spaces.")
    fingerprint = hashlib.sha256(key.encode()).hexdigest()
    return KeyAccount(
        key=fingerprint,
        name="App " + fingerprint[:12],
        notice="Unverified app bearer. No paid request was made. Your operator must configure "
        "dated resource prices, retention permissions and entitlements before public reads.",
    )


def mapping(raw: object) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ProviderError("failed", "The X provider returned incomplete public evidence.")
    return cast(dict[str, Any], raw)


def identifier(value: str) -> str:
    if not re.fullmatch(r"[0-9]{1,25}", value):
        raise ValueError("Choose an exact numeric public X ID, not a URL.")
    return value


def post(raw: object, third_party: bool = False) -> dict[str, Any]:
    raw = mapping(raw)
    value = identifier(str(raw.get("id") or ""))
    return {
        "id": value,
        "url": "https://x.com/i/status/" + value,
        **{
            target: raw[source]
            for source, target in (
                ("text", "text"),
                ("createdAt" if third_party else "created_at", "published_at"),
                ("conversationId" if third_party else "conversation_id", "conversation_id"),
                ("author_id", "author_id"),
                ("inReplyToId", "parent_id"),
                ("referenced_tweets", "references"),
                ("edit_history_tweet_ids", "edit_history_ids"),
                ("public_metrics", "public_metrics"),
            )
            if source in raw
        },
    }


def user(raw: object) -> dict[str, Any]:
    raw = mapping(raw)
    value = identifier(str(raw.get("id") or ""))
    if raw.get("protected") or raw.get("isProtected"):
        raise ProviderError(
            "not_allowed", "Private/protected X accounts are outside public research."
        )
    return {
        "id": value,
        "url": "https://x.com/i/user/" + value,
        **{
            k: raw[k]
            for k in (
                "username",
                "name",
                "description",
                "created_at",
                "createdAt",
                "public_metrics",
                "followers",
                "following",
                "verified",
            )
            if k in raw
        },
    }


async def official(
    http: httpx.AsyncClient, key: str, path: str, params: dict[str, str | int]
) -> dict[str, Any]:
    return mapping(
        await read_json(
            http,
            "https://api.x.com/2/" + path,
            params=params,
            headers={"authorization": "Bearer " + key},
        )
    )


def page(raw: dict[str, Any], limit: int) -> dict[str, Any]:
    entries = raw.get("data", [])
    if not isinstance(entries, list):
        raise ProviderError("failed", "X returned an invalid public page.")
    posts: list[dict[str, Any]] = []
    problems: list[str] = []
    for item in cast(list[object], entries)[:limit]:
        try:
            posts.append(post(item))
        except (ValueError, ProviderError):
            problems.append("A post had incomplete or inconsistent identity.")
    return {
        "posts": posts,
        "problems": problems,
        "next_cursor": mapping(raw.get("meta", {})).get("next_token"),
        "availability": "partial" if raw.get("errors") or problems else "available",
        "coverage": (
            "One bounded public page, without expansions. Threads and history "
            "may be incomplete; resource billing remains uncertain until "
            "provider receipt evidence is available."
        ),
    }
