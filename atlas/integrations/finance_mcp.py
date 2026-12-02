"""A finance provider reached through its own MCP server, signing in as the rep
(docs/adr/2026-10-12-finance-apps-through-mcp-where-reps-can-sign-in-themselves.md): Ramp, Brex,
Mercury, Expensify and Navan. Its sign-in is the MCP way (`mcp_sign_in`: the profile registers
itself, PKCE, only the scopes its catalogue's actions need), and each call is one action of its
catalogue, refused as `not_allowed` before any request when the catalogue doesn't name it.

A provider is one `FinanceMcp`: its server, its catalogue, who signed in, and how its answers'
amounts become Atlas's money (`money.money`). A provider reached through its REST API instead
(Stripe) is a `finance_api.FinanceApi`, behind the same clients.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx

from atlas.integrations import mcp, mcp_sign_in
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import Catalogue
from atlas.integrations.mcp_sign_in import McpServer
from atlas.integrations.oauth import Account, OAuthApp
from atlas.integrations.tokens import Tokens

type Json = dict[str, Any]


@dataclass(frozen=True)
class FinanceMcp:
    server: McpServer
    catalogue: Catalogue
    # Who signed in, read through `call` with the sign-in's access token. Raises OAuthError.
    who: Callable[["FinanceMcp", httpx.AsyncClient, str], Awaitable[Account]]
    # The provider's answer with its amounts in Atlas's money shape.
    money: Callable[[Json], Json]

    @property
    def name(self) -> str:
        return self.server.name

    def app(self) -> OAuthApp:
        """Its sign-in as the providers list holds it: the client is the one each profile
        registers for itself, so the app names none."""
        return OAuthApp(
            provider=self.server.provider,
            name=self.server.name,
            client_id="",
            client_secret="",
            authorize_url=self.server.issuer,
            token_url="",
            scopes=self.server.scopes,
        )

    async def call(
        self, http: httpx.AsyncClient, access_token: str, action: str, arguments: Json
    ) -> Json:
        """The catalogue's `action` with `arguments` (in Atlas's names), as the rep: what the
        server answered as the action reads it, its amounts as Atlas's money. Raises
        ProviderError (`not_allowed` for an action off the catalogue, before any request; the rest
        as `mcp.call_tool`), httpx errors when the server doesn't answer."""
        allowed = self.catalogue.action(action)
        if allowed is None:
            raise ProviderError("not_allowed", f"Atlas never calls {self.name}'s {action}.")
        answer = await mcp.call_tool(
            http,
            self.server.resource,
            access_token,
            allowed.call,
            allowed.server_arguments(arguments),
            server=self.name,
        )
        return self.money(allowed.answer(arguments, answer))

    async def account(self, http: httpx.AsyncClient, tokens: Tokens) -> Account:
        return await self.who(self, http, tokens.access_token)

    async def consent_url(
        self,
        app: OAuthApp,
        http: httpx.AsyncClient,
        *,
        redirect_uri: str,
        state: str,
        challenge: str,
    ) -> str:
        return await mcp_sign_in.consent_url(
            self.server, http, redirect_uri=redirect_uri, state=state, challenge=challenge
        )

    async def exchange_code(
        self,
        app: OAuthApp,
        http: httpx.AsyncClient,
        *,
        code: str,
        verifier: str,
        redirect_uri: str,
        now: float,
    ) -> Tokens:
        return await mcp_sign_in.exchange_code(
            self.server, http, code=code, verifier=verifier, redirect_uri=redirect_uri, now=now
        )

    async def refresh(
        self, app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float
    ) -> Tokens:
        return await mcp_sign_in.refresh(self.server, http, tokens, now=now)

    async def revoke(self, app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
        await mcp_sign_in.revoke(self.server, http, tokens)
