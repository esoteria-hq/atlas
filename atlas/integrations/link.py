"""Link (Stripe's agent wallet), through its REST API at api.link.com
(`.scratch/finance-connections/catalogue.md`, Link): the rep's own Link wallet, connected with
Esoteria's confidential Link client (its id and secret, and Esoteria's Stripe publishable key, in
the key file): OAuth 2.0 authorization code with PKCE (S256) at login.link.com, asking for
`payment_methods.agentic` (purchases) and `userinfo:read`. Access lasts an hour; the refresh token
is new on every refresh. Removing the connection revokes its sign-in at Link.

Link pays only for customers in the US and Canada. Atlas reads two things here as a finance app
(`me`: who the rep is in Link and their agent spending limits; `payment_methods_list`: the cards in
their wallet, each a brand and last four digits) and changes nothing through `ProposeFinanceChange`:
buying is `RequestCardPurchase`'s, through Link's spend requests (`link_spend`), each answered by
the user's Allow or Deny in Link. With config.yaml's `finance.link.test` on, every spend request is
made in Link's test mode, which hands over test cards and charges nothing.
"""

from typing import Any, cast

import httpx

from atlas import config
from atlas.integrations import money
from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.finance_api import FinanceApi, Request
from atlas.integrations.finance_catalogue import Catalogue, FinanceAction
from atlas.integrations.json_shapes import data_answer
from atlas.integrations.limits import Limit
from atlas.integrations.oauth import Account, AccountRefused, OAuthApp, OAuthError, SignedOut
from atlas.integrations.tokens import Tokens

type Json = dict[str, Any]

NAME = "Link"
AUTHORIZE_URL = "https://login.link.com/auth"
TOKEN_URL = "https://login.link.com/auth/token"
REVOKE_URL = "https://login.link.com/auth/revoke"
API = "https://api.link.com"
# Purchases with a one-time card, and who the rep is with their limits.
PAYMENTS_SCOPE = "payment_methods.agentic"
SCOPES = (PAYMENTS_SCOPE, "userinfo:read")
REGION = "Link pays only for customers in the US and Canada."
# An access token's life when Link's answer doesn't say: an hour.
_ACCESS_SECONDS = 3600.0
# Link's published limits on spend requests: 50 made an hour.
LIMITS = (Limit(50, 3600.0, frozenset({"POST /spend_requests"})),)
# Link's limits are in US cents.
LIMIT_CURRENCY = "USD"

CATALOGUE = Catalogue(
    provider="link",
    actions=(
        FinanceAction(
            name="me",
            kind="read",
            description=(
                "Who the user is in Link, and their agent spending limits: per purchase, today"
                " (used and left) and over 30 days (used and left); null means no limit."
            ),
            call="GET /userinfo",
            scopes=("userinfo:read",),
        ),
        FinanceAction(
            name="payment_methods_list",
            kind="read",
            description=(
                "The cards in the user's Link wallet: each its id, brand, last four digits, expiry,"
                " nickname and whether it is the default. RequestCardPurchase pays with one of"
                " them."
            ),
            call="GET /payment-details",
            scopes=(PAYMENTS_SCOPE,),
        ),
    ),
    no_changes=(
        "Atlas changes nothing in Link. To buy something with Link, fill the checkout on the cloud"
        " computer, then call RequestCardPurchase: the user allows the purchase in Link."
    ),
)


def link_app(client_id: str, client_secret: str, publishable_key: str) -> OAuthApp:
    """Esoteria's Link client: its id and secret, and Esoteria's Stripe publishable key, which
    Link's sign-in page and token endpoint ask for. Without them Link isn't offered."""
    return OAuthApp(
        provider="link",
        name=NAME,
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=AUTHORIZE_URL,
        token_url=TOKEN_URL,
        scopes=SCOPES,
        consent_params={"key": publishable_key},
    )


def test_mode() -> bool:
    """Whether spend requests are made in Link's test mode (config.yaml's `finance.link.test`)."""
    return config.link_test_mode()


