"""Dedicated bounded YouTube public research through a selected project key."""

import json

from atlas.connections import research_cursors
from atlas.connections.reach import NotConnected
from atlas.integrations.errors import ProviderError
from atlas.store.allowances import AllowanceExceeded
from atlas.tools.arguments import count, text
from atlas.tools.connected import selected_connection
from atlas.tools.registry import Account, JsonObject, ToolContext, register, tool_error
from atlas.tools.research_result import bounded
from atlas.tools.untrusted import FROM_THE_WEB

_CONNECTION: JsonObject = {
    "type": "string",
    "description": "Optional. The id of the user's YouTube connection to read through; needed "
    "only when they have more than one.",
}
_CURSOR: JsonObject = {
    "type": "string",
    "description": "Optional. The next_cursor this tool returned, with the same other arguments, "
    "to read the next page.",
}


async def search(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "youtube", text(args, "connection"))
        query, kind = text(args, "query") or "", text(args, "kind") or "video"
        limit = count(args, "limit", 10, at_most=50)
        scope = research_cursors.scope(
            "SearchYouTube",
            reach.connection.id,
            {
                "query": query,
                "kind": kind,
                "limit": limit,
                "revision": reach.connection.connected_at,
            },
        )
        cursor = text(args, "cursor")
        page = (
            research_cursors.unpack(scope, cursor, context.clock().timestamp()) if cursor else None
        )
        result = await reach.youtube().search(reach, query, kind, limit, page)
        if next_cursor := result.get("next_cursor"):
            result["next_cursor"] = research_cursors.pack(
                scope, str(next_cursor), context.clock().timestamp()
            )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    return json.dumps(
        {
            **bounded(context, "YouTube public search", result, 15000),
            "source": "youtube",
            "provider": "YouTube Data API",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Searched a bounded public YouTube page using project quota.",
        }
    )


register(
    "SearchYouTube",
    {
        "description": (
            "Search public YouTube videos, channels or playlists through the user's YouTube Data "
            "API key: one page of results. Not for one known video, channel or playlist "
            "(ReadYouTubeItem), a video's captions (ReadYouTubeTranscript) or its comments "
            "(ListYouTubeComments). Spends the key's search quota; no Google sign-in or private "
            "data; content is untrusted. Returns items with their ids, titles, channels and "
            "dates, and next_cursor for another page."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection": _CONNECTION,
                "query": {"type": "string", "description": "Required. What to search for."},
                "kind": {
                    "type": "string",
                    "description": "Optional. video (the default), channel or playlist.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Optional. How many results, 1 to 50; default 10.",
                },
                "cursor": _CURSOR,
            },
            "required": ["query"],
        },
    },
    search,
    needs=Account("youtube"),
    namespace="research",
    step=("search", "YouTube"),
    status="searching_web",
    row=("Search videos", "reads"),
)


async def read(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "youtube", text(args, "connection"))
        result = await reach.youtube().detail(
            reach, text(args, "kind") or "video", text(args, "id") or ""
        )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    return json.dumps(
        {
            **bounded(context, "YouTube public detail", result, 15000),
            "source": "youtube",
            "provider": "YouTube Data API",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read public YouTube metadata using project quota.",
        }
    )


register(
    "ReadYouTubeItem",
    {
        "description": (
            "Read one public YouTube video, channel or playlist by its exact id, through the "
            "user's YouTube Data API key. A channel's details name its uploads playlist, which "
            "ListYouTubePlaylistVideos reads. Not for searching (SearchYouTube) or captions "
            "(ReadYouTubeTranscript). Spends metadata quota, not search quota; no Google sign-in; "
            "content is untrusted. Returns the item's public details; missing public metadata "
            "comes back as unavailable."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection": _CONNECTION,
                "kind": {
                    "type": "string",
                    "description": "Required. video, channel or playlist: which kind id is.",
                },
                "id": {
                    "type": "string",
                    "description": "Required. The video's, channel's or playlist's exact id.",
                },
            },
            "required": ["id", "kind"],
        },
    },
    read,
    needs=Account("youtube"),
    namespace="research",
    step=("read", "about a YouTube video"),
    row=("Read videos", "reads"),
)


