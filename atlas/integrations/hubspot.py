"""HubSpot: Atlas's OAuth client (a public app), HubSpot's way of signing in and refreshing, who
signed in (the rep's own HubSpot user, as an owner of records) and in which account, signing out,
the CRM API calls reading makes, and those a change the rep approved makes (a record's properties
updated, a note made on it, who owns it), within HubSpot's limits.

HubSpot's sign-in has no PKCE: Atlas is a confidential client, and the code exchange and refresh
send the client's id and secret in the form (`/oauth/v3/token`). Every scope is required, so the
rep allows them all or none. An access token lasts 30 minutes; the refresh token keeps working
until the rep uninstalls Atlas. Who signed in comes from the token's metadata (the user's email,
the account's id and domain), and the owners API then finds the rep's owner id, the id records
are owned by.

Searches are limited to five requests a second and 10,000 results a query, and a public app to
110 requests in ten seconds an account (`LIMITS`, which callers keep within before each request).
A search reads a window of last-modified times a page at a time (`Window`); before it would page
past 10,000 results, the window narrows to where it has reached and starts again, so a first read
of any size goes on. A search can ask only for records associated with some others (the notes on
the contacts and deals Atlas read in), a few hundred ids at a time (`GROUPS` of `IN_AT_ONCE`).
"""

import json
import re
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, tzinfo
from typing import Any
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx

from atlas.crm_account import CrmAccount
from atlas.integrations.errors import ProviderError, provider_error, retry_after
from atlas.integrations.hubspot_scopes import OPTIONAL_SALES_SCOPES
from atlas.integrations.json_shapes import decoded_json, json_list, json_object
from atlas.integrations.limits import Limit
from atlas.integrations.oauth import Account, OAuthApp, OAuthError, SignedOut, lasting
from atlas.integrations.tokens import Tokens

API = "https://api.hubapi.com"

# Core CRM consent remains installable without paid sales/campaign features.
HUBSPOT_SCOPES: tuple[str, ...] = (
    "oauth",
    "crm.objects.contacts.read",
    "crm.objects.contacts.write",
    "crm.objects.companies.read",
    "crm.objects.deals.read",
    "crm.objects.deals.write",
    "crm.objects.owners.read",
    "crm.schemas.deals.read",
    "sales-email-read",
)

# HubSpot's limits for a public app (search: five a second; everything: 110 in ten seconds an
# account), kept with a little room.
SEARCH = "search"
LIMITS = (Limit(4, 1.0, frozenset({SEARCH})), Limit(100, 10.0))
# The most results one search answers, and the most a page holds.
SEARCH_CAP = 10_000
PAGE = 100
# The most filter groups a search takes (each ORed with the others), and the most ids Atlas
# names in one group's IN filter of associated records.
GROUPS = 5
IN_AT_ONCE = 100

# The refusals of a refresh that mean the rep's sign-in is gone (they uninstalled Atlas).
_SIGNED_OUT = frozenset({"BAD_REFRESH_TOKEN", "invalid_grant"})
# A CRM API path: never another host, never outside the CRM.
_PATH = re.compile(r"/crm/v[34]/[a-z0-9_/]+")


def hubspot_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        provider="hubspot",
        name="HubSpot",
        client_id=client_id,
        client_secret=client_secret,
        authorize_url="https://app.hubspot.com/oauth/authorize",
        token_url=f"{API}/oauth/v3/token",
        scopes=HUBSPOT_SCOPES,
        consent_params={"optional_scope": " ".join(OPTIONAL_SALES_SCOPES)},
    )


