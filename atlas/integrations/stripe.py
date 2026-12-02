"""Stripe, through its REST API (`finance_api`), connected one of two ways as one `stripe` provider
(`.scratch/finance-connections/catalogue.md`, Stripe): a Stripe admin installs Esoteria's Stripe
App (Stripe Apps OAuth: no PKCE and no scopes, the app's permissions are its manifest's; the code
exchanged with Esoteria's secret key by HTTP Basic; hour-long access tokens, refreshed with a
refresh token that lasts a year and is new on every refresh), or any rep pastes a restricted,
agent-tagged key their admin made (never a secret key, which can do anything). Either way the
connection is the Stripe account (`GET /v1/account`, keyed by its `acct_` id), and every request
carries the token or key as a Bearer.

Requests are form-encoded with Stripe's bracketed names, pinned to one API version, and kept
within Stripe's limits: 25 requests a second (the sandbox's, and live's default per endpoint) and
20 a second to search. Every POST of a change carries an `Idempotency-Key` made from its Finance
card's id. An agent-tagged key may meet one of Stripe's approval rules (refunds and cancellations
by default): Stripe answers `approval_required` and files an approval request for an admin, which
Atlas tells the rep as such (`HeldForApproval`), never as a refusal.
"""

import base64
from typing import Any, cast
from urllib.parse import urlencode

import httpx

from atlas.integrations import money
from atlas.integrations.errors import HeldForApproval, ProviderError, retry_after
from atlas.integrations.finance_api import FinanceApi, Request
from atlas.integrations.json_shapes import data_answer
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.limits import Limit
from atlas.integrations.oauth import Account, OAuthApp, OAuthError, SignedOut
from atlas.integrations.stripe_actions import CATALOGUE, STEPS
from atlas.integrations.tokens import Tokens

type Json = dict[str, Any]

API = "https://api.stripe.com"
AUTHORIZE_URL = "https://marketplace.stripe.com/oauth/v2/authorize"
NAME = "Stripe"
# The API version Atlas's catalogue was written against (stripe/openapi spec3.json); unchecked on
# a live account until ticket 14.
VERSION = "2026-09-30.endive"
# An access token's life when Stripe's answer doesn't say: an hour.
_ACCESS_SECONDS = 3600.0
SEARCH = "GET /v1/customers/search"
LIMITS = (Limit(25, 1.0), Limit(20, 1.0, frozenset({SEARCH})))
# The fields Stripe writes money in, as minor units of the object's `currency`.
AMOUNTS = frozenset(
    {"amount", "amount_due", "amount_paid", "amount_remaining", "amount_refunded",
     "amount_captured", "amount_received", "amount_capturable", "amount_shipping", "total",
     "subtotal", "total_excluding_tax", "subtotal_excluding_tax", "unit_amount",
     "starting_balance", "ending_balance", "balance", "tax"}
)  # fmt: skip


def stripe_app(client_id: str, client_secret: str) -> OAuthApp:
    """Esoteria's Stripe App: its client id (`ca_…`) and the secret key its codes are exchanged
    with. Without them the providers list holds only Stripe's name, for connecting by key."""
    return OAuthApp(
        provider="stripe",
        name=NAME,
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=AUTHORIZE_URL,
        token_url=f"{API}/v1/oauth/token",
        scopes=(),
    )


