"""Expensify, through its own MCP server, signing in as the user (`finance_mcp`), reads only:
Atlas's catalogue of Expensify's one tool, Search. Its protocol name and arguments aren't
published: Atlas calls it `search` with `{query}`. Nothing Expensify offers says who signed in, so
the profile has one Expensify connection.
"""

import httpx

from atlas.integrations import money
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction
from atlas.integrations.finance_mcp import FinanceMcp
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.oauth import Account, OAuthApp

MCP_URL = "https://www.expensify.com/mcp/"

CATALOGUE = Catalogue(
    provider="expensify",
    actions=(
        FinanceAction(
            name="search",
            kind="read",
            description=(
                "Search the user's Expensify in plain words: expenses, reports, reimbursements,"
                " invoices, merchants, categories, approvals, receipts and trips, such as"
                ' "last month\'s dinner with Acme".'
            ),
            call="search",
            arguments={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "What to find, in plain words."}
                },
                "required": ["query"],
            },
            scopes=("mcp:tools",),
        ),
    ),
)


async def _who(expensify: FinanceMcp, http: httpx.AsyncClient, access_token: str) -> Account:
    return Account("", "Your account", member="expensify")


EXPENSIFY = FinanceMcp(
    server=McpServer(
        provider="expensify",
        name="Expensify",
        resource=MCP_URL,
        issuer="https://www.expensify.com",
        scopes=CATALOGUE.scopes,
    ),
    catalogue=CATALOGUE,
    who=_who,
    money=money.in_minor_units,
)


def expensify_app() -> OAuthApp:
    """Expensify's sign-in as the providers list holds it."""
    return EXPENSIFY.app()
