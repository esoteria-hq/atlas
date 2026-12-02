"""Scripted fake of Navan's MCP server and its sign-in (`fake_finance_mcp`'s machinery).

Navan answers as its servers' live metadata did (read 2026-10-12, `.scratch/finance-connections/
catalogue.md`): the MCP server at `https://mcp.navan.com/mcp`, whose protected-resource metadata
is at the host's root and names `https://login.navan.com/` (Auth0, its issuer written with a
trailing slash), whose metadata names `/authorize`, `/oauth/token`, `/oauth/revoke` and
registration at `/oidc/register`. `GET https://login.navan.com/userinfo` answers who signed in, as
OpenID Connect's userinfo does. The tools are `summarize_spend`, the one Navan's docs name, and
`list_expenses` and `list_trips`, whose real names are unverified.

A company on single sign-on whose admin hasn't switched MCP on (`fake.mcp_off(org_id)`) can't
sign in: the page sends the browser back with `access_denied` and Navan's words
(`MCP_OFF`, unverified).
"""

from typing import Any

import httpx

from atlas.integrations.navan import navan_app
from atlas.integrations.oauth import OAuthApp
from tests.fakes.fake_finance_mcp import FakeFinanceMcp, FinanceUser

type Json = dict[str, Any]

LOGIN = "https://login.navan.com"
MCP_URL = "https://mcp.navan.com/mcp"
REGISTER_URL = f"{LOGIN}/oidc/register"
AUTHORIZE_URL = f"{LOGIN}/authorize"
USERINFO_URL = f"{LOGIN}/userinfo"
MCP_OFF = (
    "MCP access is not enabled for your company. Ask your Navan admin to enable it under"
    " Integrations."
)


class FakeNavan(FakeFinanceMcp):
    """Navan's sign-in server and MCP server."""

    NAME = "Navan"
    PREFIX = "navan"
    RESOURCE = MCP_URL
    RESOURCE_METADATA = "https://mcp.navan.com/.well-known/oauth-protected-resource"
    ISSUER = LOGIN
    SLASHED = True
    SERVER_METADATA = f"{LOGIN}/.well-known/oauth-authorization-server"
    AUTHORIZE_URL = AUTHORIZE_URL
    TOKEN_URL = f"{LOGIN}/oauth/token"
    REGISTER_URL = REGISTER_URL
    REVOKE_URL = f"{LOGIN}/oauth/revoke"
    SCOPES = ("openid", "profile", "offline_access", "email", "name", "phone", "address")
    ALLOWED = ("summarize_spend", "list_expenses", "list_trips")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._mcp_off: set[str] = set()

    def app(self) -> OAuthApp:
        return navan_app()

    def mcp_off(self, org_id: str) -> None:
        """The company `org_id` signs in through single sign-on and hasn't switched MCP on."""
        self._mcp_off.add(org_id)

    def _refusal(self, user: FinanceUser) -> dict[str, str] | None:
        if user.org_id not in self._mcp_off:
            return None
        return {"error": "access_denied", "error_description": MCP_OFF}

    def _other(self, request: httpx.Request) -> httpx.Response:
        if request.method != "GET" or f"{LOGIN}{request.url.path}" != USERINFO_URL:
            return super()._other(request)
        user = self._signed_in(request.headers)
        if user is None:
            return httpx.Response(401, json={"error": "invalid_token"})
        named = f"{user.first_name} {user.last_name}".strip()
        return httpx.Response(200, json={"sub": user.user_id, "email": user.email, "name": named})