def consent_url(app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str:
    """Stripe's page installing Esoteria's app. Stripe takes no PKCE and no scopes."""
    query = {"client_id": app.client_id, "redirect_uri": redirect_uri, "state": state}
    return f"{app.authorize_url}?{urlencode(query)}"


async def exchange_code(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
) -> Tokens:
    """The account's tokens for the code Stripe's page gave. Raises OAuthError."""
    form = {"grant_type": "authorization_code", "code": code}
    return _tokens(await _token_answer(app, http, form), now=now)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens: another hour, and the new refresh token Stripe gives every time. Raises
    SignedOut when Stripe refuses the refresh token (the app uninstalled), OAuthError otherwise."""
    form = {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token}
    try:
        answer = await _token_answer(app, http, form)
    except OAuthError as refused:
        if refused.error == "invalid_grant":
            raise SignedOut(refused.error) from refused
        raise
    return _tokens(answer, now=now, before=tokens)


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """The Stripe account the app was installed on, keyed by its id. Raises OAuthError."""
    try:
        found = await send(http, tokens.access_token, Request("GET", "/v1/account"), once=None)
    except (ProviderError, httpx.HTTPError) as error:
        raise OAuthError("profile_failed", str(error)) from error
    account_id, email, name = _whose(found)
    if not account_id:
        raise OAuthError("no_account", "Stripe didn't say which account it is.")
    return Account(email.lower(), name, member=account_id)


async def check_key(http: httpx.AsyncClient, key: str) -> KeyAccount:
    """Whose Stripe account `key` is, once one read of it works. Raises KeyRefused in the rep's
    words: a secret key, a wrong key, a key that can't read its account, Stripe busy or away."""
    if key.startswith("sk_"):
        raise KeyRefused(
            "That's a secret key, which can do anything in your Stripe. Make a restricted key for"
            " Atlas instead, then paste it here."
        )
    try:
        found = await send(http, key, Request("GET", "/v1/account"), once=None)
    except httpx.HTTPError as error:
        raise KeyRefused("Stripe didn't answer. Nothing was stored; try again.") from error
    except ProviderError as error:
        raise KeyRefused(_key_refusal(error)) from error
    account_id, email, name = _whose(found)
    if not account_id:
        raise KeyRefused("Stripe didn't say which account that key is for. Try again.")
    return KeyAccount(key=account_id, name=name or account_id, address=email.lower())


async def send(http: httpx.AsyncClient, token: str, request: Request, *, once: str | None) -> Json:
    """Stripe's answer to one request as the account: form-encoded, at the pinned version, a
    POST carrying `once` as its Idempotency-Key. Raises ProviderError (`token_refused` for a 401,
    `not_allowed` for a key without the permission, `not_found`, `rate_limited`, HeldForApproval
    for `approval_required`, `failed` with Stripe's words and status), httpx errors when Stripe
    doesn't answer."""
    headers = {"Authorization": f"Bearer {token}", "Stripe-Version": VERSION}
    pairs = encoded(request.params)
    if request.method == "POST":
        if once is not None:
            headers["Idempotency-Key"] = once
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        response = await http.post(API + request.path, content=urlencode(pairs), headers=headers)
    else:
        query = f"?{urlencode(pairs)}" if pairs else ""
        response = await http.request(request.method, API + request.path + query, headers=headers)
    if response.is_success:
        return data_answer(response)
    raise _problem(response)


def in_money(answer: Json) -> Json:
    """Stripe's answer with every amount as Atlas's money, in its object's currency."""
    return cast(Json, money.beside_currency(answer, AMOUNTS))


def encoded(params: Json, within: str = "") -> list[tuple[str, str]]:
    """`params` as Stripe's form names them: `{"lines": [{"amount": 500}]}` is `lines[0][amount]
    =500`, booleans `true` and `false`; a None is left out."""
    pairs: list[tuple[str, str]] = []
    for key, value in params.items():
        name = f"{within}[{key}]" if within else str(key)
        if value is None:
            continue
        if isinstance(value, dict):
            pairs += encoded(cast(Json, value), name)
        elif isinstance(value, list):
            rows = {str(i): row for i, row in enumerate(cast(list[object], value))}
            pairs += encoded(rows, name)
        elif isinstance(value, bool):
            pairs.append((name, "true" if value else "false"))
        else:
            pairs.append((name, str(value)))
    return pairs


def _key_refusal(error: ProviderError) -> str:
    if error.kind == "token_refused":
        return "Stripe didn't accept that key. Check you copied all of it, then try again."
    if error.kind == "not_allowed":
        return (
            "That key can't read whose Stripe account it is. In Stripe, give the key Read on"
            " your account's details, then paste it again."
        )
    if error.kind == "rate_limited":
        return "Stripe is busy just now. Nothing was stored; try again in a minute."
    return f"{error} Nothing was stored; try again."


def _whose(found: Json) -> tuple[str, str, str]:
    """An account's id, email and name, as Stripe's account object gives them."""
    profile = cast(Json, found.get("business_profile") or {})
    dashboard = cast(Json, cast(Json, found.get("settings") or {}).get("dashboard") or {})
    name = str(profile.get("name") or dashboard.get("display_name") or "")
    return str(found.get("id") or ""), str(found.get("email") or ""), name


async def _token_answer(app: OAuthApp, http: httpx.AsyncClient, form: dict[str, str]) -> Json:
    basic = base64.b64encode(f"{app.client_secret}:".encode()).decode()
    response = await http.post(
        app.token_url, data=form, headers={"Authorization": f"Basic {basic}"}
    )
    answer = data_answer(response)
    if response.is_error:
        error = answer.get("error")
        if isinstance(error, dict):
            said = cast(Json, error)
            raise OAuthError(
                str(said.get("code") or response.status_code), str(said.get("message") or "")
            )
        raise OAuthError(
            str(error or response.status_code), str(answer.get("error_description") or "")
        )
    return answer


def _tokens(answer: Json, *, now: float, before: Tokens | None = None) -> Tokens:
    access, refreshed = answer.get("access_token"), answer.get("refresh_token")
    if not isinstance(access, str):
        raise OAuthError("no_access_token", "Stripe sent no access token.")
    kept = before.refresh_token if before is not None else None
    refresh_token = refreshed if isinstance(refreshed, str) else kept
    if refresh_token is None:
        raise OAuthError("no_refresh_token", "Stripe sent no refresh token.")
    lasts = float(answer.get("expires_in") or _ACCESS_SECONDS)
    return Tokens(
        access_token=access,
        refresh_token=refresh_token,
        expires_at=now + lasts,
        scopes=tuple(str(answer.get("scope") or "").split()),
    )


def _problem(response: httpx.Response) -> ProviderError:
    status = response.status_code
    error = cast(Json, data_answer(response).get("error") or {})
    message = str(error.get("message") or "").strip()
    said = f": {message}" if message else "."
    if error.get("code") == "approval_required":
        return HeldForApproval(
            "Stripe is holding this for one of your Stripe admins to approve, as your account's"
            " approval rules ask for this key. It's made once an admin approves it in Stripe,"
            " within 14 days; nothing more to do in Atlas."
        )
    if status == 401:
        return ProviderError("token_refused", "Stripe no longer accepts Atlas's sign-in or key.")
    if status == 403:
        return ProviderError("not_allowed", f"Stripe didn't let Atlas do this{said}")
    if status == 404:
        return ProviderError("not_found", f"Stripe has no such record{said}")
    if status == 429:
        return ProviderError(
            "rate_limited",
            "Stripe says Atlas is asking too often.",
            retry_after=retry_after(response),
        )
    return ProviderError("failed", f"Stripe refused ({status}){said}", status=status)


STRIPE = FinanceApi(
    provider="stripe",
    name=NAME,
    catalogue=CATALOGUE,
    send=send,
    money=in_money,
    limits=LIMITS,
    steps=STEPS,
)
