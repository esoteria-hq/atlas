"""Scripted fake of Salesforce's sign-in and REST API, served to the engine's HTTP client
in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Salesforce
provider is built on it (`fake.provider()`), and `fake.requests` records every request in order,
with the fake clock's time it came at.

    fake = FakeSalesforce(clock)                                   # the engine's clock
    maya = SalesforceUser("005NW0000MAYA", "maya@northwind.io", "Maya", "Chen")
    fake.accept_code("code-1", maya, challenge=query["code_challenge"])   # the login page's code
    fake.org.add(contact("003NW0000PRIYA", "priya@acme.com", owner=maya.id, modified=when))

One org (`fake.org_info`: its id, name and My Domain instance) with its users. Sign-in is the
OAuth web server flow with PKCE at login.salesforce.com: `POST /services/oauth2/token` takes the
client's id and secret and, for a code, the verifier whose S256 is the challenge the code was given
with; it answers an access token with the org's `instance_url` and the user's identity URL (`id`),
and no expiry (`fake.session` is how long a token lasts unused), and a refresh token that never
rotates (`fake.refreshes`); a code it wasn't given, or given twice, is refused (`invalid_grant`),
and so is a refresh after `fake.refuse_refreshes()`. `GET /services/oauth2/userinfo` says whose a
token is; `POST /services/oauth2/revoke` signs Atlas out (`fake.revoked`).

The REST API is at the instance, under `/services/data/v67.0/`: `query` and `queryAll` (over
`fake.org`, `tests/fakes/salesforce_org.py`), a batch of `fake.batch_size` (200) records a page with
`nextRecordsUrl` to the next, `search` (SOSL), and a Lightning note's body as its version's bytes
(`sobjects/ContentVersion/<id>/VersionData`). An access token that ran out, or any after
`fake.expire_access()`, is 401 `INVALID_SESSION_ID`. Every API request counts against the org's
`fake.allowance` a day, said in each answer's `Sforce-Limit-Info`; past it the API answers 403
`REQUEST_LIMIT_EXCEEDED`. `fake.disable_api(code)` makes every API request 403 with that error
code, as an org whose plan has no API access answers; `fake.fail(object, status)` answers every
query of `object` with `status`.

A change the rep approved: `PATCH .../sobjects/<object>/<id>` updates a record's fields (204) and
`POST .../sobjects/<object>` makes one (a Note), as the token's user; `fake.writes` are those
requests, in order, and `fake.refuse_changes(code, message)` refuses every one with that error.
Each user (`fake.user(...)`) is a User record too, so a query can ask a record's `Owner.Name`, and
the org lists the default sales process's stages as `OpportunityStage` records.
"""

import base64
import hashlib
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast
from urllib.parse import parse_qsl

import httpx

from atlas.integrations.providers import Provider
from atlas.integrations.salesforce import SALESFORCE_SCOPES, salesforce_app
from atlas.integrations.tokens import Tokens
from tests.fakes.salesforce_org import (
    API_VERSION,
    SalesforceOrg,
    SoqlError,
    opportunity_stages,
    organization,
)
from tests.fakes.salesforce_org import user as user_record

type Json = dict[str, Any]

CLIENT_ID = "salesforce-client-id"
CLIENT_SECRET = "salesforce-client-secret"
LOGIN = "login.salesforce.com"
_DATA = f"/services/data/{API_VERSION}"


@dataclass(frozen=True)
class SalesforceOrgInfo:
    id: str
    name: str
    # The org's My Domain, where its API is reached.
    instance: str


NORTHWIND = SalesforceOrgInfo("00DNW0000000001EAA", "Northwind", "northwind.my.salesforce.com")


@dataclass(frozen=True)
class SalesforceUser:
    id: str
    email: str
    first_name: str = ""
    last_name: str = ""


@dataclass(frozen=True)
class Recorded:
    method: str
    url: httpx.URL
    headers: httpx.Headers
    at: datetime
    form: dict[str, str] = field(default_factory=dict[str, str])
    body: Json = field(default_factory=dict[str, Any])


@dataclass(frozen=True)
class _Grant:
    user: SalesforceUser
    challenge: str | None = None


