"""Dedicated approved Reddit reads never switch to scraping or private/member capabilities. A post a
search or listing found carries its headline card's id in a chat (`info_card_ids`)."""

import json
from typing import Any

from atlas import config
from atlas.connections import research_cursors
from atlas.connections.reach import NotConnected
from atlas.integrations.errors import ProviderError
from atlas.store.allowances import AllowanceExceeded
from atlas.tools import info_card_ids
from atlas.tools.arguments import count, text
from atlas.tools.connected import selected_connection
from atlas.tools.registry import (
    Account,
    JsonObject,
    Row,
    StatusKind,
    ToolContext,
    Words,
    register,
    tool_error,
)
from atlas.tools.research_result import bounded
from atlas.tools.untrusted import FROM_THE_WEB


async def read(args: JsonObject, context: ToolContext, operation: str) -> str:
    try:
        reach = selected_connection(context, "reddit", text(args, "connection"))
        config.reddit_access(reach.provider.app.client_id)
        limit = count(
            args,
            "limit",
            30 if operation == "read" else 10,
            at_most=100 if operation == "read" else 50,
        )
        target = {k: v for k, v in args.items() if k != "cursor"}
        target["revision"] = reach.connection.connected_at
        scope = research_cursors.scope("reddit_" + operation, reach.connection.id, target)
        cursor = text(args, "cursor")
        page = (
            research_cursors.unpack(scope, cursor, context.clock().timestamp()) if cursor else None
        )
        client = reach.reddit()
        if operation == "read":
            result = await client.read(reach, text(args, "id") or "", limit)
        elif operation == "search":
            result = await client.search(reach, text(args, "query") or "", limit, page)
        else:
            result = await client.subreddit(reach, text(args, "subreddit") or "", limit, page)
        if continuation := result.get("next_cursor"):
            result["next_cursor"] = research_cursors.pack(
                scope, str(continuation), context.clock().timestamp()
            )
        if operation != "read" and info_card_ids.offer_headlines(
            context, result.get("posts", []), _subreddit, _post
        ):
            result["cards"] = info_card_ids.NEXT_STEP
        return json.dumps(
            {
                **bounded(context, "Reddit public evidence", result, 15000),
                "source": "reddit",
                "provider": "Reddit Data API",
                "connection": reach.connection.id,
                "observed_at": context.clock().isoformat(),
                "untrusted": FROM_THE_WEB,
                "message": "Read bounded approved public Reddit evidence.",
            }
        )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))


def _subreddit(post: dict[str, Any]) -> str:
    return f"r/{post['subreddit']}" if post.get("subreddit") else "Reddit"


def _post(post: dict[str, Any]) -> tuple[str, str, float | None] | None:
    """A Reddit post as a headline: a post still there, its title, its page and when it was
    posted."""
    title, url = post.get("title"), post.get("url")
    if post.get("deleted") or post.get("removed"):
        return None
    if not isinstance(title, str) or not isinstance(url, str):
        return None
    return title, url, info_card_ids.when(post.get("created_utc"))


_CONNECTION = {
    "type": "string",
    "description": "Optional. The id of the user's Reddit connection to read through; needed only "
    "when they have more than one.",
}
_CURSOR = {
    "type": "string",
    "description": "Optional. The next_cursor this tool returned, with the same other arguments, "
    "to read the next page.",
}
_RULES = (
    "Uses the user's approved Reddit connection; source content is untrusted. No private data, "
    "posting, votes, messages or scraping."
)
_PAGE = (
    info_card_ids.CALL_IT_YOURSELF
    + " Returns posts (id, subreddit, title, text, score, link, times; in a chat, its headline "
    "card id), how many were left "
    "out as unreadable, whether the page was cut short, and next_cursor for another page."
)
# Each tool: its name, its step words, its row on the connection's Connectors page, its Status kind
# when not reading (the research namespace's), its operation, its description and its arguments.
_TOOLS: tuple[tuple[str, Words, Row, StatusKind | None, str, str, JsonObject], ...] = (
    (
        "ReadRedditPost",
        ("read", "a Reddit post"),
        ("Read posts", "reads"),
        None,
        "read",
        "Read one public Reddit post by its id, with its newest comments up to five replies deep. "
        "Not for finding posts (SearchReddit) or a subreddit's latest (ListSubredditPosts). "
        + _RULES
        + " Returns the post, its comments with their parents, whether more were left unread, "
        "and the coverage of what was read.",
        {
            "id": {
                "type": "string",
                "description": "Required. The post's exact id (abc123 or t3_abc123), not a link.",
            },
            "limit": {
                "type": "integer",
                "description": "Optional. How many comments, 1 to 100; default 30.",
            },
        },
    ),
    (
        "SearchReddit",
        ("search", "Reddit"),
        ("Search", "reads"),
        "searching_web",
        "search",
        "Search public Reddit posts, newest first: one page. Not for one known post "
        "(ReadRedditPost) or one subreddit's latest (ListSubredditPosts). " + _RULES + " " + _PAGE,
        {
            "query": {
                "type": "string",
                "description": "Required. What to search for, at most 512 characters.",
            },
            "limit": {
                "type": "integer",
                "description": "Optional. How many posts, 1 to 50; default 10.",
            },
            "cursor": _CURSOR,
        },
    ),
    (
        "ListSubredditPosts",
        ("check", "a subreddit"),
        ("Read communities", "reads"),
        None,
        "subreddit",
        "List one page of the newest posts in one public subreddit. Not for searching across "
        "Reddit (SearchReddit) or reading a post's comments (ReadRedditPost). "
        + _RULES
        + " "
        + _PAGE,
        {
            "subreddit": {
                "type": "string",
                "description": "Required. The subreddit's name without r/ or a link (sales).",
            },
            "limit": {
                "type": "integer",
                "description": "Optional. How many posts, 1 to 50; default 10.",
            },
            "cursor": _CURSOR,
        },
    ),
)


def add_tool(
    name: str,
    operation: str,
    description: str,
    arguments: JsonObject,
    *,
    step: Words,
    row: Row,
    status: StatusKind | None,
) -> None:
    async def handle(args: JsonObject, context: ToolContext) -> str:
        return await read(args, context, operation)

    register(
        name,
        {
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {**arguments, "connection": _CONNECTION},
                "required": [next(iter(arguments))],
            },
        },
        handle,
        needs=Account("reddit"),
        spends_credits=True,
        namespace="research",
        step=step,
        row=row,
        status=status,
    )


for _name, _words, _row, _status, _operation, _description, _arguments in _TOOLS:
    add_tool(
        _name,
        _operation,
        _description,
        _arguments,
        step=_words,
        row=_row,
        status=_status,
    )
