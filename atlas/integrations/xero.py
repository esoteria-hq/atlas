"""Xero, through its REST accounting API (`finance_api`), connected by any Xero user with access to
an organisation, with Esoteria's Xero app (`.scratch/finance-connections/catalogue.md`, Xero): OAuth
2.0 authorization code with PKCE (S256) at Xero Identity, a confidential client whose secret is in
the key file (the code exchanged by HTTP Basic with the verifier), asking for `offline_access`,
OpenID's scopes to say who signed in, and only the granular accounting scopes Atlas's catalogue
needs (`xero_actions`), never one that records money moving. Access lasts 30 minutes; the refresh
token is new on every refresh. Removing the connection revokes its sign-in at Xero.

One sign-in is one organisation. Xero's page lets the user allow Atlas into several at once, but
one sign-in's tokens reach all of them and its refresh token changes on every refresh, so two
connections couldn't share them. After the sign-in Atlas lists Xero's connections and keeps those
that sign-in made (each connection's `authEventId`, the access token's `authentication_event_id`):
exactly one is the connection, its tenant id kept as the connection's `crm.id` and sent with every
request as `xero-tenant-id`; several connect none, are disconnected in Xero, and the rep is told to
connect again picking one, once for each organisation.

Every request keeps within Xero's limits for the organisation: 60 a minute and 5 in flight at once
(counted in this process). A busy answer (429) is waited out as long as Xero asks; one saying the
organisation's daily allowance (1,000 or 5,000 a day, by Esoteria's tier) is spent is not retried,
and says when it resets. Every POST or PUT of a change carries `Idempotency-Key`, made from its
Finance card's id. Amounts come as decimal numbers of the record's `CurrencyCode` (a payment's, its
invoice's; a contact's balances and a report's, the organisation's base currency) and become
Atlas's money.

Xero's developer terms forbid using its data to train AI models; Atlas trains none on it.
"""

import base64
import json
import re
from typing import Any, cast
from urllib.parse import quote

import httpx

from atlas.crm_account import CrmAccount
from atlas.integrations import money
from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.finance_api import FinanceApi, Request
from atlas.integrations.json_shapes import data_answer
from atlas.integrations.limits import Limit
from atlas.integrations.oauth import Account, AccountRefused, OAuthApp, OAuthError, SignedOut
from atlas.integrations.tokens import Tokens
from atlas.integrations.xero_actions import CATALOGUE, STEPS

type Json = dict[str, Any]

NAME = "Xero"
AUTHORIZE_URL = "https://login.xero.com/identity/connect/authorize"
TOKEN_URL = "https://identity.xero.com/connect/token"
REVOKE_URL = "https://identity.xero.com/connect/revocation"
USERINFO_URL = "https://identity.xero.com/connect/userinfo"
CONNECTIONS_URL = "https://api.xero.com/connections"
API = "https://api.xero.com/api.xro/2.0"
# A refresh token, and who signed in; then what the catalogue's actions need.
SCOPES = ("offline_access", "openid", "profile", "email", *CATALOGUE.scopes)
# An access token's life when Xero's answer doesn't say: 30 minutes.
_ACCESS_SECONDS = 1800.0
# How long Xero asks a busy caller to wait when its answer doesn't say: a minute, or a second
# when too many of Atlas's requests were in flight at once.
_BUSY_SECONDS = {"concurrent": 1.0}
LIMITS = (Limit(60, 60.0),)
AT_ONCE = 5
# The fields Xero writes money in, as decimal numbers of the record's currency.
AMOUNTS = frozenset(
    {"Total", "SubTotal", "TotalTax", "TotalDiscount", "AmountDue", "AmountPaid",
     "AmountCredited", "UnitAmount", "LineAmount", "TaxAmount", "DiscountAmount", "Amount",
     "Outstanding", "Overdue"}
)  # fmt: skip
_DECIMAL = re.compile(r"-?\d+\.\d+")


