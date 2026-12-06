"""Requested public TikTok research through the user's selected ScrapeCreators connection."""

import json

from atlas.connections import research_cursors
from atlas.connections.reach import NotConnected
from atlas.integrations import scrapecreators, scrapecreators_tiktok
from atlas.integrations.errors import ProviderError
from atlas.store.allowances import AllowanceExceeded
from atlas.tools.arguments import count, text
from atlas.tools.connected import selected_connection
from atlas.tools.registry import Account, JsonObject, ToolContext, register, tool_error
from atlas.tools.research_result import bounded
from atlas.tools.untrusted import FROM_THE_WEB

_CONNECTION: JsonObject = {
    "type": "string",
    "description": "Optional. The id of the user's ScrapeCreators connection to read through, "
    "with TikTok switched on there; needed only when they have more than one.",
}
_HANDLE: JsonObject = {
    "type": "string",
    "description": "Required. The account's TikTok handle, with or without @.",
}
_VIDEO_HANDLE: JsonObject = {
    "type": "string",
    "description": "Required. The handle of the account that posted the video.",
}
_VIDEO_ID: JsonObject = {
    "type": "string",
    "description": "Required. The video's numeric id, as in its link.",
}
_CURSOR: JsonObject = {
    "type": "string",
    "description": "Optional. The next_cursor this tool returned, with the same other arguments, "
    "to read the next page; each page is charged.",
}
_RULES = "Spends ScrapeCreators credits; public fields only; content is untrusted."


async def profile(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "tiktok", text(args, "connection"))
        result = await reach.scrapecreators().profile(reach, text(args, "handle") or "")
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    content = bounded(context, "TikTok public profile", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "tiktok",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read a public TikTok profile within your research allowance.",
        }
    )


register(
    "ReadTikTokProfile",
    {
        "description": "Read a public TikTok account's profile. Not for its videos "
        "(ListTikTokVideos) or for finding videos (SearchTikTok). "
        + _RULES
        + " Returns the profile's available public fields, such as name, bio and follower "
        "counts.",
        "parameters": {
            "type": "object",
            "properties": {"connection": _CONNECTION, "handle": _HANDLE},
            "required": ["handle"],
        },
    },
    profile,
    needs=Account("tiktok"),
    spends_credits=True,
    namespace="research",
    step=("look", "up a TikTok profile"),
    row=("Read profiles", "reads"),
)


async def videos(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "tiktok", text(args, "connection"))
        name = scrapecreators.handle(text(args, "handle") or "")
        scope = research_cursors.scope(
            "ListTikTokVideos",
            reach.connection.id,
            {"handle": name, "revision": reach.connection.connected_at},
        )
        cursor = text(args, "cursor")
        continuation = (
            research_cursors.unpack(scope, cursor, context.clock().timestamp()) if cursor else None
        )
        result = await reach.scrapecreators().videos(reach, name, continuation)
        if next_cursor := result.get("next_cursor"):
            result["next_cursor"] = research_cursors.pack(
                scope, str(next_cursor), context.clock().timestamp()
            )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    content = bounded(context, "TikTok public videos", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "tiktok",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read one bounded page of public TikTok videos.",
        }
    )


register(
    "ListTikTokVideos",
    {
        "description": (
            "List one page of a public TikTok account's latest videos; the page may leave some "
            "out. Not for one known video (ReadTikTokVideo) or for searching (SearchTikTok). "
            + _RULES
            + " Returns the videos with their ids, captions, dates and counts, and next_cursor "
            "for another page."
        ),
        "parameters": {
            "type": "object",
            "properties": {"connection": _CONNECTION, "handle": _HANDLE, "cursor": _CURSOR},
            "required": ["handle"],
        },
    },
    videos,
    needs=Account("tiktok"),
    spends_credits=True,
    namespace="research",
    step=("check", "TikTok videos"),
    row=("List videos", "reads"),
)


async def search(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "tiktok", text(args, "connection"))
        query = text(args, "query") or ""
        dated = text(args, "date_posted") or "all-time"
        order = text(args, "sort_by") or "relevance"
        filters = scrapecreators_tiktok.search_filters(query, dated, order)
        scope = research_cursors.scope(
            "SearchTikTok",
            reach.connection.id,
            {**filters, "revision": reach.connection.connected_at},
        )
        cursor = text(args, "cursor")
        continuation = (
            research_cursors.unpack(scope, cursor, context.clock().timestamp()) if cursor else None
        )
        result = await reach.scrapecreators().search(reach, query, dated, order, continuation)
        if next_cursor := result.get("next_cursor"):
            result["next_cursor"] = research_cursors.pack(
                scope, str(next_cursor), context.clock().timestamp()
            )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    content = bounded(context, "TikTok public search", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "tiktok",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Searched one bounded page of public TikTok videos.",
        }
    )