class FakeSalesforce(httpx.AsyncBaseTransport):
    """Salesforce's OAuth, its identity service, and the REST API over one org."""

    def __init__(self, clock: Callable[[], datetime], org: SalesforceOrgInfo = NORTHWIND) -> None:
        self.org_info = org
        self.org = SalesforceOrg(clock)
        self.org.add(organization(org.id, org.name), *opportunity_stages())
        self.requests: list[Recorded] = []
        # How long an access token keeps working (the org's session timeout).
        self.session = timedelta(hours=2)
        # Salesforce's batches are 2,000 at most and as few as 200, whatever a query's LIMIT: "no
        # guarantee that the requested batch size is the actual batch size" (REST API Developer
        # Guide, headers_queryoptions.htm).
        self.batch_size = 200
        self.allowance = 100_000
        self._clock = clock
        self._users: dict[str, SalesforceUser] = {}
        self._codes: dict[str, _Grant] = {}
        self._tokens: dict[str, tuple[_Grant, datetime]] = {}
        self._refresh_tokens: dict[str, _Grant] = {}
        self._dead: set[str] = set()
        self._refusing_refreshes = False
        self._api_disabled: str | None = None
        self._failures: dict[str, int] = {}
        self._refusal: Json | None = None
        self._results: dict[str, list[Json]] = {}
        self._used = 0
        self._serial = 0
        self._lock = threading.Lock()

    def provider(self) -> Provider:
        """The engine's Salesforce provider: the fake's OAuth client, on this transport."""
        app = salesforce_app(CLIENT_ID, CLIENT_SECRET)
        return Provider(app, httpx.AsyncClient(transport=self))

    def user(self, *users: SalesforceUser) -> None:
        for user in users:
            self._users[user.id] = user
            name = f"{user.first_name} {user.last_name}".strip()
            self.org.add(user_record(user.id, name, user.email))

    def refuse_changes(self, code: str, message: str) -> None:
        """Salesforce refuses every change with this error, as a validation rule does."""
        self._refusal = {"message": message, "errorCode": code, "fields": []}

    @property
    def writes(self) -> list[Recorded]:
        """The engine's requests that changed the org (or tried to), in order."""
        return [
            r
            for r in self.requests
            if r.method in ("PATCH", "POST") and r.url.path.startswith(f"{_DATA}/sobjects/")
        ]

    def accept_code(self, code: str, user: SalesforceUser, *, challenge: str | None = None) -> None:
        """The login page hands the rep's browser `code` for `user` allowing Atlas, for the
        sign-in whose PKCE challenge was `challenge`."""
        self.user(user)
        with self._lock:
            self._codes[code] = _Grant(user, challenge)

    def signed_in(self, user: SalesforceUser) -> Tokens:
        """Tokens Salesforce gave `user`, as a finished sign-in stores them."""
        self.user(user)
        with self._lock:
            answer = self._issue(_Grant(user))
        expires_at = self._clock().timestamp() + self.session.total_seconds()
        return Tokens(
            answer["access_token"], answer["refresh_token"], expires_at, SALESFORCE_SCOPES
        )

    def expire_access(self) -> None:
        """Salesforce refuses every access token it gave so far."""
        with self._lock:
            self._dead |= set(self._tokens)

    def refuse_refreshes(self) -> None:
        self._refusing_refreshes = True

    def disable_api(self, code: str = "API_DISABLED_FOR_ORG") -> None:
        """Every API request is refused with `code`, as an org without API access answers."""
        self._api_disabled = code

    def expire_queries(self) -> None:
        """Forget query locators as Salesforce does once they expire."""
        self._results.clear()

    def fail(self, object: str, status: int) -> None:
        self._failures[object] = status

    def queries(self, object: str | None = None) -> list[str]:
        """The SOQL of the engine's queries (of `object`'s records, when named), in order."""
        found = [
            r.url.params["q"]
            for r in self.requests
            if r.url.path in (f"{_DATA}/query", f"{_DATA}/queryAll") and "q" in r.url.params
        ]
        return [q for q in found if object is None or f" FROM {object} " in f"{q} "]

    @property
    def api_requests(self) -> list[Recorded]:
        return [r for r in self.requests if r.url.path.startswith("/services/data/")]

    @property
    def refreshes(self) -> list[Recorded]:
        return [r for r in self.requests if r.form.get("grant_type") == "refresh_token"]

    @property
    def revoked(self) -> list[str]:
        """The tokens the engine signed Atlas out with, in order."""
        return [r.form.get("token", "") for r in self.requests if r.url.path.endswith("/revoke")]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        kind = request.headers.get("content-type", "")
        form = dict(parse_qsl(content.decode())) if "form-urlencoded" in kind else {}
        body = cast(Json, json.loads(content)) if "json" in kind and content else {}
        recorded = Recorded(request.method, request.url, request.headers, self._clock(), form, body)
        self.requests.append(recorded)
        host, path = request.url.host, request.url.path
        if host == LOGIN and path == "/services/oauth2/token":
            return self._token(form)
        if host == LOGIN and path == "/services/oauth2/revoke":
            return self._revoke(form.get("token", ""))
        if host == LOGIN and path == "/services/oauth2/userinfo":
            grant = self._granted(request.headers)
            if grant is None:
                return httpx.Response(403, text="Bad_OAuth_Token")
            return httpx.Response(200, json=self._userinfo(grant.user))
        if host != self.org_info.instance or not path.startswith(f"{_DATA}/"):
            return httpx.Response(
                404, json=[_error("NOT_FOUND", "The requested resource does not exist")]
            )
        grant = self._granted(request.headers)
        if grant is None:
            return httpx.Response(
                401, json=[_error("INVALID_SESSION_ID", "Session expired or invalid")]
            )
        if path.startswith(f"{_DATA}/sobjects/") and request.method in ("PATCH", "POST"):
            return self._change(
                request.method, path.removeprefix(f"{_DATA}/sobjects/"), body, grant
            )
        return self._api(path.removeprefix(f"{_DATA}/"), request.url.params)

    def _change(self, method: str, path: str, body: Json, grant: "_Grant") -> httpx.Response:
        if self._refusal is not None:
            return httpx.Response(400, json=[self._refusal])
        type, _, id = path.partition("/")
        if method == "POST" and not id:
            made = self.org.create(type, body, owner=grant.user.id)
            return httpx.Response(201, json={"id": made, "success": True, "errors": []})
        refused = self.org.update(type, id, body)
        if refused is not None:
            status = 404 if refused["errorCode"] == "NOT_FOUND" else 400
            return httpx.Response(status, json=[refused])
        return httpx.Response(204)

    def _api(self, path: str, params: Any) -> httpx.Response:
        if self._api_disabled is not None:
            message = "The REST API is not enabled for this Organization."
            return httpx.Response(403, json=[_error(self._api_disabled, message)])
        with self._lock:
            if self._used >= self.allowance:
                return httpx.Response(
                    403, json=[_error("REQUEST_LIMIT_EXCEEDED", "TotalRequests Limit exceeded.")]
                )
            self._used += 1
            used = self._used
        headers = {"Sforce-Limit-Info": f"api-usage={used}/{self.allowance}"}
        try:
            if path in ("query", "queryAll"):
                soql = str(params.get("q", ""))
                object = soql.partition(" FROM ")[2].split(" ")[0]
                if object in self._failures:
                    status = self._failures[object]
                    return httpx.Response(
                        status, json=[_error("UNKNOWN_EXCEPTION", "An unexpected error occurred.")]
                    )
                rows = self.org.query(soql, every=path == "queryAll")
                return httpx.Response(200, json=self._page(path, rows, 0), headers=headers)
            if path.startswith(("query/", "queryAll/")):
                endpoint, _, locator = path.partition("/")
                results, _, offset = locator.rpartition("-")
                rows = self._results.get(results)
                if rows is None:
                    return httpx.Response(
                        400, json=[_error("INVALID_QUERY_LOCATOR", "invalid query locator")]
                    )
                return httpx.Response(
                    200, json=self._page(endpoint, rows, int(offset), results), headers=headers
                )
            if path == "search":
                found = self.org.search(str(params.get("q", "")))
                return httpx.Response(200, json={"searchRecords": found}, headers=headers)
            if path.startswith("sobjects/ContentVersion/") and path.endswith("/VersionData"):
                return self._version_data(path.split("/")[2], headers)
        except SoqlError as malformed:
            return httpx.Response(400, json=[_error("MALFORMED_QUERY", str(malformed))])
        return httpx.Response(
            404, json=[_error("NOT_FOUND", "The requested resource does not exist")]
        )

    def _version_data(self, id: str, headers: dict[str, str]) -> httpx.Response:
        """A file's version's body, as its bytes."""
        if "ContentVersion" in self._failures:
            status = self._failures["ContentVersion"]
            return httpx.Response(
                status, json=[_error("UNKNOWN_EXCEPTION", "An unexpected error occurred.")]
            )
        version = next((r for r in self.org.records_of("ContentVersion") if r.id == id), None)
        if version is None:
            return httpx.Response(
                404, json=[_error("NOT_FOUND", "The requested resource does not exist")]
            )
        body = str(version.fields.get("VersionData") or "").encode()
        return httpx.Response(
            200, content=body, headers={**headers, "Content-Type": "application/octetstream"}
        )

    def _page(self, endpoint: str, rows: list[Json], offset: int, results: str = "") -> Json:
        """One batch of a query's records from `offset`, with the next batch's address."""
        batch = rows[offset : offset + self.batch_size]
        answer: Json = {"totalSize": len(rows), "done": True, "records": batch}
        if offset + self.batch_size < len(rows):
            if not results:
                with self._lock:
                    self._serial += 1
                    results = f"01gNW{self._serial:013d}"
                self._results[results] = rows
            answer["done"] = False
            answer["nextRecordsUrl"] = f"{_DATA}/{endpoint}/{results}-{offset + self.batch_size}"
        return answer

    def _token(self, form: dict[str, str]) -> httpx.Response:
        if (form.get("client_id"), form.get("client_secret")) != (CLIENT_ID, CLIENT_SECRET):
            return _oauth_error("invalid_client_id", "client identifier invalid")
        with self._lock:
            if form.get("grant_type") == "refresh_token":
                grant = self._refresh_tokens.get(form.get("refresh_token", ""))
                if grant is None or self._refusing_refreshes:
                    return _oauth_error("invalid_grant", "expired access/refresh token")
                answer = self._issue(grant)
                del answer["refresh_token"]
                return httpx.Response(200, json=answer)
            if form.get("grant_type") != "authorization_code" or not form.get("redirect_uri"):
                return _oauth_error("invalid_request", "missing parameters")
            grant = self._codes.pop(form.get("code", ""), None)
            if grant is None:
                return _oauth_error("invalid_grant", "invalid authorization code")
            if (
                grant.challenge is not None
                and _s256(form.get("code_verifier", "")) != grant.challenge
            ):
                return _oauth_error("invalid_grant", "invalid code verifier")
            return httpx.Response(200, json=self._issue(grant))

    def _issue(self, grant: _Grant) -> Json:
        """A new access token (and refresh token) for `grant`. Called under the lock."""
        self._serial += 1
        access = f"{self.org_info.id}!salesforce-access-{self._serial}"
        refresh = f"salesforce-refresh-{self._serial}"
        self._tokens[access] = (grant, self._clock() + self.session)
        self._refresh_tokens[refresh] = grant
        return {
            "access_token": access,
            "refresh_token": refresh,
            "signature": "c2lnbmF0dXJl",
            "scope": " ".join(SALESFORCE_SCOPES),
            "instance_url": f"https://{self.org_info.instance}",
            "id": f"https://{LOGIN}/id/{self.org_info.id}/{grant.user.id}",
            "token_type": "Bearer",
            "issued_at": str(int(self._clock().timestamp() * 1000)),
        }

    def _revoke(self, token: str) -> httpx.Response:
        with self._lock:
            gone = self._refresh_tokens.pop(token, None) or self._tokens.pop(token, None)
        if gone is None:
            return _oauth_error("unsupported_token_type", "this token type is not supported")
        return httpx.Response(200)

    def _userinfo(self, user: SalesforceUser) -> Json:
        instance = f"https://{self.org_info.instance}"
        return {
            "sub": f"https://{LOGIN}/id/{self.org_info.id}/{user.id}",
            "user_id": user.id,
            "organization_id": self.org_info.id,
            "preferred_username": user.email,
            "nickname": user.first_name.lower(),
            "name": f"{user.first_name} {user.last_name}".strip(),
            "email": user.email,
            "email_verified": True,
            "given_name": user.first_name,
            "family_name": user.last_name,
            "zoneinfo": "America/Los_Angeles",
            "urls": {
                "rest": f"{instance}/services/data/v{{version}}/",
                "query": f"{instance}/services/data/v{{version}}/query/",
                "custom_domain": instance,
            },
            "active": True,
            "user_type": "STANDARD",
        }

    def _granted(self, headers: httpx.Headers) -> _Grant | None:
        token = headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            held = self._tokens.get(token)
            if held is None or token in self._dead or self._clock() >= held[1]:
                return None
            # A session lasts its timeout after it was last used.
            self._tokens[token] = (held[0], self._clock() + self.session)
            return held[0]


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _error(code: str, message: str) -> Json:
    return {"message": message, "errorCode": code}


def _oauth_error(error: str, description: str) -> httpx.Response:
    return httpx.Response(400, json={"error": error, "error_description": description})