def xero_app(client_id: str, client_secret: str) -> OAuthApp:
    """Esoteria's Xero app: its client id and secret. Without them Xero isn't offered."""
    return OAuthApp(
        provider="xero",
        name=NAME,
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=AUTHORIZE_URL,
        token_url=TOKEN_URL,
        scopes=SCOPES,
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
    """The tokens for the code Xero's page gave, with the sign-in's PKCE verifier. Raises
    OAuthError."""
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    }
    return _tokens(await _token_answer(app, http, form), app, now=now)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens: another 30 minutes, and the new refresh token Xero gives. Raises SignedOut
    when Xero refuses the refresh token (Atlas disconnected, or 60 days unused), OAuthError
    otherwise."""
    form = {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token}
    try:
        answer = await _token_answer(app, http, form)
    except OAuthError as refused:
        if refused.error == "invalid_grant":
            raise SignedOut(refused.error) from refused
        raise
    return _tokens(answer, app, now=now, before=tokens)


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Revoke the connection's sign-in at Xero, by its refresh token: the organisation it
    connected is disconnected. Raises httpx's status error when Xero refuses."""
    response = await http.post(
        REVOKE_URL, data={"token": tokens.refresh_token}, headers={"Authorization": _basic(app)}
    )
    response.raise_for_status()


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in (OpenID's userinfo, keyed by its `sub`) in the one organisation the sign-in
    allowed Atlas into. Raises AccountRefused when it allowed none or several (disconnecting
    those in Xero), OAuthError when Xero doesn't say."""
    bearer = {"Authorization": f"Bearer {tokens.access_token}", "Accept": "application/json"}
    try:
        who = await http.get(USERINFO_URL, headers=bearer)
        who.raise_for_status()
        listed = await http.get(CONNECTIONS_URL, headers=bearer)
        listed.raise_for_status()
    except httpx.HTTPError as error:
        raise OAuthError("profile_failed", str(error)) from error
    user = cast(Json, _json(who))
    tenants = _organisations_of(tokens.access_token, cast(list[Json], _json(listed) or []))
    if len(tenants) != 1:
        # Only organisations this sign-in is known to have made are disconnected: never one an
        # earlier sign-in (another of the rep's connections) made.
        if _claims(tokens.access_token).get("authentication_event_id"):
            await _disconnect(http, bearer, tenants)
        raise _not_one(tenants)
    [tenant] = tenants
    sub, email = str(user.get("sub") or ""), str(user.get("email") or "")
    if not sub:
        raise OAuthError("no_account", "Xero didn't say who signed in.")
    name = (
        str(user.get("name") or "").strip()
        or " ".join(str(user.get(part) or "") for part in ("given_name", "family_name")).strip()
    )
    organisation = CrmAccount(
        id=str(tenant["tenantId"]), name=str(tenant.get("tenantName") or ""), address="", user=sub
    )
    return Account(email.lower(), name or email, crm=organisation)


def _organisations_of(access_token: str, connections: list[Json]) -> list[Json]:
    """The organisations among Xero's connections that this sign-in made: those of its auth
    event, or every organisation when the token doesn't name one."""
    organisations = [
        c for c in connections if c.get("tenantType", "ORGANISATION") == "ORGANISATION"
    ]
    event = _claims(access_token).get("authentication_event_id")
    if not event:
        return organisations
    return [c for c in organisations if c.get("authEventId") == event]


async def _disconnect(http: httpx.AsyncClient, bearer: dict[str, str], tenants: list[Json]) -> None:
    """Disconnect in Xero the organisations a sign-in that can't connect allowed, so none is left
    connected to Esoteria's app unused."""
    for tenant in tenants:
        try:
            await http.delete(
                f"{CONNECTIONS_URL}/{quote(str(tenant['id']), safe='')}", headers=bearer
            )
        except httpx.HTTPError:
            continue


def _not_one(tenants: list[Json]) -> AccountRefused:
    if not tenants:
        return AccountRefused(
            "no_organisation",
            "You didn't allow Atlas into a Xero organisation. Connect again and"
            " pick one on Xero's page.",
        )
    names = ", ".join(str(t.get("tenantName") or t.get("tenantId")) for t in tenants)
    return AccountRefused(
        "several_organisations",
        f"You allowed Atlas into {len(tenants)} Xero organisations at once"
        f" ({names}), and Atlas connects one at a time. Connect again and pick one organisation on"
        " Xero's page; connect again for each other one.",
    )


async def send(http: httpx.AsyncClient, token: str, request: Request, *, once: str | None) -> Json:
    """Xero's answer to one request in the organisation `request.at` (its tenant id), as the user
    who connected it: JSON, a POST or PUT carrying `once` as its `Idempotency-Key`. Raises
    ProviderError (`needs_reconnect` when the connection doesn't say which organisation, or Xero
    says Atlas was disconnected from it; `token_refused` for a 401, `not_allowed`, `not_found`,
    `rate_limited`, `failed` with Xero's words and status), httpx errors when Xero doesn't
    answer."""
    if not request.at:
        raise ProviderError("needs_reconnect", "Atlas doesn't know which Xero organisation it is.")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "xero-tenant-id": request.at,
    }
    given = {k: v for k, v in request.params.items() if v is not None}
    url = API + request.path
    if request.method in ("POST", "PUT"):
        if once is not None:
            headers["Idempotency-Key"] = once
        response = await http.request(request.method, url, json=given or None, headers=headers)
    else:
        params = {k: _text(v) for k, v in given.items()}
        response = await http.request(request.method, url, params=params, headers=headers)
    if response.is_success:
        return data_answer(response)
    raise _problem(response)


def in_money(answer: Json) -> Json:
    """Xero's answer with every amount as Atlas's money, in the currency of the record it is on
    (its `CurrencyCode`, inherited by its lines; a payment's, its invoice's), else the
    organisation's base currency the read added (`BaseCurrency`), which a report's amounts are in;
    an amount with no currency known stays as Xero wrote it."""
    return cast(Json, _money(answer, None))


