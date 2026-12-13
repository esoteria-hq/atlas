"""Selected public YouTube Data API reads with a project key; no Google account OAuth."""

import re
from collections.abc import Mapping
from typing import Any, cast

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.research_http import read_json


def youtube_app() -> OAuthApp:
    return OAuthApp(
        provider="youtube",
        name="YouTube Data API",
        client_id="",
        client_secret="",
        authorize_url="",
        token_url="",
        scopes=(),
    )


async def check_key(_: httpx.AsyncClient, key: str, settings: Mapping[str, str]) -> KeyAccount:
    project = settings.get("project", "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{5,62}", project):
        raise KeyRefused("Enter the Google project ID that owns this restricted YouTube key.")
    if not 8 <= len(key) <= 4096 or any(c.isspace() for c in key):
        raise KeyRefused("Paste the restricted project API key without spaces.")
    return KeyAccount(
        key=project,
        name=project,
        notice="Unverified project key. Requested reads verify "
        "access and consume quota. This is a project credential, not a Google account sign-in; "
        "transcripts require a separate ScrapeCreators connection.",
    )


def refusals() -> dict[str, ProviderError]:
    return {
        "keyInvalid": ProviderError(
            "needs_reconnect", "YouTube refused this project key; reconnect it.", status=403
        ),
        "accessNotConfigured": ProviderError(
            "not_allowed",
            "Enable YouTube Data API v3 on the project and check key restrictions.",
            status=403,
        ),
        "quotaExceeded": ProviderError(
            "not_allowed",
            (
                "YouTube project quota is exhausted; check the console or wait for "
                "its reset. Extra quota requires Google's audit."
            ),
            status=403,
        ),
        "dailyLimitExceeded": ProviderError(
            "not_allowed",
            "YouTube project daily quota is exhausted; check the console allocation.",
            status=403,
        ),
    }


def identifier(kind: str, value: str) -> str:
    pattern = {
        "video": r"[A-Za-z0-9_-]{11}",
        "channel": r"UC[A-Za-z0-9_-]{22}",
        "playlist": r"[A-Za-z0-9_-]{10,100}",
        "comment": r"[A-Za-z0-9_-]{5,150}",
    }.get(kind)
    if pattern is None or not re.fullmatch(pattern, value):
        raise ValueError("Use an exact public YouTube " + kind + " ID, not a URL.")
    return value


