"""Xquik public reads, distinct from official X and connected-account actions."""

from collections.abc import Mapping
from typing import Any

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.public_x import check_official, mapping, post
from atlas.integrations.research_http import read_json


async def check_key(http: httpx.AsyncClient, key: str, settings: Mapping[str, str]) -> KeyAccount:
    identity = await check_official(http, key, settings)
    try:
        raw = await request(http, key, "account", {})
    except ProviderError:
        raise KeyRefused(
            "Xquik refused this key or its free account check; check your dashboard."
        ) from None
    plan = raw.get("plan")
    if not isinstance(plan, str) or not isinstance(raw.get("creditInfo"), dict):
        raise KeyRefused("Xquik did not return complete account/balance evidence.")
    return KeyAccount(
        key=identity.key,
        name="Xquik key " + identity.key[:12],
        notice="Verified by the free account check. Plan: " + plan[:60] + ". Paid public reads "
        "need your operator's dated credit bounds. Subscriptions and incremental use are separate. "
        "Recurring monitors remain unavailable without a provider-enforced total charge cap.",
    )


async def request(
    http: httpx.AsyncClient, key: str, path: str, params: dict[str, str | int]
) -> dict[str, Any]:
    return mapping(
        await read_json(
            http, "https://xquik.com/api/v1/" + path, headers={"x-api-key": key}, params=params
        )
    )


def page(raw: dict[str, Any], limit: int) -> dict[str, Any]:
    entries = raw.get("tweets")
    if not isinstance(entries, list):
        raise ProviderError("failed", "Xquik returned no readable public page.")
    from typing import cast

    rows = cast(list[object], entries)
    posts: list[dict[str, Any]] = []
    problems: list[str] = []
    for item in rows[:limit]:
        try:
            posts.append(post(item, True))
        except (ValueError, ProviderError):
            problems.append("A public post had missing or inconsistent identity.")
    return {
        "posts": posts,
        "problems": problems,
        "next_cursor": raw.get("next_cursor") if raw.get("has_next_page") else None,
        "cached": raw.get("cached"),
        "cached_at": raw.get("cached_at"),
        "availability": "partial" if problems or len(rows) > limit else "available",
        "coverage": (
            "One third-party public page; empty or partial pages do not prove "
            "complete coverage. No media, parent, quoted-post or user expansion "
            "is fetched. No charge receipt was returned."
        ),
    }