async def exchange_code(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
) -> Tokens:
    """The tokens for the code Link's page gave, with the sign-in's PKCE verifier. Raises
    OAuthError."""
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
        "client_id": app.client_id,
        "client_secret": app.client_secret,
    }
    return _tokens(await _token_answer(app, http, form), app, now=now)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens: another hour, and the new refresh token Link gives (the old one dies at
    once). Raises SignedOut when Link refuses the refresh token, OAuthError otherwise."""
    form = {
        "grant_type": "refresh_token",
        "refresh_token": tokens.refresh_token,
        "client_id": app.client_id,
        "client_secret": app.client_secret,
    }
    try:
        answer = await _token_answer(app, http, form)
    except OAuthError as refused:
        if refused.error == "invalid_grant":
            raise SignedOut(refused.error) from refused
        raise
    return _tokens(answer, app, now=now, before=tokens)


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Revoke the connection's sign-in at Link, by its refresh token. Raises httpx's status error
    when Link refuses."""
    form = {
        "client_id": app.client_id,
        "client_secret": app.client_secret,
        "token": tokens.refresh_token,
        "token_type_hint": "refresh_token",
    }
    response = await http.post(REVOKE_URL, data=form)
    response.raise_for_status()


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in to Link (its userinfo). Raises AccountRefused when the rep didn't let Atlas
    ask for cards, OAuthError when Link doesn't say who it is."""
    if tokens.scopes and PAYMENTS_SCOPE not in tokens.scopes:
        raise AccountRefused(
            "no_payments",
            "You didn't let Atlas ask Link for cards, so it couldn't buy anything. Connect again"
            " and allow payments.",
        )
    try:
        response = await http.get(API + "/userinfo", headers=_bearer(tokens.access_token))
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise OAuthError("profile_failed", str(error)) from error
    who = data_answer(response)
    email = str(who.get("email") or "").lower()
    if not email:
        raise OAuthError("no_account", "Link didn't say who signed in.")
    return Account(email, str(who.get("name") or "").strip() or email)


async def send(http: httpx.AsyncClient, token: str, request: Request, *, once: str | None) -> Json:
    """Link's answer to one request, as the rep: JSON both ways. Raises ProviderError
    (`token_refused` for a 401, `not_allowed`, `not_found`, `rate_limited`, `failed` with Link's
    words and status), httpx errors when Link doesn't answer."""
    given = {k: v for k, v in request.params.items() if v is not None}
    url = API + request.path
    if request.method == "POST":
        response = await http.post(url, json=given, headers=_bearer(token))
    else:
        response = await http.request(request.method, url, params=given, headers=_bearer(token))
    if response.is_success:
        return data_answer(response)
    raise problem(response)


def in_money(answer: Json) -> Json:
    """Link's answer with its spending limits as Atlas's money (Link writes them in US cents)."""
    limits = answer.get("agent_wallet_spend_limits")
    if not isinstance(limits, dict):
        return answer
    shown: Json = {}
    for name, limit in cast(Json, limits).items():
        if not isinstance(limit, dict):
            shown[name] = limit
            continue
        shown[name] = {
            key: money.money(value, LIMIT_CURRENCY)
            if isinstance(value, int) and not isinstance(value, bool)
            else value
            for key, value in cast(Json, limit).items()
        }
    return {**answer, "agent_wallet_spend_limits": shown}


def problem(response: httpx.Response) -> ProviderError:
    """The ProviderError a refused answer from Link stands for, in Link's words."""
    status = response.status_code
    words = _words(data_answer(response))
    said = f": {words}" if words else "."
    if status == 401:
        return ProviderError("token_refused", "Link no longer accepts Atlas's sign-in.")
    if status == 403:
        return ProviderError("not_allowed", f"Link didn't let Atlas do this{said}")
    if status == 404:
        return ProviderError("not_found", "Link has no such request.")
    if status == 429:
        wait = retry_after(response)
        return ProviderError(
            "rate_limited", "Link says Atlas is asking too often.", retry_after=wait or 60.0
        )
    return ProviderError("failed", f"Link said{said}", status=status)


def _words(answer: Json) -> str:
    error = answer.get("error")
    if isinstance(error, dict):
        found = cast(Json, error)
        return str(found.get("message") or found.get("code") or "").strip()
    for key in ("error_description", "message", "error"):
        if text := str(answer.get(key) or "").strip():
            return text
    return ""


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


async def _token_answer(app: OAuthApp, http: httpx.AsyncClient, form: dict[str, str]) -> Json:
    # Link's token endpoint is asked as Esoteria's Stripe account, by its publishable key.
    key = app.consent_params.get("key", "")
    response = await http.post(app.token_url, data=form, headers=_bearer(key))
    answer = data_answer(response)
    if response.is_error:
        raise OAuthError(
            str(answer.get("error") or response.status_code),
            str(answer.get("error_description") or ""),
        )
    return answer


def _tokens(answer: Json, app: OAuthApp, *, now: float, before: Tokens | None = None) -> Tokens:
    access, refreshed = answer.get("access_token"), answer.get("refresh_token")
    if not isinstance(access, str):
        raise OAuthError("no_access_token", "Link sent no access token.")
    kept = before.refresh_token if before is not None else None
    refresh_token = refreshed if isinstance(refreshed, str) else kept
    if refresh_token is None:
        raise OAuthError("no_refresh_token", "Link sent no refresh token.")
    granted = tuple(str(answer.get("scope") or "").split())
    return Tokens(
        access_token=access,
        refresh_token=refresh_token,
        expires_at=now + float(answer.get("expires_in") or _ACCESS_SECONDS),
        scopes=granted or (before.scopes if before is not None else app.scopes),
    )


LINK = FinanceApi(
    provider="link", name=NAME, catalogue=CATALOGUE, send=send, money=in_money, limits=LIMITS
)