def mapping(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Malformed YouTube object.")
    return cast(dict[str, Any], value)


def item(raw: dict[str, Any], kind: str) -> dict[str, Any]:
    source_id = raw.get("id")
    if isinstance(source_id, dict):
        source_id = cast(dict[str, Any], source_id).get(kind + "Id")
    value = identifier(kind, str(source_id or ""))
    snippet = mapping(raw.get("snippet") or {})
    url = {
        "video": "https://www.youtube.com/watch?v=",
        "channel": "https://www.youtube.com/channel/",
        "playlist": "https://www.youtube.com/playlist?list=",
    }[kind] + value
    return {
        "id": value,
        "kind": kind,
        "url": url,
        **{
            target: snippet[key]
            for key, target in {
                "title": "title",
                "description": "description",
                "publishedAt": "published_at",
                "channelId": "channel_id",
                "channelTitle": "channel_title",
            }.items()
            if key in snippet
        },
    }


_SNIPPET_FIELDS = "snippet(title,description,publishedAt,channelId,channelTitle)"
_SEARCH_FIELDS = f"nextPageToken,items(id,{_SNIPPET_FIELDS})"
_DETAIL_FIELDS = {
    "video": f"items(id,{_SNIPPET_FIELDS},contentDetails(duration),statistics)",
    "channel": f"items(id,{_SNIPPET_FIELDS},contentDetails(relatedPlaylists/uploads),statistics)",
    "playlist": f"items(id,{_SNIPPET_FIELDS},contentDetails(itemCount))",
}
_PLAYLIST_FIELDS = (
    "nextPageToken,items(id,"
    "snippet(title,description,publishedAt,channelId,channelTitle,position,resourceId/videoId),"
    "contentDetails(videoId,videoPublishedAt))"
)


def _items(raw: dict[str, Any], failure: str) -> list[Any]:
    # Partial-response `fields` masks omit `items` (and can leave an empty body) on 0 results.
    found = raw.get("items")
    if found is None:
        return []
    if not isinstance(found, list):
        raise ProviderError("failed", failure)
    return cast(list[Any], found)


async def search(
    http: httpx.AsyncClient, key: str, query: str, kind: str, limit: int, cursor: str | None
) -> dict[str, Any]:
    if kind not in {"video", "channel", "playlist"} or not query.strip() or len(query) > 1000:
        raise ValueError("Choose video, channel or playlist and a query within 1000 characters.")
    params: dict[str, str | int] = {
        "key": key,
        "part": "snippet",
        "q": query,
        "type": kind,
        "maxResults": limit,
        "fields": _SEARCH_FIELDS,
    }
    if cursor:
        params["pageToken"] = cursor
    raw = await read_json(
        http, "https://www.googleapis.com/youtube/v3/search", params=params, refusals=refusals()
    )
    raw = mapping(raw)
    raw_items = _items(raw, "YouTube did not return a readable search page.")
    items: list[dict[str, Any]] = []
    problems: list[str] = []
    for entry in raw_items[:limit]:
        try:
            if not isinstance(entry, dict):
                raise ValueError("Malformed YouTube search item.")
            items.append(item(cast(dict[str, Any], entry), kind))
        except ValueError as error:
            problems.append(str(error))
    return {
        "items": items,
        "problems": problems,
        "next_cursor": raw.get("nextPageToken"),
        "coverage": (
            "One public search page; indexing and availability may lag. Captions are separate."
        ),
    }


async def detail(http: httpx.AsyncClient, key: str, kind: str, value: str) -> dict[str, Any]:
    value = identifier(kind, value)
    endpoint = {"video": "videos", "channel": "channels", "playlist": "playlists"}.get(kind)
    if endpoint is None:
        raise ValueError("Choose video, channel or playlist metadata.")
    raw = await read_json(
        http,
        "https://www.googleapis.com/youtube/v3/" + endpoint,
        params={
            "key": key,
            "part": "snippet,contentDetails,statistics"
            if kind != "playlist"
            else "snippet,contentDetails",
            "id": value,
            "fields": _DETAIL_FIELDS[kind],
        },
        refusals=refusals(),
    )
    raw = mapping(raw)
    raw_items = _items(raw, "YouTube did not return public metadata.")
    if not raw_items:
        return {
            "availability": "unavailable",
            "id": value,
            "kind": kind,
            "coverage": (
                "The item may be private, deleted or unavailable; absence does not prove which."
            ),
        }
    if len(raw_items) != 1 or not isinstance(raw_items[0], dict):
        raise ProviderError("failed", "YouTube returned inconsistent source identity.")
    entry: dict[str, Any] = cast(dict[str, Any], raw_items[0])
    result = item(entry, kind)
    if result["id"] != value:
        raise ProviderError("failed", "YouTube returned inconsistent source identity.")
    details = mapping(entry.get("contentDetails") or {})
    if kind == "channel":
        uploads = mapping(details.get("relatedPlaylists", {})).get("uploads")
        if uploads:
            result["uploads_playlist_id"] = identifier("playlist", str(uploads))
    elif kind == "video":
        result["duration"] = details.get("duration")
    else:
        result["item_count"] = details.get("itemCount")
    if isinstance(entry.get("statistics"), dict):
        result["statistics"] = entry["statistics"]
    return {
        "item": result,
        "availability": "available",
        "coverage": "Public metadata only; captions require a separate capability.",
    }


async def playlist(
    http: httpx.AsyncClient, key: str, value: str, limit: int, cursor: str | None
) -> dict[str, Any]:
    value = identifier("playlist", value)
    params: dict[str, str | int] = {
        "key": key,
        "part": "snippet,contentDetails",
        "playlistId": value,
        "maxResults": limit,
        "fields": _PLAYLIST_FIELDS,
    }
    if cursor:
        params["pageToken"] = cursor
    raw = mapping(
        await read_json(
            http,
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params=params,
            refusals=refusals(),
        )
    )
    raw_items = _items(raw, "YouTube did not return a playlist page.")
    results: list[dict[str, Any]] = []
    problems: list[str] = []
    for entry in raw_items[:limit]:
        try:
            entry = mapping(entry)
            snippet, details = mapping(entry.get("snippet")), mapping(entry.get("contentDetails"))
            video_id = details.get("videoId") or mapping(snippet.get("resourceId")).get("videoId")
            video = item(
                {
                    "id": video_id,
                    "snippet": {**snippet, "publishedAt": details.get("videoPublishedAt")},
                },
                "video",
            )
            results.append(
                {
                    **video,
                    "entry_id": str(entry.get("id", "")),
                    "playlist_id": value,
                    "added_at": snippet.get("publishedAt"),
                    "position": snippet.get("position"),
                }
            )
        except ValueError as error:
            problems.append(str(error))
    return {
        "items": results,
        "problems": problems,
        "next_cursor": raw.get("nextPageToken"),
        "coverage": (
            "One bounded public playlist page; unavailable entries may be "
            "omitted or lack video metadata."
        ),
    }
