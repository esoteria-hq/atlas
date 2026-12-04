"""Pipedrive: Atlas's OAuth client (a Marketplace app), Pipedrive's way of signing in and
refreshing, who signed in (the rep's own Pipedrive user) and in which company account, signing
out, the API calls reading makes, and those a change the rep approved makes (a deal's or person's
fields updated with v2, a note made with v1, who owns a record), within Pipedrive's limits.

Pipedrive's sign-in is at oauth.pipedrive.com, with no PKCE and no scopes in the link (they are
set on Atlas's app in Pipedrive's Developer Hub: `PIPEDRIVE_SCOPES`); the code exchange, refresh
and revoke send the client's id and secret by HTTP Basic. An access token lasts an hour, and every
token answer says where the company's API is (`api_domain`, https://<company>.pipedrive.com),
which is where who signed in is asked and every later request goes. A refresh may answer a new
refresh token, which replaces the one it used.

Organizations, persons, deals and activities are read from Pipedrive's v2 lists, which filter by
owner and by when a record was last updated and page by an opaque cursor; archived deals are
only in their own list, filtered the same way. Notes are only in v1:
a first read pages them newest first by offset (`start`, while `more_items_in_collection`), and
what changed since a time is those updated since it (`updated_since`), oldest first: never v1's
recents, which keep only the last 30 days. People are found by words
(a name, an address, a phone) with v2's persons search, and organizations by name with its
organizations search, for a live lookup. Pipedrive limits each token to a
burst of requests every two seconds and each company to a daily budget (`LIMITS`, which callers
keep within before each request).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import httpx

from atlas.crm_account import CrmAccount
from atlas.integrations.errors import ProviderError, provider_error, retry_after
from atlas.integrations.json_shapes import decoded_json, json_list, json_object
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.limits import Limit
from atlas.integrations.oauth import Account, OAuthApp, OAuthError, SignedOut, bearer, lasting
from atlas.integrations.tokens import Tokens

OAUTH = "https://oauth.pipedrive.com/oauth"
# Where a personal API token is first asked whose it is, before its company's own address is known.
_ANY_COMPANY = "https://api.pipedrive.com"
# The headers carrying a sign-in's token or a pasted API token on a request.
type Auth = Mapping[str, str]

# Pipedrive's burst limit is per token, 20 requests in two seconds on its smallest plan (more on
# larger ones), and every request spends some of the company's daily budget of API tokens: Atlas
# keeps to half the smallest burst and reads whole pages, so a run of changes is a few requests.
LIMITS = (Limit(10, 2.0),)
# A live lookup's search: a kind of request of its own, within the same burst.
SEARCH = "search"
# The fewest characters Pipedrive's search takes (one only for an exact match).
SEARCH_SHORTEST = 2
# The most a search answers (developers.pipedrive.com/docs/api/v1/Persons#searchPersons).
SEARCH_MOST = 100
# The most records a page holds, and the most asked for by id at once.
PAGE = 500
IDS = 100
# Pipedrive's words for a request the app's scopes don't cover, which only connecting again with
# the scopes Atlas's app now asks for fixes
# (pipedrive.readme.io/docs/marketplace-scopes-and-permissions-explanations).
_NO_SCOPE = "Scope and URL mismatch"
# The objects whose archived records Pipedrive lists apart: since 2025-07-15 `/api/v2/deals`
# leaves archived deals out, and `/api/v2/deals/archived` has them, read-only
# (developers.pipedrive.com/changelog, "archived deals and leads will not be returned").
ARCHIVED = frozenset({"deals"})

# Configure these sales scopes in Developer Hub; Pipedrive takes none from the consent URL.
PIPEDRIVE_SCOPES: tuple[str, ...] = (
    "base",
    "deals:full",
    "contacts:full",
    "activities:full",
    "leads:full",
    "mail:full",
    "products:full",
    "projects:full",
    "users:read",
    "search:read",
    "recents:read",
    "phone-integration",
    "goals:read",
)

# The refusals of a refresh that mean the rep's sign-in is gone (they uninstalled Atlas).
_SIGNED_OUT = frozenset({"invalid_grant"})
# A company's API address as Pipedrive's token answers say it: never another host.
_API_DOMAIN = re.compile(r"https://[a-z0-9][a-z0-9-]{0,62}\.pipedrive\.com")
# An API path reading uses: never outside the API.
_PATH = re.compile(r"/api/v[12]/[a-z]+(/search|/archived)?")
# A record a change the rep approved names: never outside the API.
_RECORD = re.compile(r"/api/v[12]/[a-z]+(/\d+)?")


def pipedrive_app(client_id: str, client_secret: str) -> OAuthApp:
    return OAuthApp(
        provider="pipedrive",
        name="Pipedrive",
        client_id=client_id,
        client_secret=client_secret,
        authorize_url=f"{OAUTH}/authorize",
        token_url=f"{OAUTH}/token",
        scopes=PIPEDRIVE_SCOPES,
    )


def consent_url(app: OAuthApp, *, redirect_uri: str, state: str, challenge: str) -> str:
    """Pipedrive's page, where the rep picks the company account and installs Atlas's app.
    Pipedrive takes no PKCE and no scopes here, so neither is sent."""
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
    """The rep's tokens for the code Pipedrive's page gave, with where the company's API is,
    `now` being Unix seconds. Pipedrive takes no PKCE verifier. Raises OAuthError."""
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
    response = await http.post(app.token_url, data=form, auth=_basic(app))
    return _tokens(app, _answer(response), now=now)


async def refresh(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens, *, now: float) -> Tokens:
    """Fresh tokens for `tokens`, `now` being Unix seconds: another hour, and the new refresh
    token when Pipedrive sends one (the one used then stops working). Raises SignedOut when
    Pipedrive refuses the refresh token (the rep uninstalled Atlas), OAuthError for any other
    refusal."""
    form = {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token}
    try:
        answer = _answer(await http.post(app.token_url, data=form, auth=_basic(app)))
    except OAuthError as refused:
        if refused.error in _SIGNED_OUT:
            raise SignedOut(refused.error) from refused
        raise
    return _tokens(app, answer, now=now, before=tokens)


async def account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in and where: the user the token is for, asked at the company's API
    (`users/me`), with their company account; the user's id is whose records are the rep's.
    Raises OAuthError."""
    response = await http.get(
        f"{tokens.api_domain}/api/v1/users/me", headers=bearer(tokens.access_token)
    )
    return _whose(json_object(_answer(response).get("data")), tokens.api_domain)