def consent_url(app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str:
    """HubSpot's page, where the rep picks the account and allows Atlas's scopes. HubSpot takes no
    PKCE, so `challenge` isn't sent."""
    query = {
        "client_id": app.client_id,
        "redirect_uri": redirect_uri,
        "scope": " ".join(app.scopes),
        "state": state,
        **app.consent_params,
    }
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
    """The rep's tokens for the code HubSpot's page gave, `now` being Unix seconds. HubSpot takes
    no PKCE verifier. Raises OAuthError."""
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": app.client_id,
        "client_secret": app.client_secret,
    }
    return _tokens(app, _answer(await http.post(app.token_url, data=form)), now=now)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens for `tokens`, `now` being Unix seconds: another 30 minutes, the refresh token
    kept unless HubSpot sends a new one. Raises SignedOut when HubSpot refuses the refresh token
    (the rep uninstalled Atlas), OAuthError for any other refusal."""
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
    """Who signed in and where: the user and account the token is for (its metadata), then the
    rep's owner id among the account's owners, by their user id. Raises OAuthError."""
    access_token = tokens.access_token
    response = await http.get(f"{API}/oauth/v1/access-tokens/{access_token}")
    info = _answer(response)
    email, user_id = str(info.get("user") or ""), info.get("user_id")
    if not email:
        raise OAuthError("no_email", "HubSpot didn't say the user's email.")
    owners = await http.get(
        f"{API}/crm/v3/owners",
        params={"email": email, "limit": "100"},
        headers=_bearer(access_token),
    )
    found = [json_object(owner) for owner in json_list(_answer(owners).get("results"))]
    owner = next((o for o in found if o.get("userId") == user_id), found[0] if found else None)
    if owner is None:
        raise OAuthError("no_owner", "The user isn't one of the HubSpot account's owners.")
    hub_id = str(info.get("hub_id") or "")
    name = " ".join(str(owner.get(part) or "") for part in ("firstName", "lastName")).strip()
    domain = str(info.get("hub_domain") or "") or f"account {hub_id}"
    crm = CrmAccount(id=hub_id, name=domain, address="", user=str(owner.get("id") or ""))
    return Account(email.lower(), name, crm=crm)


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Sign Atlas out of the account: HubSpot forgets the refresh token, so nothing is refreshed.
    Raises httpx errors when HubSpot can't be reached or refuses."""
    response = await http.delete(f"{API}/oauth/v1/refresh-tokens/{tokens.refresh_token}")
    response.raise_for_status()


def products(scopes: tuple[str, ...]) -> list[str]:
    """None: HubSpot's page has nothing to tick, so the rep allows all of Atlas's scopes or
    none."""
    return []