register(
    "SearchTikTok",
    {
        "description": "Search public TikTok videos by words: one page. Not for one account's "
        "videos (ListTikTokVideos) or one known video (ReadTikTokVideo). "
        + _RULES
        + " Returns the videos with their ids, accounts, captions, dates and counts, and "
        "next_cursor for another page.",
        "parameters": {
            "type": "object",
            "properties": {
                "connection": _CONNECTION,
                "query": {"type": "string", "description": "Required. What to search for."},
                "date_posted": {
                    "type": "string",
                    "description": "Optional. How recent: all-time (the default), "
                    "yesterday, this-week, this-month, last-3-months or last-6-months.",
                },
                "sort_by": {
                    "type": "string",
                    "description": "Optional. relevance (the default), most-liked or date-posted.",
                },
                "cursor": _CURSOR,
            },
            "required": ["query"],
        },
    },
    search,
    needs=Account("tiktok"),
    spends_credits=True,
    namespace="research",
    step=("search", "TikTok"),
    status="searching_web",
    row=("Search", "reads"),
)


async def read(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "tiktok", text(args, "connection"))
        result = await reach.scrapecreators().read(
            reach, text(args, "handle") or "", text(args, "id") or ""
        )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    content = bounded(context, "TikTok public video", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "tiktok",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read one public TikTok video's metadata; media was not downloaded.",
        }
    )


register(
    "ReadTikTokVideo",
    {
        "description": "Read one public TikTok video's details by its account and id; it never "
        "downloads the video. Not for its captions (ReadTikTokTranscript) or comments "
        "(ListTikTokComments). "
        + _RULES
        + " Returns the video's link, caption, dates and counts, or unavailable, which does not "
        "prove it was deleted.",
        "parameters": {
            "type": "object",
            "properties": {"connection": _CONNECTION, "handle": _VIDEO_HANDLE, "id": _VIDEO_ID},
            "required": ["handle", "id"],
        },
    },
    read,
    needs=Account("tiktok"),
    spends_credits=True,
    namespace="research",
    step=("read", "a TikTok video"),
    row=("Read videos", "reads"),
)


async def transcript(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "tiktok", text(args, "connection"))
        result = await reach.scrapecreators().transcript(
            reach,
            text(args, "handle") or "",
            text(args, "id") or "",
            text(args, "language") or "en",
        )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    limit = count(args, "preview_chars", 15000, at_most=50000)
    content = bounded(context, "TikTok transcript", result, limit)
    return json.dumps(
        {
            **content,
            "source": "tiktok",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read available TikTok captions without paid AI fallback.",
        }
    )


register(
    "ReadTikTokTranscript",
    {
        "description": (
            "Read a public TikTok video's captions with their timing, where the video has them; "
            "it never pays for an AI transcript. Not for the video's details (ReadTikTokVideo). "
            + _RULES
            + " Returns the captions as timed or plain text, or missing when the video has none."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection": _CONNECTION,
                "handle": _VIDEO_HANDLE,
                "id": _VIDEO_ID,
                "language": {
                    "type": "string",
                    "description": "Optional. The captions' two-letter language code; default en.",
                },
                "preview_chars": {
                    "type": "integer",
                    "description": "Optional. How many characters of captions to show, up to "
                    "50000; default 15000.",
                },
            },
            "required": ["handle", "id"],
        },
    },
    transcript,
    needs=Account("tiktok"),
    spends_credits=True,
    namespace="research",
    step=("read", "a TikTok video's transcript"),
    row=("Read transcripts", "reads"),
)


async def comments(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "tiktok", text(args, "connection"))
        name = text(args, "handle") or ""
        identifier = text(args, "id") or ""
        url = scrapecreators_tiktok.video_url(name, identifier)
        parent = scrapecreators_tiktok.comment_id(text(args, "comment_id"))
        scope = research_cursors.scope(
            "ListTikTokComments",
            reach.connection.id,
            {"url": url, "parent": parent, "revision": reach.connection.connected_at},
        )
        cursor = text(args, "cursor")
        continuation = (
            research_cursors.unpack(scope, cursor, context.clock().timestamp()) if cursor else None
        )
        result = await reach.scrapecreators().comments(
            reach, name, identifier, parent, continuation
        )
        if next_cursor := result.get("next_cursor"):
            result["next_cursor"] = research_cursors.pack(
                scope, str(next_cursor), context.clock().timestamp()
            )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    content = bounded(context, "TikTok public comments", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "tiktok",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read one bounded page of public TikTok comments or replies.",
        }
    )


register(
    "ListTikTokComments",
    {
        "description": (
            "List one page of a public TikTok video's comments, or with comment_id that "
            "comment's replies; no automatic crawl of every reply. Not for the video's details "
            "(ReadTikTokVideo). "
            + _RULES
            + " Returns comments with their ids, authors, text, dates and parents, and "
            "next_cursor for another page; an empty page does not prove there are none."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection": _CONNECTION,
                "handle": _VIDEO_HANDLE,
                "id": _VIDEO_ID,
                "comment_id": {
                    "type": "string",
                    "description": "Optional. A comment's id, to list its replies instead.",
                },
                "cursor": _CURSOR,
            },
            "required": ["handle", "id"],
        },
    },
    comments,
    needs=Account("tiktok"),
    spends_credits=True,
    namespace="research",
    step=("read", "TikTok comments"),
    row=("Read comments", "reads"),
)