async def check_key(http: httpx.AsyncClient, auth: Auth) -> KeyAccount:
    """Whose Pipedrive a personal API token carried in `auth` is, and in which company, whose
    own address (https://<company>.pipedrive.com) every later request goes to as a sign-in's
    does. Raises KeyRefused in the user's words."""
    try:
        response = await http.get(f"{_ANY_COMPANY}/api/v1/users/me", headers=dict(auth))
    except httpx.HTTPError as error:
        raise KeyRefused("Pipedrive didn't answer. Nothing was saved; try again.") from error
    if response.status_code == 401:
        raise KeyRefused(
            "Pipedrive didn't take that token. Copy your personal API token again and paste it"
            " here."
        )
    try:
        me = json_object(_answer(response).get("data"))
        domain = str(me.get("company_domain") or "").lower()
        api = f"https://{domain}.pipedrive.com"
        if not _API_DOMAIN.fullmatch(api):
            raise OAuthError("no_api_domain", "Pipedrive didn't say where the company is.")
        found = _whose(me, api)
    except OAuthError as error:
        raise KeyRefused("Pipedrive didn't say whose that token is. Try again.") from error
    return KeyAccount(
        key=found.key,
        name=found.name,
        address=found.address,
        crm=found.crm,
        scopes=PIPEDRIVE_SCOPES,
    )


