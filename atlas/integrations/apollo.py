"""Apollo, through its own MCP server
(docs/adr/2026-10-10-campaign-tools-through-their-apis-apollo-through-its-mcp.md): its sign-in,
the MCP way (`mcp_sign_in`: each profile registers itself, so Esoteria holds no Apollo client and
Apollo needs no approval of Esoteria), Atlas's own allow-list of Apollo's tools, calling one, and
who signed in.

The convenience client calls only its fixed aliases (`TOOLS`). Broader shared app discovery
lists permitted sales tools through `connections.sales_actions`; effects require exact review.
Sign-in requests sales scopes excluding purchases and administration. Existing grants need
reconnect.
"""

from typing import Any, Literal

import httpx

from atlas.apollo_scopes import SALES_SCOPES
from atlas.integrations import mcp, mcp_sign_in
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.oauth import Account, OAuthApp, OAuthError
from atlas.integrations.tokens import Tokens

MCP_URL = "https://mcp.apollo.io/mcp"

# Atlas's name for each Apollo tool it may call: the tool's name on Apollo's server and the scope
# it needs. The server's names are kept here alone, so one Apollo renames is one line.
type ApolloTool = Literal[
    "people_search",
    "company_search",
    "organization_enrich",
    "people_match",
    "people_bulk_match",
    "contact_search",
    "credit_usage",
    "user_profile",
]
TOOLS: dict[str, tuple[str, str]] = {
    # Free: finding people and companies, and the rep's own contacts.
    "people_search": ("apollo_mixed_people_api_search", "mixed_people_api_search"),
    "company_search": ("apollo_mixed_companies_search", "mixed_companies_search"),
    "contact_search": ("apollo_contacts_search", "contacts_search"),
    # Spend the rep's credits.
    "organization_enrich": ("apollo_organizations_enrich", "organizations_enrich"),
    "people_match": ("apollo_people_match", "people_match"),
    "people_bulk_match": ("apollo_people_bulk_match", "people_bulk_match"),
    # The rep's credits, and who signed in.
    "credit_usage": ("apollo_usage_stats_credit_usage_stats", "credit_usage_stats_read"),
    "user_profile": ("apollo_users_api_profile", "read_user_profile"),
}

APOLLO = McpServer(
    provider="apollo",
    name="Apollo",
    resource=MCP_URL,
    issuer="https://mcp.apollo.io",
    scopes=SALES_SCOPES,
)


def apollo_app() -> OAuthApp:
    """Apollo's sign-in as the providers list holds it. Its client is the one each profile
    registers for itself at its first sign-in (`mcp_sign_in`), so the app names none."""
    return OAuthApp(
        provider=APOLLO.provider,
        name=APOLLO.name,
        client_id="",
        client_secret="",
        authorize_url=APOLLO.issuer,
        token_url="",
        scopes=APOLLO.scopes,
    )


async def call(
    http: httpx.AsyncClient, access_token: str, tool: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    """The Apollo tool Atlas calls `tool` (`ApolloTool`) with `arguments`, as the rep: what it
    answered. A name off the allow-list is refused before any request. Raises ProviderError
    (`not_allowed` for a tool off the list; the rest as `mcp.call_tool`), httpx errors when
    Apollo doesn't answer."""
    allowed = TOOLS.get(tool)
    if allowed is None:
        raise ProviderError("not_allowed", f"Atlas never calls Apollo's {tool}.")
    return await mcp.call_tool(http, MCP_URL, access_token, allowed[0], arguments, server="Apollo")


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in: the Apollo user and their team, read from Apollo's profile tool. Raises
    OAuthError."""
    try:
        profile = await call(http, tokens.access_token, "user_profile", {})
    except (ProviderError, httpx.HTTPError) as error:
        raise OAuthError("profile_failed", str(error)) from error
    user = json_object(profile.get("user")) or profile
    user_id = str(user.get("id") or "")
    team_id = str(user.get("team_id") or json_object(profile.get("team")).get("id") or "")
    email = str(user.get("email") or "")
    if not (user_id and team_id and email):
        raise OAuthError("no_account", "Apollo didn't say who signed in.")
    named = " ".join(str(user.get(part) or "") for part in ("first_name", "last_name")).strip()
    return Account(email.lower(), str(user.get("name") or named), team=team_id, member=user_id)


async def consent_url(
    app: OAuthApp, http: httpx.AsyncClient, *, redirect_uri: str, state: str, challenge: str
) -> str:
    """Apollo's page, the profile registered with Apollo first when it isn't yet for this
    return address. Raises OAuthError, httpx errors when Apollo can't be reached."""
    return await mcp_sign_in.consent_url(
        APOLLO, http, redirect_uri=redirect_uri, state=state, challenge=challenge
    )


async def exchange_code(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
) -> Tokens:
    return await mcp_sign_in.exchange_code(
        APOLLO, http, code=code, verifier=verifier, redirect_uri=redirect_uri, now=now
    )


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    return await mcp_sign_in.refresh(APOLLO, http, tokens, now=now)


async def revoke(_app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    await mcp_sign_in.revoke(APOLLO, http, tokens)


def products(scopes: tuple[str, ...]) -> list[str]:
    """None: Apollo's page has nothing to tick."""
    return []