async def call(
    http: httpx.AsyncClient,
    access_token: str,
    method: str,
    path: str,
    *,
    params: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """HubSpot's CRM API at `path` as the rep: its answer. Raises ProviderError (`token_refused`,
    a refreshed token may do; `rate_limited`, with how long HubSpot asked Atlas to wait;
    `not_allowed`, a scope Atlas's sign-in lacks; `not_found`; `failed`), httpx errors when
    HubSpot doesn't answer."""
    if not _PATH.fullmatch(path):
        raise ValueError(f"not a HubSpot CRM path: {path!r}")
    response = await http.request(
        method, f"{API}{path}", params=params, json=body, headers=_bearer(access_token)
    )
    if response.is_error:
        raise _problem(response)
    return json_object(decoded_json(response))


@dataclass(frozen=True)
class Window:
    """Where a search is in an object's records: those last modified from `since` to `until`
    (milliseconds; `until` taken in when `inclusive`), newest or oldest first, from result
    `offset`."""

    since: int
    until: int | None
    newest_first: bool
    offset: int = 0
    inclusive: bool = True

    @property
    def cursor(self) -> str:
        return json.dumps(asdict(self))

    @staticmethod
    def from_cursor(cursor: str) -> "Window":
        return Window(**json.loads(cursor))


@dataclass(frozen=True)
class SearchPage:
    results: list[dict[str, Any]]
    # Where the next page is; None after the last.
    next: Window | None


async def search(
    http: httpx.AsyncClient,
    access_token: str,
    object: str,
    window: Window,
    *,
    modified: str,
    properties: tuple[str, ...],
    owner: str | None,
    on: tuple[tuple[str, tuple[str, ...]], ...] = (),
) -> SearchPage:
    """One page of `object`'s records in `window`, by their `modified` property, owned by `owner`
    when given and, with `on`, associated with one of its records (each an object and some of its
    ids, `("contact", ("5512",))`, at most `GROUPS` of them with `IN_AT_ONCE` ids each); each
    result's id and `properties`. Raises ProviderError."""
    since, until = window.since, window.until
    filters: list[dict[str, Any]] = [
        {"propertyName": modified, "operator": "GTE", "value": str(since)}
    ]
    if until is not None:
        operator = "LTE" if window.inclusive else "LT"
        filters.append({"propertyName": modified, "operator": operator, "value": str(until)})
    if owner is not None:
        filters.append({"propertyName": "hubspot_owner_id", "operator": "EQ", "value": owner})
    groups = [
        {"filters": [*filters, {"propertyName": f"associations.{to}", "operator": "IN",
                                "values": list(ids)}]}
        for to, ids in on
    ] or [{"filters": filters}]  # fmt: skip
    direction = "DESCENDING" if window.newest_first else "ASCENDING"
    body: dict[str, Any] = {
        "filterGroups": groups,
        "sorts": [{"propertyName": modified, "direction": direction}],
        "properties": list(properties),
        "limit": PAGE,
        "after": str(window.offset),
    }
    answer = await call(http, access_token, "POST", f"/crm/v3/objects/{object}/search", body=body)
    results = [json_object(result) for result in json_list(answer.get("results"))]
    after = json_object(json_object(answer.get("paging")).get("next")).get("after")
    if after is None or not results:
        return SearchPage(results, None)
    if int(after) + PAGE <= SEARCH_CAP:
        return SearchPage(results, replace(window, offset=int(after)))
    return SearchPage(results, _narrowed(window, results, modified))


async def search_words(
    http: httpx.AsyncClient,
    access_token: str,
    object: str,
    words: str,
    *,
    modified: str,
    properties: tuple[str, ...],
    limit: int,
) -> list[dict[str, Any]]:
    """`object`'s records whose searchable properties (names, email, company, phone) the words
    fit, the latest changed (its last-modified property `modified`) first, at most `limit` (and a
    page); each result's id and `properties`. Raises ProviderError."""
    body: dict[str, Any] = {
        "query": words,
        # Unsorted, HubSpot answers the oldest made first, so a common name finds the oldest.
        "sorts": [{"propertyName": modified, "direction": "DESCENDING"}],
        "properties": list(properties),
        "limit": min(limit, PAGE),
    }
    answer = await call(http, access_token, "POST", f"/crm/v3/objects/{object}/search", body=body)
    return [json_object(result) for result in json_list(answer.get("results"))]


async def associations(
    http: httpx.AsyncClient, access_token: str, from_object: str, to_object: str, ids: list[str]
) -> dict[str, tuple[str, ...]]:
    """The ids of the `to_object` records each of `ids` is associated with; ids with none are
    left out. Raises ProviderError."""
    if not ids:
        return {}
    answer = await call(
        http,
        access_token,
        "POST",
        f"/crm/v4/associations/{from_object}/{to_object}/batch/read",
        body={"inputs": [{"id": id} for id in ids]},
    )
    found: dict[str, tuple[str, ...]] = {}
    for result in map(json_object, json_list(answer.get("results"))):
        to = [str(json_object(item).get("toObjectId", "")) for item in json_list(result.get("to"))]
        found[str(json_object(result.get("from")).get("id", ""))] = tuple(t for t in to if t)
    return found


async def batch_read(
    http: httpx.AsyncClient,
    access_token: str,
    object: str,
    ids: list[str],
    *,
    properties: tuple[str, ...],
) -> list[dict[str, Any]]:
    """`object`'s records of `ids` (at most a page), each with its id and `properties`. Raises
    ProviderError."""
    if not ids:
        return []
    answer = await call(
        http,
        access_token,
        "POST",
        f"/crm/v3/objects/{object}/batch/read",
        body={"properties": list(properties), "inputs": [{"id": id} for id in ids[:PAGE]]},
    )
    return [json_object(result) for result in json_list(answer.get("results"))]


@dataclass(frozen=True)
class PipelineStage:
    label: str
    closed: bool
    # 0 to 1; None when HubSpot doesn't say.
    probability: float | None
    # The id of the pipeline it is a stage of.
    pipeline: str = ""


async def deal_stages(http: httpx.AsyncClient, access_token: str) -> dict[str, PipelineStage]:
    """Every deal pipeline's stages, by stage id, each pipeline's in its order. Raises
    ProviderError."""
    answer = await call(http, access_token, "GET", "/crm/v3/pipelines/deals")
    stages: dict[str, PipelineStage] = {}
    for pipeline in map(json_object, json_list(answer.get("results"))):
        for stage in map(json_object, json_list(pipeline.get("stages"))):
            metadata = json_object(stage.get("metadata"))
            chance = metadata.get("probability")
            stages[str(stage.get("id"))] = PipelineStage(
                label=str(stage.get("label") or stage.get("id")),
                closed=str(metadata.get("isClosed")).lower() == "true",
                probability=float(chance) if chance not in (None, "") else None,
                pipeline=str(pipeline.get("id") or ""),
            )
    return stages


async def owner_name(http: httpx.AsyncClient, access_token: str, owner_id: str) -> str:
    """The name of the account's owner `owner_id` (else their email); "" when HubSpot has no such
    owner. Raises ProviderError."""
    try:
        found = await call(http, access_token, "GET", f"/crm/v3/owners/{owner_id}")
    except ProviderError as error:
        if error.kind == "not_found":
            return ""
        raise
    name = " ".join(str(found.get(part) or "") for part in ("firstName", "lastName")).strip()
    return name or str(found.get("email") or "")


async def time_zone(http: httpx.AsyncClient, access_token: str) -> tzinfo:
    """The account's time zone, as its account details name it (`timeZone`); UTC when they name
    none Atlas knows. Raises ProviderError, httpx errors when HubSpot doesn't answer."""
    response = await http.get(f"{API}/account-info/v3/details", headers=_bearer(access_token))
    if response.is_error:
        raise _problem(response)
    named = json_object(decoded_json(response)).get("timeZone")
    try:
        return ZoneInfo(named) if isinstance(named, str) and named else UTC
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


async def update(
    http: httpx.AsyncClient,
    access_token: str,
    object: str,
    id: str,
    properties: dict[str, str],
) -> dict[str, Any]:
    """Change `object`'s record `id` to hold `properties`, in one request; HubSpot's answer.
    Raises ProviderError (`failed` with HubSpot's words when it refuses the values)."""
    if not id.isdigit():
        raise ValueError(f"not a HubSpot record id: {id!r}")
    return await _changing(
        http, access_token, "PATCH", f"/crm/v3/objects/{object}/{id}", {"properties": properties}
    )


async def contacts_by_email(http: httpx.AsyncClient, access_token: str, email: str) -> list[str]:
    """Use exact email filtering before deciding that a contact is missing."""
    answer = await call(
        http,
        access_token,
        "POST",
        "/crm/v3/objects/contacts/search",
        body={
            "filterGroups": [
                {"filters": [{"propertyName": "email", "operator": "EQ", "value": email}]}
            ],
            "properties": ["email"],
            "limit": 3,
        },
    )
    if int(answer.get("total") or 0) > 2:
        raise ValueError(
            "Several CRM records have this email; resolve identity before creating or logging."
        )
    return [str(item["id"]) for item in answer.get("results", [])]


async def create(
    http: httpx.AsyncClient, access_token: str, object: str, body: dict[str, Any]
) -> dict[str, Any]:
    """Make a record of `object` (its properties and associations in `body`); HubSpot's answer,
    the new record's `id` among it. Raises ProviderError (`failed` with HubSpot's words when it
    refuses it)."""
    return await _changing(http, access_token, "POST", f"/crm/v3/objects/{object}", body)


async def _changing(
    http: httpx.AsyncClient, access_token: str, method: str, path: str, body: dict[str, Any]
) -> dict[str, Any]:
    try:
        return await call(http, access_token, method, path, body=body)
    except _Refused as refused:
        raise ProviderError("failed", f"HubSpot refused the change: {refused}") from refused


def _narrowed(window: Window, results: list[dict[str, Any]], modified: str) -> Window | None:
    """The window from where this page reached, from its first result again: paging on would
    pass the search's 10,000-result cap. The records at the edge are read again (harmless); when
    the page reached no further than the window's edge, past it. None when no result says when
    it changed, so there is nowhere to go on from."""
    values = (str(json_object(r.get("properties")).get(modified) or "") for r in results)
    stamps = [_millis(value) for value in values if value]
    if not stamps:
        return None
    reached = min(stamps) if window.newest_first else max(stamps)
    edge = window.until if window.newest_first else window.since
    if window.newest_first:
        return replace(window, until=reached, offset=0, inclusive=reached != edge)
    return replace(window, since=reached + (1 if reached == edge else 0), offset=0)


def _millis(value: str) -> int:
    return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)


