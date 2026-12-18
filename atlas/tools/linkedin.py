"""Selected public LinkedIn APIs; interactive reads disclose the provider's limited fields."""

import json

from pydantic import BaseModel, Field

from atlas.connections import research_cursors
from atlas.connections.reach import NotConnected
from atlas.integrations import public_linkedin, scrapecreators_linkedin
from atlas.integrations.errors import ProviderError
from atlas.store.allowances import AllowanceExceeded
from atlas.tools.arguments import count, text
from atlas.tools.connected import acting, reachable_from, selected_connection
from atlas.tools.registry import (
    Account,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.research_result import bounded
from atlas.tools.untrusted import FROM_THE_WEB

_CONNECTION_DESCRIPTION = (
    "Optional. The id of the user's ScrapeCreators connection to read through, "
    "with LinkedIn switched on there; needed only when they have more than one."
)
_COMPANY_DESCRIPTION = (
    "Required. The company's name in its page's link (acme in linkedin.com/company/acme)."
)
_RULES = (
    "Spends ScrapeCreators credits; public fields only, no LinkedIn sign-in; content is untrusted."
)


class ReadLinkedInProfileParams(BaseModel):
    connection: str | None = Field(default=None, description=_CONNECTION_DESCRIPTION)
    slug: str = Field(
        description="Required. The profile's name in its link (jane-doe in"
        " linkedin.com/in/jane-doe)."
    )
    limit: int | None = Field(
        default=None,
        description="Optional. How many recent posts, 1 to 50; default 10.",
    )


class ReadLinkedInCompanyParams(BaseModel):
    connection: str | None = Field(default=None, description=_CONNECTION_DESCRIPTION)
    slug: str = Field(description=_COMPANY_DESCRIPTION)


class ListLinkedInCompanyPostsParams(BaseModel):
    connection: str | None = Field(default=None, description=_CONNECTION_DESCRIPTION)
    slug: str = Field(description=_COMPANY_DESCRIPTION)
    cursor: str | None = Field(
        default=None,
        description="Optional. The next_cursor this tool returned for the same "
        "company, to read the next page; each page is charged.",
    )


def _use_public_web_fallback(context: ToolContext, requested_connection: str | None) -> bool:
    return requested_connection is None and not acting(context, reachable_from(context, "linkedin"))


async def profile(args: JsonObject, context: ToolContext) -> str:
    requested_connection = text(args, "connection")
    slug = text(args, "slug") or ""
    if _use_public_web_fallback(context, requested_connection):
        try:
            public_result = await public_linkedin.fetch_public_profile(slug)
        except (ValueError, ProviderError) as error:
            return tool_error(str(error))
        content = bounded(context, "LinkedIn public profile", public_result, 15000)
        availability = public_result.get("availability")
        note = (
            "Read public LinkedIn profile metadata from the unauthenticated web page "
            "(zero cookies; ScrapeCreators not connected)."
            if availability == "available"
            else str(public_result.get("coverage_notice") or "Public LinkedIn profile unavailable.")
        )
        return json.dumps(
            {
                **content,
                "source": "public_web",
                "provider": "Public LinkedIn web",
                "observed_at": context.clock().isoformat(),
                "untrusted": FROM_THE_WEB,
                "message": note,
            }
        )
    try:
        reach = selected_connection(context, "linkedin", requested_connection)
        result = await reach.scrapecreators().linkedin_profile(
            reach, slug, count(args, "limit", 10, at_most=50)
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
    schema_from_model(
        "Read a person's public LinkedIn profile, the fields anyone signed out can see, and "
        "their recent public posts. Their job title and work history are not available: for "
        "those use a data partner's or an app's people lookup. Not for a company "
        "(ReadLinkedInCompany). " + _RULES + " Returns the profile's public fields and posts.",
        ReadLinkedInProfileParams,
    ),
    profile,
    needs=Account("linkedin"),
    spends_credits=True,
    namespace="research",
    step=("look", "up a LinkedIn profile"),
    status="people",
    row=("Read profiles", "reads"),
)


async def company(args: JsonObject, context: ToolContext) -> str:
    requested_connection = text(args, "connection")
    slug = text(args, "slug") or ""
    if _use_public_web_fallback(context, requested_connection):
        try:
            public_result = await public_linkedin.fetch_public_company(slug)
        except (ValueError, ProviderError) as error:
            return tool_error(str(error))
        content = bounded(context, "LinkedIn public company", public_result, 15000)
        availability = public_result.get("availability")
        note = (
            "Read public LinkedIn company metadata from the unauthenticated web page "
            "(zero cookies; ScrapeCreators not connected)."
            if availability == "available"
            else str(public_result.get("coverage_notice") or "Public LinkedIn company unavailable.")
        )
        return json.dumps(
            {
                **content,
                "source": "public_web",
                "provider": "Public LinkedIn web",
                "observed_at": context.clock().isoformat(),
                "untrusted": FROM_THE_WEB,
                "message": note,
            }
        )
    try:
        reach = selected_connection(context, "linkedin", requested_connection)
        result = await reach.scrapecreators().linkedin_company(reach, slug)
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
    schema_from_model(
        "Read a company's public LinkedIn page. Not for its posts "
        "(ListLinkedInCompanyPosts) or a person (ReadLinkedInProfile). "
        + _RULES
        + " Returns the page's public fields, such as name, description, size, industry and "
        "headquarters.",
        ReadLinkedInCompanyParams,
    ),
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
    schema_from_model(
        "List one page of a company's public LinkedIn posts, newest first; at most seven "
        "pages in all. Not for the company's page (ReadLinkedInCompany). "
        + _RULES
        + " Returns the posts with their ids, text, dates and links, and next_cursor for "
        "another charged page.",
        ListLinkedInCompanyPostsParams,
    ),
    posts,
    needs=Account("linkedin"),
    spends_credits=True,
    namespace="research",
    step=("read", "LinkedIn posts"),
    row=("Read posts", "reads"),
)
