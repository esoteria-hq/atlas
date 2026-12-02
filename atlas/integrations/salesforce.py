"""Salesforce: Atlas's OAuth client (a connected app), Salesforce's way of signing in and
refreshing, who signed in (the rep's own Salesforce user, as the owner of records) and in which
CRM account (and its address, where its API is reached), signing out, the REST API calls reading
makes (a Lightning note's whole words among them), and those a change the rep approved makes (a
record's fields updated, a note made on it), within the pace Atlas keeps.

Salesforce signs in by the OAuth web server flow with PKCE at login.salesforce.com; the code
exchange and refresh send the client's id and secret in the form. Its token answer carries no
expiry (an access token lasts the account's session timeout, two hours unless its admin says
otherwise, after it was last used), so Atlas takes it to last `SESSION` and refreshes it sooner
when Salesforce refuses it; the refresh token doesn't rotate. Who signed in comes from
Salesforce's identity service (userinfo: the user, their CRM account and its My Domain, where
every API call goes). Connecting also asks the account its name, which only an account with API
access answers: one whose plan has none (Professional without the API add-on) is refused with
words that point to the CSV upload, before anything is stored.

A CRM account's API requests are limited by a daily allowance shared by every app it uses
(100,000 a day plus 1,000 a licence for Enterprise; 15,000 for a Developer edition), and SOQL
answers up to 2,000 records a request, so Atlas paces itself well under it (`LIMITS`, which
callers keep within before each request) and never retries a refusal for the allowance being
spent.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from atlas.crm_account import CrmAccount
from atlas.integrations.errors import ProblemKind, ProviderError, provider_error
from atlas.integrations.json_shapes import decoded_json, json_list, json_object
from atlas.integrations.limits import Limit
from atlas.integrations.oauth import Account, AccountRefused, OAuthApp, OAuthError, SignedOut
from atlas.integrations.tokens import Tokens

LOGIN = "https://login.salesforce.com"
API_VERSION = "v67.0"

# The REST API (reading now; writing contacts, opportunities and notes for changes the rep
# approves), signing in again without the rep (refresh_token), and who signed in (id).
SALESFORCE_SCOPES: tuple[str, ...] = ("api", "refresh_token", "id")

# How long an access token is taken to last: Salesforce's default session timeout.
SESSION = 2 * 60 * 60.0

# At most ten requests a minute: no more than 14,400 a day, under the smallest account's allowance,
# while a run's changes take a request or two an object.
REQUEST = "request"
LIMITS = (Limit(10, 60.0),)

# What the rep is told when their CRM account or user can't use the API, by Salesforce's error code.
_NO_API = {
    "API_DISABLED_FOR_ORG": (
        "Your Salesforce plan doesn't let apps connect. Upload a CSV export instead."
    ),
    "API_CURRENTLY_DISABLED": (
        "Your Salesforce user isn't allowed to use apps. Ask your Salesforce admin to turn on API"
        " Enabled for you, then connect again."
    ),
}
# The refusals of a refresh that mean the rep's sign-in is gone.
_SIGNED_OUT = frozenset({"invalid_grant", "inactive_user", "inactive_org"})
# A page of a query: never another host, never outside the REST API.
_NEXT = re.compile(r"/services/data/v\d+\.\d+/query(All)?/[A-Za-z0-9-]+")


def salesforce_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        provider="salesforce",
        name="Salesforce",
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=f"{LOGIN}/services/oauth2/authorize",
        token_url=f"{LOGIN}/services/oauth2/token",
        scopes=SALESFORCE_SCOPES,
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
    """The rep's tokens for the code Salesforce's login page gave, with the sign-in's PKCE
    verifier, `now` being Unix seconds. Raises OAuthError."""
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": redirect_uri,
        "client_id": app.client_id,
        "client_secret": app.client_secret,
    }
    return _tokens(app, _answer(await http.post(app.token_url, data=form)), now=now)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """A fresh access token for `tokens`, `now` being Unix seconds; the refresh token kept unless
    Salesforce sends a new one. Raises SignedOut when Salesforce refuses the refresh token (the rep
    revoked Atlas, or their user or CRM account is gone), OAuthError for any other refusal."""
    form = {
        "grant_type": "refresh_token",
        "refresh_token": tokens.refresh_token,
        "client_id": app.client_id,
        "client_secret": app.client_secret,
    }
    try:
        answer = _answer(await http.post(app.token_url, data=form))
    except OAuthError as refused:
        if refused.error in _SIGNED_OUT:
            raise SignedOut(refused.error) from refused
        raise
    return _tokens(app, answer, now=now, before=tokens)


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in and where: the user, their CRM account and its address (Salesforce's
    userinfo), and the account's name, which only an account with API access answers. Raises
    AccountRefused for an account or user that can't use the API, OAuthError for anything else."""
    access_token = tokens.access_token
    info = _answer(
        await http.get(f"{LOGIN}/services/oauth2/userinfo", headers=_bearer(access_token))
    )
    email, user_id = str(info.get("email") or ""), str(info.get("user_id") or "")
    if not email or not user_id:
        raise OAuthError("no_user", "Salesforce didn't say who signed in.")
    address = _address(json_object(info.get("urls")))
    if address is None:
        raise OAuthError("no_address", "Salesforce didn't say where your company's account is.")
    try:
        found = await query(http, access_token, address, "SELECT Name FROM Organization")
    except SalesforceError as error:
        refused = _NO_API.get(error.code)
        if refused is not None:
            raise AccountRefused(error.code, refused) from error
        raise OAuthError("no_org", str(error)) from error
    org_id = str(info.get("organization_id") or "")
    org_name = next((str(r.get("Name") or "") for r in found.records), "") or f"account {org_id}"
    crm = CrmAccount(id=org_id, name=org_name, address=address, user=user_id)
    name = str(info.get("name") or "").strip()
    return Account(email.lower(), name, crm=crm)


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Sign Atlas out of the CRM account: Salesforce forgets the refresh token and every access
    token it gave. Raises httpx errors when Salesforce can't be reached or refuses."""
    response = await http.post(
        f"{LOGIN}/services/oauth2/revoke", data={"token": tokens.refresh_token}
    )
    response.raise_for_status()


