"""Selected public TikTok content endpoints and identity-preserving evidence."""

import re
from typing import Any, cast

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.research_http import read_json
from atlas.integrations.scrapecreators import PAGE_MOST, handle


def video(raw: dict[str, Any]) -> dict[str, Any]:
    identifier = str(raw.get("aweme_id", ""))
    if not re.fullmatch(r"[0-9]{1,25}", identifier):
        raise ProviderError("failed", "TikTok returned incomplete video identity.")
    author = raw.get("author")
    author = cast(dict[str, Any], author) if isinstance(author, dict) else {}
    name = handle(str(author.get("unique_id") or author.get("uniqueId") or ""))
    return {
        "id": identifier,
        "url": "https://www.tiktok.com/@" + name + "/video/" + identifier,
        "text": raw.get("desc"),
        "published_at": raw.get("create_time"),
        "author": name,
        "statistics": raw.get("statistics"),
    }


def search_filters(query: str, date_posted: str, sort_by: str) -> dict[str, str | int]:
    if not query.strip() or len(query) > 1000:
        raise ValueError("query is required and must fit within 1000 characters.")
    if date_posted not in {
        "yesterday",
        "this-week",
        "this-month",
        "last-3-months",
        "last-6-months",
        "all-time",
    }:
        raise ValueError("Choose a supported date_posted filter.")
    if sort_by not in {"relevance", "most-liked", "date-posted"}:
        raise ValueError("Choose relevance, most-liked or date-posted for sort_by.")
    return {"query": query, "date_posted": date_posted, "sort_by": sort_by}