def _whose(me: dict[str, Any], api: str) -> Account:
    """Who `me` (`users/me`'s answer) is, in the company whose API is at `api`. Raises
    OAuthError."""
    email = str(me.get("email") or "")
    if not email:
        raise OAuthError("no_email", "Pipedrive didn't say the user's email.")
    company = str(me.get("company_name") or me.get("company_domain") or "")
    crm = CrmAccount(
        id=str(me.get("company_id") or ""),
        name=company or api,
        address=api,
        user=str(me.get("id") or ""),
    )
    return Account(email.lower(), str(me.get("name") or ""), crm=crm)


async def revoke(app: OAuthApp, http: httpx.AsyncClient, tokens: Tokens) -> None:
    """Sign Atlas out of the account: Pipedrive forgets the refresh token and the access tokens
    it gave. Raises httpx errors when Pipedrive can't be reached or refuses."""
    form = {"token": tokens.refresh_token, "token_type_hint": "refresh_token"}
    response = await http.post(f"{OAUTH}/revoke", data=form, auth=_basic(app))
    response.raise_for_status()


def products(scopes: tuple[str, ...]) -> list[str]:
    """None: Pipedrive's page has nothing to tick, so the rep installs Atlas's app whole or not
    at all."""
    return []


async def call(
    http: httpx.AsyncClient,
    auth: Auth,
    api: str,
    path: str,
    *,
    params: dict[str, str],
) -> dict[str, Any]:
    """Pipedrive's API at `path` on the company's address `api`, as the rep: its answer. Raises
    ProviderError (`token_refused`, a refreshed token may do; `rate_limited`, with how long
    Pipedrive asked Atlas to wait; `not_allowed`, a scope Atlas's app lacks or, in Pipedrive's
    words, what it doesn't let the rep do; `not_found`; `failed`), httpx errors when Pipedrive
    doesn't answer."""
    if not _API_DOMAIN.fullmatch(api) or not _PATH.fullmatch(path):
        raise ValueError(f"not a Pipedrive API address: {api!r} {path!r}")
    response = await http.get(f"{api}{path}", params=params, headers=dict(auth))
    if response.is_error:
        raise _problem(response)
    return json_object(decoded_json(response))


@dataclass(frozen=True)
class ListPage:
    records: list[dict[str, Any]]
    # Where the next page starts (v2's cursor, or v1's `start`); None after the last.
    next: str | None


async def changed(
    http: httpx.AsyncClient,
    auth: Auth,
    api: str,
    object: str,
    *,
    since: float,
    until: float | None,
    newest_first: bool,
    owner: str | None,
    cursor: str | None,
    archived: bool = False,
) -> ListPage:
    """One page of `object`'s records last updated from `since` to `until` (Unix seconds, both
    taken in; until None: up to now), newest or oldest first, owned by `owner` when given: one of
    v2's lists, its archived records' when `archived` (an object of `ARCHIVED`). Raises
    ProviderError."""
    params = {
        "updated_since": _rfc3339(since),
        "sort_by": "update_time",
        "sort_direction": "desc" if newest_first else "asc",
        "limit": str(PAGE),
    }
    if until is not None:
        # Pipedrive leaves out what was updated at `updated_until`; a second on takes it in.
        params["updated_until"] = _rfc3339(until + 1)
    if owner is not None:
        params["owner_id"] = owner
    if cursor is not None:
        params["cursor"] = cursor
    answer = await call(http, auth, api, _listed(object, archived), params=params)
    next_cursor = json_object(answer.get("additional_data")).get("next_cursor")
    return ListPage(_records(answer), str(next_cursor) if next_cursor else None)