def products(scopes: tuple[str, ...]) -> list[str]:
    """None: Salesforce's page has nothing to tick, so the rep allows all of Atlas or none."""
    return []


@dataclass(frozen=True)
class QueryPage:
    records: list[dict[str, Any]]
    # Where the next batch is (a `nextRecordsUrl`); None after the last.
    next: str | None


async def query(
    http: httpx.AsyncClient, access_token: str, address: str, soql: str, *, every: bool = False
) -> QueryPage:
    """The first batch of records `soql` finds in the CRM account at `address`; `every` asks
    queryAll, which takes in deleted and archived records too. Raises ProviderError
    (`token_refused`, a refreshed token may do; `not_allowed`, an account or user without API
    access, or a record the rep can't see; `failed`, the account's daily allowance spent among
    others), httpx errors when Salesforce doesn't answer."""
    endpoint = "queryAll" if every else "query"
    answer = await _get(http, access_token, address, f"/{endpoint}", {"q": soql})
    return _page(answer)


async def more(http: httpx.AsyncClient, access_token: str, address: str, next: str) -> QueryPage:
    """The batch of a query that `next` (a `nextRecordsUrl`) says. Raises ProviderError."""
    if not _NEXT.fullmatch(next):
        raise ValueError(f"not a Salesforce query's next batch: {next!r}")
    answer = await _get(http, access_token, address, next, None)
    return _page(answer)


async def search(
    http: httpx.AsyncClient, access_token: str, address: str, sosl: str
) -> list[dict[str, Any]]:
    """The records a SOSL search finds in the CRM account. Raises ProviderError."""
    answer = await _get(http, access_token, address, "/search", {"q": sosl})
    return [json_object(record) for record in json_list(answer.get("searchRecords"))]


async def version_data(
    http: httpx.AsyncClient, access_token: str, address: str, version_id: str
) -> bytes:
    """The body of a file's version (a Lightning note's whole words, as HTML) in the CRM account
    at `address`. Raises ProviderError."""
    if not re.fullmatch(r"068[A-Za-z0-9]{12,15}", version_id):
        raise ValueError(f"not a Salesforce file version: {version_id!r}")
    path = f"/services/data/{API_VERSION}/sobjects/ContentVersion/{version_id}/VersionData"
    response = await http.get(f"{_api_base(address)}{path}", headers=_bearer(access_token))
    if response.is_error:
        raise _problem(response)
    return response.content


async def update(
    http: httpx.AsyncClient,
    access_token: str,
    address: str,
    object: str,
    id: str,
    fields: dict[str, Any],
) -> None:
    """Change `object`'s record `id` in the CRM account to hold `fields`, in one request. Raises
    ProviderError (`failed` with Salesforce's words when it refuses the values: a validation
    rule, a picklist value)."""
    if not re.fullmatch(r"[A-Za-z]+", object) or not re.fullmatch(r"[A-Za-z0-9]{15,18}", id):
        raise ValueError(f"not a Salesforce record: {object!r} {id!r}")
    await _send(http, access_token, address, "PATCH", f"/sobjects/{object}/{id}", fields)


async def create(
    http: httpx.AsyncClient, access_token: str, address: str, object: str, fields: dict[str, Any]
) -> str:
    """Make a record of `object` in the CRM account holding `fields`; its id. Raises ProviderError
    (`failed` with Salesforce's words when it refuses it)."""
    if not re.fullmatch(r"[A-Za-z]+", object):
        raise ValueError(f"not a Salesforce object: {object!r}")
    answer = await _send(http, access_token, address, "POST", f"/sobjects/{object}", fields)
    return str(answer.get("id") or "")