async def search(
    http: httpx.AsyncClient,
    key: str,
    query: str,
    date_posted: str,
    sort_by: str,
    cursor: str | None,
) -> dict[str, Any]:
    params = search_filters(query, date_posted, sort_by)
    if cursor:
        if not re.fullmatch(r"[0-9]{1,20}", cursor):
            raise ValueError("Invalid TikTok continuation.")
        params["cursor"] = cursor
    raw = await read_json(
        http,
        "https://api.scrapecreators.com/v1/tiktok/search/keyword",
        params=params,
        headers={"x-api-key": key},
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete search evidence.")
    raw = cast(dict[str, Any], raw)
    if raw.get("success") is not True or not isinstance(raw.get("search_item_list"), list):
        raise ProviderError("failed", "ScrapeCreators could not search these public videos.")
    entries = cast(list[object], raw["search_item_list"])
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    for entry in entries[:PAGE_MOST]:
        record = cast(dict[str, Any], entry).get("aweme_info") if isinstance(entry, dict) else None
        if not isinstance(record, dict):
            problems.append("One result lacks video evidence.")
            continue
        try:
            item = video(cast(dict[str, Any], record))
            if not any(existing["id"] == item["id"] for existing in found):
                found.append(item)
        except (ProviderError, ValueError):
            problems.append("One result lacks a public video identity.")
    return {
        "videos": found,
        "problems": problems,
        "truncated": len(entries) > PAGE_MOST,
        "next_cursor": str(raw["cursor"]) if entries and raw.get("cursor") else None,
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
        "coverage_notice": "TikTok search can repeat or omit results; this is one bounded page.",
    }


def video_url(name: str, identifier: str) -> str:
    name = handle(name)
    if not re.fullmatch(r"[0-9]{1,25}", identifier):
        raise ValueError("Choose a numeric TikTok video id.")
    return "https://www.tiktok.com/@" + name + "/video/" + identifier


async def read(http: httpx.AsyncClient, key: str, name: str, identifier: str) -> dict[str, Any]:
    url = video_url(name, identifier)
    raw = await read_json(
        http,
        "https://api.scrapecreators.com/v2/tiktok/video",
        params={"url": url, "get_transcript": "false"},
        headers={"x-api-key": key},
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete video evidence.")
    raw = cast(dict[str, Any], raw)
    if raw.get("success") is not True or not isinstance(raw.get("aweme_detail"), dict):
        raise ProviderError(
            "not_found",
            "This TikTok video is unavailable from the provider; this does not prove deletion.",
        )
    item = video(cast(dict[str, Any], raw["aweme_detail"]))
    if item["id"] != identifier or item["url"].lower() != url.lower():
        raise ProviderError("failed", "ScrapeCreators returned an inconsistent video identity.")
    return {
        "video": item,
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
    }


def transcript_language(language: str) -> str:
    if not re.fullmatch(r"[a-z]{2}", language):
        raise ValueError("Choose a two-letter transcript language, such as en or es.")
    return language


async def transcript(
    http: httpx.AsyncClient, key: str, name: str, identifier: str, language: str
) -> dict[str, Any]:
    url = video_url(name, identifier)
    language = transcript_language(language)
    raw = await read_json(
        http,
        "https://api.scrapecreators.com/v1/tiktok/video/transcript",
        params={"url": url, "language": language, "use_ai_as_fallback": "false"},
        headers={"x-api-key": key},
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete transcript evidence.")
    raw = cast(dict[str, Any], raw)
    if raw.get("success") is not True:
        raise ProviderError(
            "not_found", "TikTok transcript unavailable; no AI fallback was requested."
        )
    if str(raw.get("id", "")) != identifier:
        raise ProviderError(
            "failed", "ScrapeCreators returned an inconsistent transcript identity."
        )
    text = raw.get("transcript")
    text = text if isinstance(text, str) and text.strip() else None
    return {
        "id": identifier,
        "url": url,
        "transcript": text,
        "text_type": "webvtt" if text and text.lstrip().startswith("WEBVTT") else "plain_text",
        "availability": "available" if text else "missing",
        "requested_language": language,
        "language": raw.get("language"),
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
    }


def comment_id(value: str | None) -> str | None:
    if value is not None and not re.fullmatch(r"[0-9]{1,25}", value):
        raise ValueError("Choose a numeric TikTok comment id.")
    return value


async def comments(
    http: httpx.AsyncClient,
    key: str,
    name: str,
    identifier: str,
    parent: str | None,
    cursor: str | None,
) -> dict[str, Any]:
    url = video_url(name, identifier)
    comment_id(parent)
    params: dict[str, str | int] = {"url": url}
    if parent is not None:
        params["comment_id"] = parent
    if cursor:
        if not re.fullmatch(r"[0-9]{1,20}", cursor):
            raise ValueError("Invalid TikTok continuation.")
        params["cursor"] = cursor
    path = "/v1/tiktok/video/comment/replies" if parent else "/v1/tiktok/video/comments"
    raw = await read_json(
        http, "https://api.scrapecreators.com" + path, params=params, headers={"x-api-key": key}
    )
    if not isinstance(raw, dict):
        raise ProviderError("failed", "ScrapeCreators returned incomplete comment evidence.")
    raw = cast(dict[str, Any], raw)
    if raw.get("success") is not True or not isinstance(raw.get("comments"), list):
        raise ProviderError("failed", "TikTok comments are unavailable from the provider.")
    entries = cast(list[object], raw["comments"])
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    for item in entries[:PAGE_MOST]:
        if not isinstance(item, dict):
            problems.append("One comment lacks evidence.")
            continue
        item = cast(dict[str, Any], item)
        cid = str(item.get("cid", ""))
        if not re.fullmatch(r"[0-9]{1,25}", cid) or str(item.get("aweme_id", "")) != identifier:
            problems.append("One comment lacks a matching public identity.")
            continue
        reported_parent = str(item.get("reply_id") or parent or "0")
        if parent and reported_parent != parent:
            problems.append("One reply does not match the requested parent.")
            continue
        found.append(
            {
                "id": cid,
                "video_id": identifier,
                "url": url,
                "text": item.get("text"),
                "published_at": item.get("create_time"),
                "parent_comment": reported_parent,
                "reply_count": item.get("reply_comment_total"),
                "language": item.get("comment_language"),
                "hidden": item.get("no_show"),
                "status": item.get("status"),
            }
        )
    return {
        "comments": found,
        "problems": problems,
        "truncated": len(entries) > PAGE_MOST,
        "next_cursor": str(raw["cursor"]) if raw.get("has_more") and raw.get("cursor") else None,
        "credits_charged": raw.get("credits_charged"),
        "credits_remaining": raw.get("credits_remaining"),
        "cached": raw.get("cached", False),
        "cached_at": raw.get("cached_at"),
        "coverage_notice": (
            "One bounded comment page; an empty page does not prove there are no "
            "comments. Replies are read explicitly rather than crawling every "
            "thread."
        ),
    }