async def by_ids(
    http: httpx.AsyncClient,
    auth: Auth,
    api: str,
    object: str,
    ids: list[str],
    *,
    archived: bool = False,
) -> list[dict[str, Any]]:
    """`object`'s records of `ids` (at most `IDS`), whoever owns them; its archived ones when
    `archived`. Raises ProviderError."""
    if not ids:
        return []
    params = {"ids": ",".join(ids[:IDS]), "limit": str(PAGE)}
    path = _listed(object, archived)
    return _records(await call(http, auth, api, path, params=params))


def _listed(object: str, archived: bool) -> str:
    if archived and object not in ARCHIVED:
        raise ValueError(f"Pipedrive lists no archived {object}")
    return f"/api/v2/{object}/archived" if archived else f"/api/v2/{object}"


async def notes_back(
    http: httpx.AsyncClient,
    auth: Auth,
    api: str,
    *,
    since: float,
    until: float | None,
    start: int,
) -> ListPage:
    """One page of the account's notes last updated from `since` to `until` (Unix seconds, both
    taken in), newest first: v1's notes from `start`. Those updated after `until` are left for
    what changed since, and the page reaching one older than `since` is the last. Raises
    ProviderError."""
    params = {"sort": "update_time DESC", "start": str(start), "limit": str(PAGE)}
    answer = await call(http, auth, api, "/api/v1/notes", params=params)
    found = [(note, seconds(str(note.get("update_time") or ""))) for note in _records(answer)]
    kept = [
        note
        for note, at in found
        if at is not None and at >= since and (until is None or at <= until)
    ]
    reached_since = any(at is not None and at < since for _, at in found)
    return ListPage(kept, None if reached_since else _next_start(answer))


async def notes_since(
    http: httpx.AsyncClient, auth: Auth, api: str, *, since: float, start: int
) -> ListPage:
    """One page of the account's notes updated from `since` (Unix seconds), oldest first: v1's
    notes from `start`. Raises ProviderError."""
    params = {
        "updated_since": _rfc3339(since),
        "sort": "update_time ASC",
        "start": str(start),
        "limit": str(PAGE),
    }
    answer = await call(http, auth, api, "/api/v1/notes", params=params)
    return ListPage(_records(answer), _next_start(answer))


async def search_persons(
    http: httpx.AsyncClient, auth: Auth, api: str, words: str, *, limit: int
) -> list[dict[str, Any]]:
    """The persons Pipedrive's search finds for `words` in their names, email addresses and phones
    (at least `SEARCH_SHORTEST` characters), whoever owns them, best first, at most `limit` (and
    `SEARCH_MOST`): each as the search answers it (`owner` and `organization` as objects, emails
    and phones as plain values). Raises ProviderError."""
    params = {"term": words, "fields": "name,email,phone", "limit": str(min(limit, SEARCH_MOST))}
    return await _found(http, auth, api, "/api/v2/persons/search", params)


async def search_organizations(
    http: httpx.AsyncClient, auth: Auth, api: str, words: str, *, limit: int
) -> list[dict[str, Any]]:
    """The organizations Pipedrive's search finds for `words` in their names (at least
    `SEARCH_SHORTEST` characters), whoever owns them, best first, at most `limit` (and
    `SEARCH_MOST`): each its `id` and `name`. Raises ProviderError."""
    params = {"term": words, "fields": "name", "limit": str(min(limit, SEARCH_MOST))}
    return await _found(http, auth, api, "/api/v2/organizations/search", params)


async def persons_at(
    http: httpx.AsyncClient, auth: Auth, api: str, organization: str, *, limit: int
) -> list[dict[str, Any]]:
    """The persons of `organization` (its id), whoever owns them, at most `limit`, as v2's list
    answers them. Raises ProviderError."""
    params = {"org_id": organization, "limit": str(min(limit, PAGE))}
    return _records(await call(http, auth, api, "/api/v2/persons", params=params))