def soql_time(seconds: float) -> str:
    """A SOQL datetime literal (whole seconds, UTC) for Unix seconds."""
    return datetime.fromtimestamp(int(seconds), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def soql_text(value: str) -> str:
    """A SOQL string literal."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def sosl_words(words: str) -> str:
    """The rep's words as a SOSL search's terms, Salesforce's reserved characters escaped."""
    return re.sub(r"([?&|!{}\[\]()^~*:\\\"'+-])", r"\\\1", words.strip())


async def _get(
    http: httpx.AsyncClient,
    access_token: str,
    address: str,
    path: str,
    params: dict[str, str] | None,
) -> dict[str, Any]:
    base = _api_base(address)
    within = path if path.startswith("/services/") else f"/services/data/{API_VERSION}{path}"
    response = await http.get(f"{base}{within}", params=params, headers=_bearer(access_token))
    if response.is_error:
        raise _problem(response)
    return json_object(decoded_json(response))


async def _send(
    http: httpx.AsyncClient,
    access_token: str,
    address: str,
    method: str,
    path: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    url = f"{_api_base(address)}/services/data/{API_VERSION}{path}"
    response = await http.request(method, url, json=body, headers=_bearer(access_token))
    if response.status_code == 400:
        answers = json_list(decoded_json(response))
        first = json_object(answers[0]) if answers else {}
        words = str(first.get("message") or "").strip() or "it gave no reason"
        code = str(first.get("errorCode") or "")
        raise SalesforceError("failed", f"Salesforce refused the change: {words}", code)
    if response.is_error:
        raise _problem(response)
    return json_object(decoded_json(response)) if response.content else {}


def _api_base(address: str) -> str:
    """The CRM account's address as one requests may go to: https, on Salesforce's own hosts."""
    parts = urlsplit(address)
    host = parts.hostname or ""
    if parts.scheme != "https" or not host.endswith(".salesforce.com") or parts.username:
        raise ValueError(f"not a Salesforce address: {address!r}")
    return f"https://{host}"


def _address(urls: dict[str, Any]) -> str | None:
    """Where the CRM account's API is reached: its My Domain, else the REST address's host."""
    for found in (urls.get("custom_domain"), urls.get("rest")):
        if isinstance(found, str) and found:
            try:
                return _api_base(found)
            except ValueError:
                return None
    return None


def _page(answer: dict[str, Any]) -> QueryPage:
    records = [json_object(record) for record in json_list(answer.get("records"))]
    next = answer.get("nextRecordsUrl")
    return QueryPage(records, next if isinstance(next, str) and next else None)


class SalesforceError(ProviderError):
    """A refusal from Salesforce's API, with its error code (`API_DISABLED_FOR_ORG`; empty when
    it gave none)."""

    def __init__(
        self, kind: ProblemKind, message: str, code: str, *, retry_after: float | None = None
    ) -> None:
        super().__init__(kind, message, retry_after=retry_after)
        self.code = code


def _problem(response: httpx.Response) -> SalesforceError:
    answers = json_list(decoded_json(response))
    first = json_object(answers[0]) if answers else {}
    code, message = str(first.get("errorCode") or ""), str(first.get("message") or "")
    if response.status_code == 401 or code == "INVALID_SESSION_ID":
        return SalesforceError(
            "token_refused", "Salesforce no longer accepts Atlas's sign-in.", code
        )
    if code in _NO_API:
        return SalesforceError("not_allowed", _NO_API[code], code)
    if code == "REQUEST_LIMIT_EXCEEDED":
        return SalesforceError(
            "failed",
            "Salesforce says your company has used up today's requests from apps; Atlas picks up"
            " again once Salesforce allows more.",
            code,
        )
    if response.status_code == 403:
        return SalesforceError(
            "not_allowed", f"Salesforce doesn't let Atlas see this: {message}", code
        )
    error = provider_error("Salesforce", response)
    return SalesforceError(error.kind, str(error), code, retry_after=error.retry_after)


def _tokens(
    app: OAuthApp, answer: dict[str, Any], *, now: float, before: Tokens | None = None
) -> Tokens:
    access, refreshed = answer.get("access_token"), answer.get("refresh_token")
    refresh_token = (
        refreshed if isinstance(refreshed, str) else (before.refresh_token if before else None)
    )
    if not isinstance(access, str) or not refresh_token:
        raise OAuthError("no_refresh_token", "Salesforce sent no token that can be refreshed.")
    granted = tuple(str(answer.get("scope") or "").split())
    scopes = granted or (before.scopes if before else app.scopes)
    return Tokens(access, refresh_token, now + SESSION, scopes)


def _answer(response: httpx.Response) -> dict[str, Any]:
    """An OAuth or identity answer; raises OAuthError with Salesforce's refusal."""
    answer = json_object(decoded_json(response))
    if response.is_error:
        refusal = answer.get("error") or response.status_code
        raise OAuthError(str(refusal), str(answer.get("error_description") or ""))
    return answer


def _bearer(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}
