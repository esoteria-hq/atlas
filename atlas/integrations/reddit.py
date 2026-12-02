"""Selected Reddit listings and bounded discussion trees preserve deletion and parent identity."""

import re
from typing import Any, cast

import httpx

from atlas import config
from atlas.integrations.errors import ProviderError
from atlas.integrations.research_http import read_json


class MayNotRead(ValueError):
    """A post outside the public and restricted subreddits Atlas may read (a profile post, a
    private or archived subreddit)."""


def identifier(value: str) -> str:
    value = value.removeprefix("t3_")
    if not re.fullmatch(r"[a-z0-9]{1,20}", value):
        raise ValueError("Choose an exact Reddit post ID.")
    return value


def subreddit(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_]{3,21}", value):
        raise ValueError("Choose a public subreddit name, without a URL.")
    return value


def mapping(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Reddit returned an incomplete object.")
    return cast(dict[str, Any], value)


def children(raw: object) -> list[dict[str, Any]]:
    listing = mapping(raw)
    if listing.get("kind") != "Listing":
        raise ValueError("Reddit did not return a listing.")
    values = mapping(listing.get("data")).get("children")
    if not isinstance(values, list):
        raise ValueError("Reddit listing has no entries.")
    return [mapping(item) for item in cast(list[object], values)]


def item(raw: dict[str, Any], kind: str) -> dict[str, Any]:
    data = mapping(raw.get("data"))
    name = str(data.get("name") or "")
    if not re.fullmatch(kind + r"_[a-z0-9]{1,20}", name):
        raise ValueError("Reddit returned an inconsistent item identity.")
    if kind == "t3" and data.get("subreddit_type") not in {"public", "restricted"}:
        raise MayNotRead("Only public Reddit discussions may be read.")
    body = data.get("selftext" if kind == "t3" else "body")
    removed = body == "[removed]" or bool(data.get("removed_by_category"))
    deleted = body == "[deleted]"
    result = {
        key: data[key]
        for key in ("title", "parent_id", "link_id", "created_utc", "edited", "subreddit", "score")
        if key in data
    }
    permalink = data.get("permalink")
    if (
        isinstance(permalink, str)
        and permalink.startswith("/r/")
        and not permalink.startswith("//")
    ):
        result["url"] = "https://www.reddit.com" + permalink
    result.update(id=name, deleted=deleted, removed=removed)
    if not deleted and not removed and isinstance(body, str):
        result["text"] = body[:8000]
    return result


async def request(
    http: httpx.AsyncClient, token: str, path: str, params: dict[str, str | int]
) -> Any:
    access = config.reddit_access()
    return await read_json(
        http,
        "https://oauth.reddit.com" + path,
        params={**params, "raw_json": 1},
        headers={"Authorization": "Bearer " + token, "User-Agent": access.user_agent},
    )


def listing(raw: object, limit: int) -> dict[str, Any]:
    """One page of posts; a row Atlas may not read (a profile post, a private subreddit) is
    left out and counted, never failing the page. Raises ValueError for a row that doesn't hold
    together, saying what Reddit got wrong."""
    rows = children(raw)
    data = mapping(mapping(raw).get("data"))
    posts: list[dict[str, Any]] = []
    left_out = 0
    for row in rows[:limit]:
        try:
            posts.append(item(row, "t3"))
        except MayNotRead:
            left_out += 1
    return {
        "posts": posts,
        "left_out": left_out,
        "next_cursor": data.get("after"),
        "truncated": len(rows) > limit,
    }


def discussion(raw: object, post: str, limit: int) -> dict[str, Any]:
    if not isinstance(raw, list):
        raise ValueError("Reddit did not return a public discussion.")
    if len(cast(list[object], raw)) != 2:
        raise ValueError("Reddit did not return a public discussion.")
    values = cast(list[object], raw)
    posts = children(values[0])
    if len(posts) != 1:
        raise ProviderError("not_found", "Reddit post is unavailable.")
    root = item(posts[0], "t3")
    if root["id"] != "t3_" + post:
        raise ValueError("Reddit returned another post.")
    roots = children(values[1])
    pending = [(row, 1, root["id"]) for row in roots[:100]]
    comments: list[dict[str, Any]] = []
    omitted = len(roots) > 100
    seen: set[str] = set()
    while pending and len(comments) < limit:
        row, depth, expected_parent = pending.pop(0)
        if row.get("kind") == "more":
            omitted = True
            continue
        comment = item(row, "t1")
        if (
            comment["id"] in seen
            or comment.get("link_id") != root["id"]
            or comment.get("parent_id") != expected_parent
        ):
            raise ValueError("Reddit returned an inconsistent comment tree.")
        seen.add(comment["id"])
        comments.append(comment)
        replies = mapping(row.get("data")).get("replies")
        if replies:
            if depth < 5:
                descendants = children(replies)
                omitted |= len(descendants) > 100
                pending.extend((reply, depth + 1, comment["id"]) for reply in descendants[:100])
            else:
                omitted = True
    return {
        "post": root,
        "comments": comments,
        "truncated": omitted or bool(pending),
        "coverage": (
            "Available public comments only; omitted expansions are not automatically fetched."
        ),
    }
