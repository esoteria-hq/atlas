"""Expensify, through its own MCP server, signing in as the rep (`finance_mcp`), reads only:
Atlas's catalogue of Expensify's one tool, Search, the allow-list
(`.scratch/finance-connections/catalogue.md`, Expensify). Expensify's MCP can't change anything,
and Atlas's catalogue holds no change.

Search takes the rep's question in plain words and answers what Expensify found (expenses,
reports, reimbursements, receipts, trips). Its protocol name and arguments aren't published:
Atlas calls it `search` with `{query}`. Nothing Expensify offers says who signed in, so the
profile has one Expensify connection, "Your account", and signing in again replaces its tokens.
Ticket 14's live test checks the tool's name and arguments and looks for who signed in.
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
    """The profile's one Expensify account: Expensify says nothing of who signed in."""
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