class _Refused(ProviderError):
    """HubSpot refused the request's values (its words are the message)."""


def _problem(response: httpx.Response) -> ProviderError:
    answer = json_object(decoded_json(response))
    category = str(answer.get("category") or answer.get("errorType") or "")
    message = str(answer.get("message") or "").strip()
    if response.status_code in (400, 409, 422) and message:
        return _Refused("failed", message)
    if response.status_code == 429 or category == "RATE_LIMIT":
        return ProviderError(
            "rate_limited",
            "HubSpot says Atlas is asking too often.",
            retry_after=retry_after(response),
        )
    if response.status_code == 403 and category == "MISSING_SCOPES":
        return ProviderError(
            "not_allowed",
            "Atlas's sign-in to HubSpot doesn't allow this. Ask the user to connect HubSpot again"
            " on the Connectors page.",
        )
    return provider_error("HubSpot", response)


def _tokens(
    app: OAuthApp, answer: dict[str, Any], *, now: float, before: Tokens | None = None
) -> Tokens:
    access, refreshed = answer.get("access_token"), answer.get("refresh_token")
    refresh_token = (
        refreshed if isinstance(refreshed, str) else (before.refresh_token if before else None)
    )
    if not isinstance(access, str) or not refresh_token:
        raise OAuthError("no_refresh_token", "HubSpot sent no token that can be refreshed.")
    granted = tuple(str(scope) for scope in json_list(answer.get("scopes")))
    # Every scope is required, so a sign-in that went through granted them all.
    scopes = granted or (before.scopes if before else app.scopes)
    return Tokens(access, refresh_token, lasting(answer.get("expires_in"), now=now), scopes)


def _answer(response: httpx.Response) -> dict[str, Any]:
    """An OAuth answer; raises OAuthError with HubSpot's refusal (its `status`, or `error`)."""
    answer = json_object(decoded_json(response))
    if response.is_error:
        refusal = answer.get("status") or answer.get("error") or response.status_code
        raise OAuthError(str(refusal), str(answer.get("message") or ""))
    return answer


def _bearer(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}