def _money(value: object, currency: str | None) -> object:
    if isinstance(value, list):
        return [_money(item, currency) for item in cast(list[object], value)]
    if not isinstance(value, dict):
        return value
    given = cast(Json, value)
    invoice = (
        cast(Json, given.get("Invoice") or {}) if isinstance(given.get("Invoice"), dict) else {}
    )
    named = given.get("CurrencyCode") or invoice.get("CurrencyCode") or given.get("BaseCurrency")
    currency = str(named or currency or "") or None
    if currency and given.get("RowType") in ("Row", "SummaryRow") and "Cells" in given:
        return {**given, "Cells": _cells(cast(list[Json], given["Cells"]), currency)}
    return {
        key: money.from_major(str(item), currency)
        if currency and key in AMOUNTS and _is_number(item)
        else _money(item, currency)
        for key, item in given.items()
    }


def _cells(cells: list[Json], currency: str) -> list[Json]:
    """A report row's cells, each after its first (the row's name) that holds a decimal amount
    as Atlas's money; dates and references stay as they are."""
    return [
        {**cell, "Value": money.from_major(str(cell["Value"]), currency)}
        if index > 0 and _DECIMAL.fullmatch(str(cell.get("Value") or ""))
        else cell
        for index, cell in enumerate(cells)
    ]


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _claims(access_token: str) -> Json:
    """The claims of Xero's access token (a JWT), unverified: only to tell which sign-in it is."""
    parts = access_token.split(".")
    if len(parts) != 3:
        return {}
    try:
        payload = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        claims: object = json.loads(payload)
    except ValueError:
        return {}
    return cast(Json, claims) if isinstance(claims, dict) else {}


def _basic(app: OAuthApp) -> str:
    return "Basic " + base64.b64encode(f"{app.client_id}:{app.client_secret}".encode()).decode()


async def _token_answer(app: OAuthApp, http: httpx.AsyncClient, form: dict[str, str]) -> Json:
    response = await http.post(
        app.token_url,
        data=form,
        headers={"Authorization": _basic(app), "Accept": "application/json"},
    )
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
        raise OAuthError("no_access_token", "Xero sent no access token.")
    kept = before.refresh_token if before is not None else None
    refresh_token = refreshed if isinstance(refreshed, str) else kept
    if refresh_token is None:
        raise OAuthError("no_refresh_token", "Xero sent no refresh token.")
    granted = tuple(str(answer.get("scope") or "").split())
    return Tokens(
        access_token=access,
        refresh_token=refresh_token,
        expires_at=now + float(answer.get("expires_in") or _ACCESS_SECONDS),
        scopes=granted or (before.scopes if before is not None else app.scopes),
    )


def _problem(response: httpx.Response) -> ProviderError:
    status = response.status_code
    answer = data_answer(response)
    words = _words(answer)
    said = f": {words}" if words else "."
    if status == 401:
        return ProviderError("token_refused", "Xero no longer accepts Atlas's sign-in.")
    if status == 403 and "AuthorizationUnsuccessful" in words:
        return ProviderError(
            "needs_reconnect", "Xero says Atlas was disconnected from this organisation."
        )
    if status == 403:
        return ProviderError("not_allowed", f"Xero didn't let Atlas do this{said}")
    if status == 404:
        return ProviderError("not_found", "Xero has no such record.")
    if status == 429:
        return _busy(response)
    return ProviderError("failed", f"Xero refused ({status}){said}", status=status)


def _busy(response: httpx.Response) -> ProviderError:
    problem = response.headers.get("x-rate-limit-problem", "minute").lower()
    wait = retry_after(response)
    if problem == "day":
        hours = f" It resets in about {max(1, round(wait / 3600))} hours." if wait else ""
        return ProviderError(
            "failed",
            f"Xero's daily allowance of requests for this organisation is used up.{hours}",
            status=429,
        )
    return ProviderError(
        "rate_limited",
        "Xero says Atlas is asking too often.",
        retry_after=wait if wait is not None else _BUSY_SECONDS.get(problem, 60.0),
    )


def _words(answer: Json) -> str:
    """Xero's own words for a refusal: each record's validation errors, else its message or
    detail."""
    said: list[str] = []
    for element in cast(list[Json], answer.get("Elements") or []):
        for error in cast(list[Json], element.get("ValidationErrors") or []):
            if message := str(error.get("Message") or "").strip():
                said.append(message)
    if said:
        return "; ".join(dict.fromkeys(said))
    for key in ("Detail", "Message", "Title"):
        if text := str(answer.get(key) or "").strip():
            return text
    return ""


def _json(response: httpx.Response) -> object:
    try:
        return response.json()
    except ValueError:
        return {}


XERO = FinanceApi(
    provider="xero",
    name=NAME,
    catalogue=CATALOGUE,
    send=send,
    money=in_money,
    limits=LIMITS,
    steps=STEPS,
    at=lambda organisation: organisation.id,
    at_once=AT_ONCE,
)
