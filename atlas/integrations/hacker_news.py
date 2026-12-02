"""Hacker News public story/item reads and Algolia topic search, without fetching story targets."""

import json
import re
from typing import Any, cast

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.research_http import read_json


def item_id(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]{0,11}", value):
        raise ValueError("Choose a numeric Hacker News item id.")
    return value


def public_item(raw: dict[str, Any]) -> dict[str, Any]:
    identifier = str(raw.get("id") or raw.get("objectID") or "")
    item_id(identifier)
    fields = {
        key: raw[key]
        for key in (
            "type",
            "title",
            "by",
            "time",
            "text",
            "parent",
            "score",
            "deleted",
            "dead",
            "created_at_i",
        )
        if key in raw
    }
    return {"id": identifier, "url": "https://news.ycombinator.com/item?id=" + identifier, **fields}


async def search(
    http: httpx.AsyncClient, query: str, limit: int, *, page: int = 0, after: int | None = None
) -> dict[str, Any]:
    params: dict[str, str | int] = {
        "query": query,
        "tags": "story",
        "hitsPerPage": limit,
        "page": page,
    }
    if after is not None:
        params["numericFilters"] = "created_at_i>" + str(after)
    raw = await read_json(
        http,
        "https://hn.algolia.com/api/v1/" + ("search_by_date" if after is not None else "search"),
        params=params,
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "Hacker News search returned an incomplete response.")
    raw = cast(dict[str, Any], raw)
    if not isinstance(raw.get("hits"), list):
        raise ProviderError("failed", "Hacker News search returned an incomplete response.")
    return {
        "items": [
            public_item(cast(dict[str, Any], item))
            for item in cast(list[object], raw["hits"])[:limit]
            if isinstance(item, dict)
        ],
        "next_cursor": str(page + 1) if page + 1 < int(raw.get("nbPages", 0)) else None,
        "index_notice": "Algolia search can lag behind the official Hacker News items.",
    }


def _children(item: dict[str, Any]) -> list[object]:
    kids = item.get("kids", [])
    return cast(list[object], kids) if isinstance(kids, list) else []


def _matching_item(raw: dict[str, Any], identifier: str) -> dict[str, Any]:
    item = public_item(raw)
    if item["id"] != identifier:
        raise ProviderError("failed", "Hacker News returned an inconsistent item identity.")
    return item


async def story(http: httpx.AsyncClient, identifier: str, limit: int) -> dict[str, Any]:
    identifier = item_id(identifier)
    root = await read_json(http, f"https://hacker-news.firebaseio.com/v0/item/{identifier}.json")
    if not isinstance(root, dict):
        raise ProviderError("not_found", "Hacker News has no such item.")
    root = cast(dict[str, Any], root)
    root_item = _matching_item(root, identifier)
    pending = [(str(kid), 1) for kid in _children(root)[:100]]
    seen = {identifier}
    comments: list[dict[str, Any]] = []
    problems: list[str] = []
    truncated = len(_children(root)) > 100
    content_bytes = len(json.dumps(root_item).encode())
    while pending and len(seen) <= limit:
        kid, depth = pending.pop(0)
        if kid in seen:
            continue
        seen.add(kid)
        try:
            item_id(kid)
            item = await read_json(http, f"https://hacker-news.firebaseio.com/v0/item/{kid}.json")
            if not isinstance(item, dict):
                problems.append("Item " + kid + " is unavailable.")
                continue
            item = cast(dict[str, Any], item)
            comment = _matching_item(item, kid)
            content_bytes += len(json.dumps(comment).encode())
            if content_bytes > 256 * 1024:
                truncated = True
                problems.append("Remaining comments exceed this read's total content limit.")
                break
            comments.append(comment)
            children = _children(item)
            truncated |= len(children) > 100
            if depth < 5:
                pending.extend((str(child), depth + 1) for child in children[:100])
            else:
                truncated |= bool(children)
        except (ValueError, ProviderError):
            problems.append("Item " + kid + " could not be read.")
    return {
        "story": root_item,
        "comments": comments,
        "truncated": truncated or bool(pending),
        "problems": problems,
    }


async def stories(http: httpx.AsyncClient, kind: str, limit: int) -> dict[str, Any]:
    if kind not in {"top", "new"}:
        raise ValueError("Choose top or new Hacker News stories.")
    identifiers = await read_json(http, f"https://hacker-news.firebaseio.com/v0/{kind}stories.json")
    if not isinstance(identifiers, list):
        raise ProviderError("failed", "Hacker News did not return a story list.")
    identifiers = cast(list[object], identifiers)
    items: list[dict[str, Any]] = []
    problems: list[str] = []
    for value in identifiers[:limit]:
        identifier = item_id(str(value))
        try:
            item = await read_json(
                http, f"https://hacker-news.firebaseio.com/v0/item/{identifier}.json"
            )
            if isinstance(item, dict):
                items.append(_matching_item(cast(dict[str, Any], item), identifier))
            else:
                problems.append("Item " + identifier + " is unavailable.")
        except (ValueError, ProviderError):
            problems.append("Item " + identifier + " could not be read.")
    return {"items": items, "problems": problems, "truncated": len(identifiers) > limit}
