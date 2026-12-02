"""Regional Zoho Books OAuth identity and its Finance-only execution client."""

from typing import Any, cast

import httpx

from atlas.apps_books import BOOKS_APPS, BOOKS_BASES
from atlas.crm_account import CrmAccount
from atlas.integrations import api_sign_ins
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_api import FinanceApi, Request
from atlas.integrations.limits import Limit
from atlas.integrations.oauth import Account, OAuthApp, OAuthError
from atlas.integrations.tokens import Tokens
from atlas.integrations.zoho_books_actions import CATALOGUE, STEPS
from atlas.integrations.zoho_books_wire import binding, in_money, send

type Json = dict[str, Any]
NAME = "Zoho Books"


def books_app(client_id: str, client_secret: str) -> OAuthApp:
    """The registered OAuth client; setup selects a fixed region and organization."""
    return api_sign_ins.oauth_app(BOOKS_APPS[0], client_id, client_secret)


consent_url = api_sign_ins.consent_url
exchange_code = api_sign_ins.exchange_code
refresh = api_sign_ins.refresh
revoke = api_sign_ins.revoke


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Verify the selected organization and actual current user before storing a connection."""
    base = next(
        (base for base in BOOKS_BASES.values() if base == tokens.api_domain + "/books/v3"), ""
    )
    organization = tokens.organization
    if not base or not organization.isascii() or not organization.isdecimal():
        raise OAuthError(
            "invalid_account", "Connect with the correct Books region and organization."
        )
    region = next(key for key, value in BOOKS_BASES.items() if value == base)
    at = f"{region}:{organization}"
    try:
        result = await send(
            http,
            tokens.access_token,
            Request("GET", f"/organizations/{organization}", at=at),
            once=None,
        )
        identity = await send(
            http, tokens.access_token, Request("GET", "/users/me", at=at), once=None
        )
    except (httpx.HTTPError, ValueError, ProviderError) as error:
        raise OAuthError("profile_failed", "Zoho Books could not verify this account.") from error
    org = cast(Json, result.get("organization") or {})
    user = cast(Json, identity.get("user") or {})
    user_id = str(user.get("user_id") or "")
    emails = cast(list[Json], user.get("email_ids") or [])
    selected = next((str(row.get("email") or "") for row in emails if row.get("is_selected")), "")
    email = selected or str(user.get("email") or "")
    if (
        str(org.get("organization_id") or "") != organization
        or not user_id
        or not email
        or user.get("status") != "active"
        or not org.get("currency_code")
    ):
        raise OAuthError(
            "invalid_account", "Zoho Books did not verify this organization and active user."
        )
    return Account(
        email.lower(),
        str(user.get("name") or email),
        crm=CrmAccount(organization, str(org.get("name") or organization), base, user_id),
        team=f"zoho-books:{region}:{organization}",
        member=user_id,
    )


BOOKS = FinanceApi(
    provider="zoho_books",
    name=NAME,
    catalogue=CATALOGUE,
    send=send,
    money=in_money,
    limits=(Limit(100, 60.0),),
    steps=STEPS,
    at=binding,
)
