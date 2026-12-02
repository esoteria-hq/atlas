"""Selected public LinkedIn APIs; interactive reads disclose the provider's limited fields."""

import json

from atlas.connections import research_cursors
from atlas.connections.reach import NotConnected
from atlas.integrations import scrapecreators_linkedin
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
    "with LinkedIn switched on there; needed only when they have more than one.",
}
_COMPANY: JsonObject = {
    "type": "string",
    "description": "Required. The company's name in its page's link (acme in "
    "linkedin.com/company/acme).",
}
_RULES = (
    "Spends ScrapeCreators credits; public fields only, no LinkedIn sign-in; content is untrusted."
)


async def profile(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "linkedin", text(args, "connection"))
        result = await reach.scrapecreators().linkedin_profile(
            reach, text(args, "slug") or "", count(args, "limit", 10, at_most=50)
        )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    content = bounded(context, "LinkedIn public profile", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "linkedin",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read limited public LinkedIn fields; career data is unavailable.",
        }
    )


register(
    "ReadLinkedInProfile",
    {
        "description": (
            "Read a person's public LinkedIn profile, the fields anyone signed out can see, and "
            "their recent public posts. Their job title and work history are not available: for "
            "those use a data partner's or an app's people lookup. Not for a company "
            "(ReadLinkedInCompany). " + _RULES + " Returns the profile's public fields and posts."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection": _CONNECTION,
                "slug": {
                    "type": "string",
                    "description": "Required. The profile's name in its link (jane-doe in "
                    "linkedin.com/in/jane-doe).",
                },
                "limit": {
                    "type": "integer",
                    "description": "Optional. How many recent posts, 1 to 50; default 10.",
                },
            },
            "required": ["slug"],
        },
    },
    profile,
    needs=Account("linkedin"),
    spends_credits=True,
    namespace="research",
    step=("look", "up a LinkedIn profile"),
    status="people",
    row=("Read profiles", "reads"),
)


async def company(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "linkedin", text(args, "connection"))
        result = await reach.scrapecreators().linkedin_company(reach, text(args, "slug") or "")
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    content = bounded(context, "LinkedIn public company", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "linkedin",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read a public LinkedIn company page within your allowance.",
        }
    )


register(
    "ReadLinkedInCompany",
    {
        "description": "Read a company's public LinkedIn page. Not for its posts "
        "(ListLinkedInCompanyPosts) or a person (ReadLinkedInProfile). "
        + _RULES
        + " Returns the page's public fields, such as name, description, size, industry and "
        "headquarters.",
        "parameters": {
            "type": "object",
            "properties": {"connection": _CONNECTION, "slug": _COMPANY},
            "required": ["slug"],
        },
    },
    company,
    needs=Account("linkedin"),
    spends_credits=True,
    namespace="research",
    step=("look", "up a company on LinkedIn"),
    row=("Read companies", "reads"),
)


async def posts(args: JsonObject, context: ToolContext) -> str:
    try:
        reach = selected_connection(context, "linkedin", text(args, "connection"))
        slug = text(args, "slug") or ""
        url = scrapecreators_linkedin.public_url("company", slug)
        scope = research_cursors.scope(
            "ListLinkedInCompanyPosts",
            reach.connection.id,
            {"url": url, "revision": reach.connection.connected_at},
        )
        cursor = text(args, "cursor")
        page = (
            int(research_cursors.unpack(scope, cursor, context.clock().timestamp()))
            if cursor
            else 1
        )
        result = await reach.scrapecreators().linkedin_posts(reach, slug, page)
        if next_cursor := result.get("next_cursor"):
            result["next_cursor"] = research_cursors.pack(
                scope, str(next_cursor), context.clock().timestamp()
            )
    except (ValueError, NotConnected, ProviderError, AllowanceExceeded) as error:
        return tool_error(str(error))
    content = bounded(context, "LinkedIn public posts", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "linkedin",
            "provider": "ScrapeCreators",
            "connection": reach.connection.id,
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read one bounded page of public LinkedIn company posts.",
        }
    )


register(
    "ListLinkedInCompanyPosts",
    {
        "description": (
            "List one page of a company's public LinkedIn posts, newest first; at most seven "
            "pages in all. Not for the company's page (ReadLinkedInCompany). "
            + _RULES
            + " Returns the posts with their ids, text, dates and links, and next_cursor for "
            "another charged page."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "connection": _CONNECTION,
                "slug": _COMPANY,
                "cursor": {
                    "type": "string",
                    "description": "Optional. The next_cursor this tool returned for the same "
                    "company, to read the next page; each page is charged.",
                },
            },
            "required": ["slug"],
        },
    },
    posts,
    needs=Account("linkedin"),
    spends_credits=True,
    namespace="research",
    step=("read", "LinkedIn posts"),
    row=("Read posts", "reads"),
)
