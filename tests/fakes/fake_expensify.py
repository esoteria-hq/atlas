"""Scripted fake of Expensify's MCP server and its sign-in (`fake_finance_mcp`'s machinery).

Expensify answers as its server's live metadata did (read 2026-10-12, `.scratch/finance-connections/
catalogue.md`): the MCP server at `https://www.expensify.com/mcp/`, its issuer
`https://www.expensify.com` with authorize, token, revocation and registration endpoints under
`/oauth/`, and the one tool it launched with, Search, here `search` (its real name is unverified).
Nothing tells who signed in.
"""

from atlas.integrations.expensify import expensify_app
from atlas.integrations.oauth import OAuthApp
from tests.fakes.fake_finance_mcp import FakeFinanceMcp

HOST = "https://www.expensify.com"
MCP_URL = f"{HOST}/mcp/"
REGISTER_URL = f"{HOST}/oauth/register"
AUTHORIZE_URL = f"{HOST}/oauth/authorize"


class FakeExpensify(FakeFinanceMcp):
    """Expensify's sign-in server and MCP server."""

    NAME = "Expensify"
    PREFIX = "expensify"
    RESOURCE = MCP_URL
    RESOURCE_METADATA = f"{HOST}/.well-known/oauth-protected-resource/mcp"
    ISSUER = HOST
    SERVER_METADATA = f"{HOST}/.well-known/oauth-authorization-server"
    AUTHORIZE_URL = AUTHORIZE_URL
    TOKEN_URL = f"{HOST}/oauth/token"
    REGISTER_URL = REGISTER_URL
    REVOKE_URL = f"{HOST}/oauth/revoke"
    SCOPES = ("mcp:tools", "integrations:api")
    ALLOWED = ("search",)

    def app(self) -> OAuthApp:
        return expensify_app()
