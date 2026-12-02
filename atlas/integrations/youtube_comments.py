"""Bounded public YouTube comments preserve threading and omit private identity or media."""

from typing import Any

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.research_http import read_json
from atlas.integrations.youtube import identifier, mapping, refusals


class CommentsDisabled(ProviderError):
    """A disabled discussion is distinct from project permission and quota failures."""


def comment(raw: object, video: str, parent: str | None) -> dict[str, Any]:
    raw = mapping(raw)
    value = identifier("comment", str(raw.get("id") or ""))
    snippet = mapping(raw.get("snippet"))
    if snippet.get("videoId", video) != video or snippet.get("parentId", parent) != parent:
        raise ValueError("Inconsistent public YouTube comment parent/video identity.")
    return {
        "id": value,
        "parent_id": parent,
        "video_id": video,
        "url": "https://www.youtube.com/watch?v=" + video + "&lc=" + value,
        **{
            target: snippet[key]
            for key, target in {
                "textDisplay": "text",
                "authorDisplayName": "author",
                "publishedAt": "published_at",
                "updatedAt": "updated_at",
                "likeCount": "like_count",
            }.items()
            if key in snippet
        },
    }


async def comments(
    http: httpx.AsyncClient,
    key: str,
    video: str,
    parent: str | None,
    limit: int,
    cursor: str | None,
) -> dict[str, Any]:
    video = identifier("video", video)
    params: dict[str, str | int] = {
        "key": key,
        "part": "snippet",
        "maxResults": limit,
        "textFormat": "plainText",
    }
    if parent:
        params["parentId"] = identifier("comment", parent)
    else:
        params["videoId"] = video
        params["order"] = "time"
    if cursor:
        params["pageToken"] = cursor
    try:
        raw = mapping(
            await read_json(
                http,
                "https://www.googleapis.com/youtube/v3/"
                + ("comments" if parent else "commentThreads"),
                params=params,
                refusals={
                    **refusals(),
                    "commentsDisabled": CommentsDisabled(
                        "not_allowed", "YouTube comments are disabled.", status=403
                    ),
                },
            )
        )
    except CommentsDisabled:
        return {
            "comments": [],
            "availability": "disabled",
            "next_cursor": None,
            "coverage": "The provider reports comments disabled; this is not an empty discussion.",
        }

    if not isinstance(raw.get("items"), list):
        raise ProviderError("failed", "YouTube did not return a public comment page.")
    results: list[dict[str, Any]] = []
    problems: list[str] = []
    for entry in raw["items"][:limit]:
        try:
            if parent:
                results.append(comment(entry, video, parent))
            else:
                entry = mapping(entry)
                snippet = mapping(entry.get("snippet"))
                if snippet.get("videoId") != video:
                    raise ValueError("Inconsistent YouTube comment thread video.")
                results.append(
                    {
                        **comment(snippet.get("topLevelComment"), video, None),
                        "thread_id": str(entry.get("id", "")),
                        "reply_count": snippet.get("totalReplyCount"),
                    }
                )
        except ValueError as error:
            problems.append(str(error))
    return {
        "comments": results,
        "problems": problems,
        "next_cursor": raw.get("nextPageToken"),
        "availability": "available",
        "coverage": "One bounded public comment page. Reply counts "
        "do not imply replies were fetched; empty results do not prove absence of all comments.",
    }
