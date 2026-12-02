"""QuickBooks Online, through Intuit's REST accounting API (`finance_api`), connected by a
QuickBooks admin with Esoteria's Intuit app (`.scratch/finance-connections/catalogue.md`, QuickBooks
Online): Intuit's OAuth 2.0 authorization code (no PKCE: a confidential client, its secret in the
key file, the code exchanged by HTTP Basic), asking for the accounting scope and OpenID's to say who
signed in, never QuickBooks Payments'. Intuit sends the browser back with the company's `realmId`
beside the code (`Tokens.company`); the connection is that company and who signed in (OpenID's
userinfo `sub`), named by the company's name, its API at the company's own address
(`CrmAccount.address`, `/v3/company/<realmId>` on production's host, or the sandbox's on a profile
set to it, which Esoteria's development keys alone reach). Access lasts an hour; the refresh token
is new on every refresh. Removing the connection revokes it at Intuit.

Every request asks for JSON at one pinned minor version, and keeps within QuickBooks' limits for the
company: 10 requests a second and 500 a minute. A busy answer (429) is waited out for the minute
Intuit asks. Every POST of a change carries `requestid`, QuickBooks' idempotency, made from its
Finance card's id. Amounts come as decimal numbers of the record's currency (its `CurrencyRef`, a
report's header currency, or for items the company's home currency) and become Atlas's money."""

import base64
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote, urlencode

import httpx

from atlas import config
from atlas.crm_account import CrmAccount
from atlas.integrations import money
from atlas.integrations.errors import ProviderError, retry_after
from atlas.integrations.finance_api import FinanceApi, Request
from atlas.integrations.json_shapes import data_answer
from atlas.integrations.limits import Limit
from atlas.integrations.oauth import Account, OAuthApp, OAuthError, SignedOut
from atlas.integrations.quickbooks_actions import CATALOGUE, STEPS
from atlas.integrations.tokens import Tokens

type Json = dict[str, Any]

NAME = "QuickBooks"
AUTHORIZE_URL = "https://appcenter.intuit.com/connect/oauth2"
TOKEN_URL = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
REVOKE_URL = "https://developer.api.intuit.com/v2/oauth2/tokens/revoke"
# The accounting API and who signed in; never `com.intuit.quickbooks.payment`, which charges cards.
SCOPES = ("com.intuit.quickbooks.accounting", "openid", "email", "profile")
# The minor version Atlas's catalogue was written against; QuickBooks ignores any lower one.
MINOR_VERSION = "75"
# An access token's life when Intuit's answer doesn't say: an hour.
_ACCESS_SECONDS = 3600.0
# How long QuickBooks asks a busy caller to wait when its answer doesn't say.
_BUSY_SECONDS = 60.0
LIMITS = (Limit(10, 1.0), Limit(500, 60.0))
# The fields QuickBooks writes money in, as decimal numbers of the record's currency.
AMOUNTS = frozenset(
    {"TotalAmt", "Balance", "BalanceWithJobs", "Amount", "UnitPrice", "UnappliedAmt",
     "TotalTax", "PurchaseCost", "OpenBalance"}
)  # fmt: skip


@dataclass(frozen=True)
class Environment:
    """Where Intuit's API and OpenID userinfo are, for real companies or sandbox ones."""

    api: str
    accounts: str


PRODUCTION = Environment(
    "https://quickbooks.api.intuit.com", "https://accounts.platform.intuit.com"
)
# Intuit's sandbox discovery document names its own accounts host.
SANDBOX = Environment(
    "https://sandbox-quickbooks.api.intuit.com", "https://sandbox-accounts.platform.intuit.com"
)


def environment() -> Environment:
    """The profile's: Intuit's sandbox when config.yaml says so, else production."""
    return SANDBOX if config.quickbooks_sandbox() else PRODUCTION


def quickbooks_app(client_id: str, client_secret: str) -> OAuthApp:
    """Esoteria's Intuit app: its client id and secret. Without them QuickBooks isn't offered."""
    return OAuthApp(
        provider="quickbooks",
        name=NAME,
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=AUTHORIZE_URL,
        token_url=TOKEN_URL,
        scopes=SCOPES,
    )