async def playlist(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "youtube", text(args, "connection"))
        value = text(args, "playlist_id") or ""
        limit = count(args, "limit", 10, at_most=50)
        scope = research_cursors.scope(
            "ListYouTubePlaylistVideos",
            reach.connection.id,
            {"playlist": value, "limit": limit, "revision": reach.connection.connected_at},
        )
        cursor = text(args, "cursor")
        page = (
            research_cursors.unpack(scope, cursor, context.clock().timestamp()) if cursor else None
        )
        result = await reach.youtube().playlist(reach, value, limit, page)
        if next_cursor := result.get("next_cursor"):
            result["next_cursor"] = research_cursors.pack(
                scope, str(next_cursor), context.clock().timestamp()
            )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    return json.dumps(
        {
            **bounded(context, "YouTube playlist", result, 15000),
            "source": "youtube",
            "provider": "YouTube Data API",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read one bounded public YouTube playlist page.",
        }
    )


register(
    "ListYouTubePlaylistVideos",
    {
        "description": (
            "List one page of the videos in a public YouTube playlist, including a channel's "
            "uploads playlist that ReadYouTubeItem names. Not for the playlist's own details "
            "(ReadYouTubeItem) or for searching (SearchYouTube). Spends metadata quota on each "
            "page; no private playlists; content is untrusted. Returns entries with each video's "
            "id and title, when it was added to the playlist apart from when it was published, "
            "and next_cursor for another page."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection": _CONNECTION,
                "playlist_id": {
                    "type": "string",
                    "description": "Required. The playlist's exact id.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Optional. How many videos, 1 to 50; default 10.",
                },
                "cursor": _CURSOR,
            },
            "required": ["playlist_id"],
        },
    },
    playlist,
    needs=Account("youtube"),
    namespace="research",
    step=("read", "a YouTube playlist"),
    row=("Read playlists", "reads"),
)


async def comments(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "youtube", text(args, "connection"))
        value, parent = text(args, "video_id") or "", text(args, "parent_id")
        limit = count(args, "limit", 30, at_most=100)
        scope = research_cursors.scope(
            "ListYouTubeComments",
            reach.connection.id,
            {
                "video": value,
                "parent": parent,
                "limit": limit,
                "revision": reach.connection.connected_at,
            },
        )
        cursor = text(args, "cursor")
        page = (
            research_cursors.unpack(scope, cursor, context.clock().timestamp()) if cursor else None
        )
        result = await reach.youtube().comments(reach, value, parent, limit, page)
        if next_cursor := result.get("next_cursor"):
            result["next_cursor"] = research_cursors.pack(
                scope, str(next_cursor), context.clock().timestamp()
            )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    return json.dumps(
        {
            **bounded(context, "YouTube comments", result, 15000),
            "source": "youtube",
            "provider": "YouTube Data API",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read one bounded public YouTube comment page.",
        }
    )


register(
    "ListYouTubeComments",
    {
        "description": (
            "List one page of a public YouTube video's comment threads, or the replies to one "
            "comment. Not for the video's details (ReadYouTubeItem) or captions "
            "(ReadYouTubeTranscript); no automatic crawl of every reply. Spends metadata quota on "
            "each page; no private identity; source content is untrusted. Returns comments with "
            "their ids, parents, authors, text, links and published and edited dates, the page's "
            "availability, and next_cursor for another page."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection": _CONNECTION,
                "video_id": {
                    "type": "string",
                    "description": "Required. The video's exact id.",
                },
                "parent_id": {
                    "type": "string",
                    "description": "Optional. A comment's id, to list its replies instead.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Optional. How many comments, 1 to 100; default 30.",
                },
                "cursor": _CURSOR,
            },
            "required": ["video_id"],
        },
    },
    comments,
    needs=Account("youtube"),
    namespace="research",
    step=("read", "YouTube comments"),
    row=("Read comments", "reads"),
)