async def _found(
    http: httpx.AsyncClient, auth: Auth, api: str, path: str, params: dict[str, str]
) -> list[dict[str, Any]]:
    answer = await call(http, auth, api, path, params=params)
    items = map(json_object, json_list(json_object(answer.get("data")).get("items")))
    return [found for found in (json_object(item.get("item")) for item in items) if found]


@dataclass(frozen=True)
class Stage:
    name: str
    # The chance a deal at this stage is won, 0 to 1; None when Pipedrive doesn't say.
    probability: float | None
    # The id of the pipeline it is a stage of.
    pipeline: str = ""


async def deal_stages(http: httpx.AsyncClient, auth: Auth, api: str) -> dict[str, Stage]:
    """Every pipeline's stages, by stage id. Raises ProviderError."""
    answer = await call(http, auth, api, "/api/v2/stages", params={"limit": str(PAGE)})
    stages: dict[str, Stage] = {}
    for stage in _records(answer):
        chance = stage.get("deal_probability")
        probability = float(chance) / 100 if isinstance(chance, int | float) else None
        stages[str(stage.get("id"))] = Stage(
            str(stage.get("name") or stage.get("id")),
            probability,
            str(stage.get("pipeline_id") or ""),
        )
    return stages


async def user_name(http: httpx.AsyncClient, auth: Auth, api: str, user_id: str) -> str:
    """The name of the company's user `user_id` (else their email); "" when Pipedrive has no such
    user. Raises ProviderError."""
    if not user_id.isdigit():
        return ""
    try:
        answer = await _sent(http, auth, api, "GET", f"/api/v1/users/{user_id}", None)
    except ProviderError as error:
        if error.kind == "not_found":
            return ""
        raise
    found = json_object(answer.get("data"))
    return str(found.get("name") or found.get("email") or "")


async def update(
    http: httpx.AsyncClient,
    auth: Auth,
    api: str,
    object: str,
    id: str,
    body: dict[str, Any],
) -> dict[str, Any]:
    """Change `object`'s record `id` (a deal, a person) to hold `body`'s fields, in one v2
    request; the record as Pipedrive now holds it. Raises ProviderError (`failed` with
    Pipedrive's words when it refuses the values)."""
    if not id.isdigit():
        raise ValueError(f"not a Pipedrive record id: {id!r}")
    answer = await _sent(http, auth, api, "PATCH", f"/api/v2/{object}/{id}", body)
    return json_object(answer.get("data"))


async def persons_by_email(http: httpx.AsyncClient, auth: Auth, api: str, email: str) -> list[str]:
    found = await _found(
        http,
        auth,
        api,
        "/api/v2/persons/search",
        {"term": email, "fields": "email", "exact_match": "true", "limit": "3"},
    )
    return [str(item["id"]) for item in found]


async def create_person(http: httpx.AsyncClient, auth: Auth, api: str, body: dict[str, Any]) -> str:
    """Create a person with observed identity; keep the actual returned native record ID."""
    answer = await _sent(http, auth, api, "POST", "/api/v2/persons", body)
    return str(json_object(answer.get("data")).get("id") or "")


async def add_note(http: httpx.AsyncClient, auth: Auth, api: str, body: dict[str, Any]) -> str:
    """Make a note (v1) of `body`'s content on the record it names; its id. Raises ProviderError
    (`failed` with Pipedrive's words when it refuses it)."""
    answer = await _sent(http, auth, api, "POST", "/api/v1/notes", body)
    return str(json_object(answer.get("data")).get("id") or "")


async def _sent(
    http: httpx.AsyncClient,
    auth: Auth,
    api: str,
    method: str,
    path: str,
    body: dict[str, Any] | None,
) -> dict[str, Any]:
    if not _API_DOMAIN.fullmatch(api) or not _RECORD.fullmatch(path):
        raise ValueError(f"not a Pipedrive API address: {api!r} {path!r}")
    response = await http.request(method, f"{api}{path}", json=body, headers=dict(auth))
    # A person's title is refused 403 when the company has no contact sync: Pipedrive refusing
    # that field, not who is asking (developers.pipedrive.com/docs/api/v1/Persons#updatePerson).
    refused_field = response.status_code == 403 and method != "GET" and "job_title" in (body or {})
    if response.status_code in (400, 422) or refused_field:
        raise ProviderError(
            "failed", f"Pipedrive refused the change: {_words(response) or 'no reason'}"
        )
    if response.is_error:
        raise _problem(response)
    return json_object(decoded_json(response))