def consent_url(app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str:
    """Intuit's page, where an admin signs in and picks the company. Intuit takes no PKCE."""
    query = {
        "client_id": app.client_id,
        "response_type": "code",
        "scope": " ".join(app.scopes),
        "redirect_uri": redirect_uri,
        "state": state,
    }
    return f"{app.authorize_url}?{urlencode(query, quote_via=quote)}"


async def exchange_code(
    app: OAuthApp,
    http: httpx.AsyncClient,
    *,
    code: str,
    verifier: str,
    redirect_uri: str,
    now: float,
) -> Tokens:
    """The company's tokens for the code Intuit's page gave. Raises OAuthError."""
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
    return _tokens(await _token_answer(app, http, form), app, now=now)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens: another hour, and the new refresh token Intuit gives. Raises SignedOut when
    Intuit refuses the refresh token (the app disconnected), OAuthError otherwise."""
    form = {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token}
    try:
        answer = await _token_answer(app, http, form)
    except OAuthError as refused:
        if refused.error == "invalid_grant":
            raise SignedOut(refused.error) from refused
        raise
    return _tokens(answer, app, now=now, before=tokens)


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Disconnect Esoteria's app from the company at Intuit, by the refresh token. Raises httpx's
    status error when Intuit refuses."""
    response = await http.post(
        REVOKE_URL,
        json={"token": tokens.refresh_token},
        headers={"Authorization": _basic(app), "Accept": "application/json"},
    )
    response.raise_for_status()


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in (OpenID's userinfo, keyed by its `sub`) in which company (the realm Intuit
    returned with the code, named by its company info, which only a token for it can read).
    Raises OAuthError."""
    realm = tokens.company
    if not realm:
        raise OAuthError("no_company", "Intuit didn't say which company was picked.")
    where = environment()
    address = f"{where.api}/v3/company/{quote(realm, safe='')}"
    try:
        response = await http.get(
            f"{where.accounts}/v1/openid_connect/userinfo",
            headers={
                "Authorization": f"Bearer {tokens.access_token}",
                "Accept": "application/json",
            },
        )
        response.raise_for_status()
        who = data_answer(response)
        path = f"/companyinfo/{quote(realm, safe='')}"
        info = await send(http, tokens.access_token, Request("GET", path, at=address), once=None)
    except (ProviderError, httpx.HTTPError) as error:
        raise OAuthError("profile_failed", str(error)) from error
    company = cast(Json, info.get("CompanyInfo") or {})
    user, email = str(who.get("sub") or ""), str(who.get("email") or "")
    if not user:
        raise OAuthError("no_account", "Intuit didn't say who signed in.")
    name = " ".join(str(who.get(part) or "") for part in ("givenName", "familyName")).strip()
    company_name = str(company.get("CompanyName") or company.get("LegalName") or realm)
    return Account(
        email.lower(),
        name or email,
        crm=CrmAccount(id=realm, name=company_name, address=address, user=user),
    )


async def send(http: httpx.AsyncClient, token: str, request: Request, *, once: str | None) -> Json:
    """QuickBooks' answer to one request in the company at `request.at`, as the admin who
    connected it: JSON at the pinned minor version, a POST carrying `once` as its `requestid`,
    an invoice's send its address in the query and an empty body. Raises ProviderError
    (`needs_reconnect` when the connection doesn't say where its company is, `token_refused` for a
    401, `not_allowed`, `rate_limited`, `failed` with QuickBooks' words and status), httpx errors
    when QuickBooks doesn't answer."""
    if not request.at:
        raise ProviderError("needs_reconnect", "Atlas doesn't know which QuickBooks company it is.")
    query = {"minorversion": MINOR_VERSION}
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    url = request.at + request.path
    if request.method == "POST":
        if once is not None:
            query["requestid"] = once
        if request.path.endswith("/send"):
            # Intuit's send takes its address in the query and an empty octet-stream body.
            query |= {k: str(v) for k, v in request.params.items() if v is not None}
            headers["Content-Type"] = "application/octet-stream"
            response = await http.post(f"{url}?{urlencode(query)}", content=b"", headers=headers)
        else:
            body = {k: v for k, v in request.params.items() if v is not None}
            response = await http.post(f"{url}?{urlencode(query)}", json=body, headers=headers)
    else:
        query |= {k: _text(v) for k, v in request.params.items() if v is not None}
        response = await http.request(request.method, f"{url}?{urlencode(query)}", headers=headers)
    if response.is_success:
        return data_answer(response)
    raise _problem(response)


def in_money(answer: Json) -> Json:
    """QuickBooks' answer with every amount as Atlas's money, in the currency of the record it is
    on (its `CurrencyRef`, inherited by its lines), and a report's money columns in its header's
    currency; an amount with no currency known stays as QuickBooks wrote it."""
    return cast(Json, _money(answer, None))


def _money(value: object, currency: str | None) -> object:
    if isinstance(value, list):
        return [_money(item, currency) for item in cast(list[object], value)]
    if not isinstance(value, dict):
        return value
    given = cast(Json, value)
    named = cast(Json, given.get("CurrencyRef") or {}).get("value")
    header = cast(Json, given.get("Header") or {}).get("Currency")
    currency = str(named or header or currency or "") or None
    if "Columns" in given and currency:
        return _report(given, currency)
    return {
        key: money.from_major(str(item), currency)
        if currency and key in AMOUNTS and _is_number(item)
        else _money(item, currency)
        for key, item in given.items()
    }


def _report(report: Json, currency: str) -> Json:
    """A report with each value in its money columns (ColType `Money`) as Atlas's money."""
    columns = cast(list[Json], cast(Json, report.get("Columns") or {}).get("Column") or [])
    kinds = [str(column.get("ColType") or "") for column in columns]

    def rows(value: object) -> object:
        if isinstance(value, list):
            return [rows(item) for item in cast(list[object], value)]
        if not isinstance(value, dict):
            return value
        given = cast(Json, value)
        changed = {key: rows(item) for key, item in given.items() if key != "ColData"}
        if "ColData" in given:
            cells = cast(list[Json], given["ColData"])
            changed["ColData"] = [
                {**cell, "value": money.from_major(str(cell["value"]), currency)}
                if index < len(kinds) and kinds[index] == "Money" and _is_decimal(cell.get("value"))
                else cell
                for index, cell in enumerate(cells)
            ]
        return changed

    return {**report, "Rows": rows(report.get("Rows"))}


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_decimal(value: object) -> bool:
    try:
        float(str(value))
    except ValueError:
        return False
    return bool(str(value).strip())


def _text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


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
        raise OAuthError("no_access_token", "Intuit sent no access token.")
    kept = before.refresh_token if before is not None else None
    refresh_token = refreshed if isinstance(refreshed, str) else kept
    if refresh_token is None:
        raise OAuthError("no_refresh_token", "Intuit sent no refresh token.")
    # Intuit grants every scope asked or none, and its answer doesn't list them.
    return Tokens(
        access_token=access,
        refresh_token=refresh_token,
        expires_at=now + float(answer.get("expires_in") or _ACCESS_SECONDS),
        scopes=app.scopes,
        company=before.company if before is not None else "",
    )


def _problem(response: httpx.Response) -> ProviderError:
    status = response.status_code
    words = _fault_words(data_answer(response))
    said = f": {words}" if words else "."
    if status == 401:
        return ProviderError("token_refused", "QuickBooks no longer accepts Atlas's sign-in.")
    if "Object Not Found" in words:
        return ProviderError("not_found", f"QuickBooks has no such record{said}")
    if status == 403:
        return ProviderError("not_allowed", f"QuickBooks didn't let Atlas do this{said}")
    if status == 429:
        return ProviderError(
            "rate_limited",
            "QuickBooks says Atlas is asking too often.",
            retry_after=retry_after(response) or _BUSY_SECONDS,
        )
    return ProviderError("failed", f"QuickBooks refused ({status}){said}", status=status)


def _fault_words(answer: Json) -> str:
    """QuickBooks' own words for a refusal: each error's message and detail."""
    fault = cast(Json, answer.get("Fault") or {})
    said: list[str] = []
    for error in cast(list[Json], fault.get("Error") or []):
        parts = (str(error.get(key) or "").strip() for key in ("Message", "Detail"))
        said.append(": ".join(dict.fromkeys(part for part in parts if part)))
    return "; ".join(part for part in said if part)


QUICKBOOKS = FinanceApi(
    provider="quickbooks",
    name=NAME,
    catalogue=CATALOGUE,
    send=send,
    money=in_money,
    limits=LIMITS,
    steps=STEPS,
)
