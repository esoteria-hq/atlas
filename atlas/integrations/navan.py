"""Navan, through its own MCP server, signing in as the rep (`finance_mcp`): Atlas's catalogue of
Navan's tools, the allow-list (`.scratch/finance-connections/catalogue.md`, Navan), who signed in,
and how Navan refuses a company whose admin hasn't switched MCP on.

Navan's tool list can't be read without signing in, and its docs name one tool,
`summarize_spend`: `list_expenses` and `list_trips`, and every argument here, are Atlas's best
reading of Navan's docs, which ticket 14's live test checks against a signed-in `tools/list`. No
rep-level change is confirmed, so the catalogue holds reads only and a change is refused until one
is. Navan's sign-in is Auth0's: Atlas asks for OpenID Connect's scopes so Navan's userinfo names
who signed in, keyed by its `sub`. A company on single sign-on must have its Navan admin switch MCP
on first; Navan then refuses the sign-in, in words naming MCP (`needs_admin`).
"""

from typing import Any

import httpx

from atlas.integrations import money
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction
from atlas.integrations.finance_mcp import FinanceMcp
from atlas.integrations.json_shapes import json_object
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.oauth import Account, OAuthApp, OAuthError

type Json = dict[str, Any]

MCP_URL = "https://mcp.navan.com/mcp"
USERINFO_URL = "https://login.navan.com/userinfo"
# Where a Navan admin switches MCP on for a company on single sign-on.
ADMIN_PAGE = "https://app.navan.com/app/admin2/company/integrations"

_DATE = {"type": "string", "description": "A day, YYYY-MM-DD."}


def _object(properties: Json) -> Json:
    return {"type": "object", "properties": properties, "required": []}


CATALOGUE = Catalogue(
    provider="navan",
    actions=(
        FinanceAction(
            name="spend_summary",
            kind="read",
            description=(
                "What was spent through Navan between two days, totalled by department, vendor or"
                " category, as the user's Navan role lets them see."
            ),
            call="summarize_spend",
            arguments=_object(
                {
                    "from_date": _DATE,
                    "to_date": _DATE,
                    "group_by": {"type": "string", "enum": ["department", "vendor", "category"]},
                }
            ),
        ),
        FinanceAction(
            name="expenses_list",
            kind="read",
            description="The user's Navan expenses, newest first: merchant, amount, date, status.",
            call="list_expenses",
            arguments=_object({"from_date": _DATE, "to_date": _DATE}),
        ),
        FinanceAction(
            name="trips_list",
            kind="read",
            description="The user's Navan trips and their bookings: flights, hotels, cars.",
            call="list_trips",
            arguments=_object({"status": {"type": "string", "enum": ["upcoming", "past"]}}),
        ),
    ),
    no_changes="Atlas can't change anything in Navan yet: do it in Navan.",
)


def needs_admin(error: str, description: str) -> bool:
    """Whether a sign-in Navan refused is a company on single sign-on whose admin hasn't
    switched MCP on: Navan's words name MCP."""
    return bool(error) and "mcp" in description.lower()


async def _who(navan: FinanceMcp, http: httpx.AsyncClient, access_token: str) -> Account:
    """Who signed in, from Navan's userinfo: keyed by their `sub`. Raises OAuthError."""
    try:
        response = await http.get(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
        user = json_object(response.json())
    except (httpx.HTTPError, ValueError) as error:
        raise OAuthError("profile_failed", str(error)) from error
    if response.is_error:
        raise OAuthError("profile_failed", f"Navan answered {response.status_code}.")
    sub, email = str(user.get("sub") or ""), str(user.get("email") or "")
    if not (sub and email):
        raise OAuthError("no_account", "Navan didn't say who signed in.")
    return Account(email.lower(), str(user.get("name") or ""), member=sub)


NAVAN = FinanceMcp(
    server=McpServer(
        provider="navan",
        name="Navan",
        resource=MCP_URL,
        issuer="https://login.navan.com",
        scopes=("openid", "email", "profile", "offline_access", *CATALOGUE.scopes),
    ),
    catalogue=CATALOGUE,
    who=_who,
    money=money.in_minor_units,
)


def navan_app() -> OAuthApp:
    """Navan's sign-in as the providers list holds it."""
    return NAVAN.app()