def _problem(response: httpx.Response) -> ProviderError:
    if response.status_code == 429:
        wait = retry_after(response)
        reset = response.headers.get("x-ratelimit-reset", "")
        return ProviderError(
            "rate_limited",
            "Pipedrive says Atlas is asking too often.",
            retry_after=wait if wait is not None else (float(reset) if reset.isdigit() else None),
        )
    if response.status_code == 403:
        words = _words(response)
        if words and words != _NO_SCOPE:
            return ProviderError("not_allowed", f"Pipedrive doesn't let Atlas do this: {words}")
        return ProviderError(
            "not_allowed",
            "Atlas's app in Pipedrive isn't allowed this. Ask the user to connect Pipedrive again"
            " on the Connectors page.",
        )
    return provider_error("Pipedrive", response)


def _words(response: httpx.Response) -> str:
    answer = json_object(decoded_json(response))
    return str(answer.get("error") or answer.get("error_info") or "").strip()


def _next_start(answer: dict[str, Any]) -> str | None:
    """Where v1's next page starts; None after the last."""
    pagination = json_object(json_object(answer.get("additional_data")).get("pagination"))
    next_start = pagination.get("next_start")
    if pagination.get("more_items_in_collection") is not True or next_start is None:
        return None
    return str(next_start)


def _rfc3339(seconds: float) -> str:
    return datetime.fromtimestamp(int(seconds), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def seconds(value: str) -> float | None:
    """A Pipedrive time (v2's RFC 3339, or v1's "YYYY-MM-DD HH:MM:SS", UTC) in Unix seconds;
    None when there is none."""
    if not value:
        return None
    text = value.replace("Z", "+00:00") if "T" in value else f"{value.replace(' ', 'T')}+00:00"
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _records(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """A list's records (v1 answers `data: null` when there are none)."""
    return [record for record in map(json_object, json_list(answer.get("data"))) if record]


def _tokens(
    app: OAuthApp, answer: dict[str, Any], *, now: float, before: Tokens | None = None
) -> Tokens:
    access, refreshed = answer.get("access_token"), answer.get("refresh_token")
    refresh_token = (
        refreshed if isinstance(refreshed, str) else (before.refresh_token if before else None)
    )
    if not isinstance(access, str) or not refresh_token:
        raise OAuthError("no_refresh_token", "Pipedrive sent no token that can be refreshed.")
    api_domain = str(answer.get("api_domain") or (before.api_domain if before else "")).lower()
    if not _API_DOMAIN.fullmatch(api_domain.rstrip("/")):
        raise OAuthError("no_api_domain", "Pipedrive didn't say where the company's API is.")
    granted = tuple(str(answer.get("scope") or "").replace(",", " ").split())
    scopes = granted or (before.scopes if before else app.scopes)
    expires_at = lasting(answer.get("expires_in"), now=now)
    return Tokens(access, refresh_token, expires_at, scopes, api_domain.rstrip("/"))


def _answer(response: httpx.Response) -> dict[str, Any]:
    """An answer; raises OAuthError with Pipedrive's refusal (its `error`, else the status)."""
    answer = json_object(decoded_json(response))
    if response.is_error:
        refusal = answer.get("error") or response.status_code
        raise OAuthError(str(refusal), str(answer.get("message") or ""))
    return answer


def _basic(app: OAuthApp) -> httpx.BasicAuth:
    return httpx.BasicAuth(app.client_id, app.client_secret)
