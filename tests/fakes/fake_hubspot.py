"""Scripted fake of HubSpot's sign-in and CRM API, served to the engine's HTTP client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's HubSpot provider
is built on it (`fake.provider()`), and `fake.requests` records every request in order, with the
fake clock's time it came at.

    fake = FakeHubSpot(clock)                                  # the engine's clock
    maya = HubSpotUser("301", 9001, "maya@northwind.io", "Maya", "Chen")
    fake.accept_code("code-1", maya)                           # HubSpot's page's code
    fake.crm.add(contact("5512", "priya@acme.com", owner="301", modified=when))

One account (`fake.account`: its hub id and domain) with its users, each an owner of records by
owner id (`fake.user(...)`; `accept_code` and `signed_in` add theirs). Sign-in is OAuth v3:
`POST /oauth/v3/token` takes the client's id and secret in the form and answers 30-minute access
tokens with a refresh token that keeps working (`fake.refreshes`); a code it wasn't given, or
given twice, is refused, and so is a refresh after `fake.refuse_refreshes()` (`BAD_REFRESH_TOKEN`).
`GET /oauth/v1/access-tokens/<token>` says whose a token is; `DELETE
/oauth/v1/refresh-tokens/<token>` signs Atlas out (`fake.revoked`). `GET /crm/v3/owners` finds
owners by email.

The CRM answers over `fake.crm` (`tests/fakes/hubspot_crm.py`): searches, batch reads,
association reads and the deal pipelines. An access token that ran out, or any after
`fake.expire_access()`, is 401. HubSpot's limits are kept on the fake clock: more than five
searches in a second, or 110 requests in ten seconds, is 429 (`fake.throttled`).
`fake.fail(object, status)` answers every search of `object` with `status`. `GET
/crm/v3/objects/<object>/<id>` reads one record (its `properties`, else every property). The dated
paths HubSpot's published catalogue calls (`RunAppAction`), `/crm/objects/<date>/<object>/…` with
the object by name or by type id (`0-3` for deals), are answered as the undated ones in every way:
searches, reads, failures, limits and changes.

A change the rep approved: `PATCH /crm/v3/objects/<object>/<id>` updates a record's properties and
`POST /crm/v3/objects/<object>` makes one (a note, with its associations); `GET
/crm/v3/owners/<id>` names an owner; `GET /account-info/v3/details` gives the account's
`timeZone` (`fake.account.time_zone`). `fake.writes` are those changing requests, in order.
`fake.refuse_changes(message)` refuses every change with HubSpot's validation error and those
words; `fake.after_writes(object, **properties)` is a workflow setting the properties again on each
record of `object` changed; `fake.fail_reads_after_writes()` makes every read after a change fail
(500).
"""

import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast
from urllib.parse import parse_qsl

import httpx

from atlas.integrations.hubspot import HUBSPOT_SCOPES, hubspot_app
from atlas.integrations.providers import Provider
from atlas.integrations.tokens import Tokens
from tests.fakes.hubspot_crm import MODIFIED, HubSpotCrm

type Json = dict[str, Any]

CLIENT_ID = "hubspot-client-id"
CLIENT_SECRET = "hubspot-client-secret"
_TOKEN_LIFE = timedelta(minutes=30)
_SEARCHES_A_SECOND = 5
_REQUESTS_IN_TEN_SECONDS = 110
# The objects a dated path may name by HubSpot's type id.
_OBJECT_TYPES = {"0-1": "contacts", "0-2": "companies", "0-3": "deals"}
# A dated path's start: `/crm/objects/2026-09/` or `/crm/objects/2026-09-beta/`, then the object.
_DATED = re.compile(r"/crm/objects/\d{4}-\d{2}(?:-beta)?/([^/]+)")


@dataclass(frozen=True)
class HubSpotAccount:
    hub_id: int
    domain: str
    # The account's time zone, as its account details name it.
    time_zone: str = "US/Eastern"


NORTHWIND = HubSpotAccount(4512345, "northwind.io")


@dataclass(frozen=True)
class HubSpotUser:
    """One user of the account, and the owner id HubSpot gives them on records."""

    owner_id: str
    user_id: int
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
    user: HubSpotUser
    scopes: tuple[str, ...]


class FakeHubSpot(httpx.AsyncBaseTransport):
    """HubSpot's OAuth, its token metadata and owners, and the CRM API over one account."""

    def __init__(
        self,
        clock: Callable[[], datetime],
        account: HubSpotAccount = NORTHWIND,
    ) -> None:
        self.account = account
        self.crm = HubSpotCrm(clock)
        self.requests: list[Recorded] = []
        # The requests answered 429 for passing HubSpot's limits.
        self.throttled: list[Recorded] = []
        self._clock = clock
        self._users: dict[str, HubSpotUser] = {}
        self._codes: dict[str, _Grant] = {}
        self._tokens: dict[str, tuple[_Grant, datetime]] = {}
        self._refresh_tokens: dict[str, _Grant] = {}
        self._dead: set[str] = set()
        self._refusing_refreshes = False
        self._failures: dict[str, int] = {}
        self._refusal: str | None = None
        self._note_refusal: str | None = None
        self._workflows: dict[str, dict[str, str]] = {}
        self._reads_fail_after_writes = False
        self._read_failure_after_count: int | None = None
        self._serial = 0
        self._lock = threading.Lock()

    def provider(self) -> Provider:
        """The engine's HubSpot provider: the fake's OAuth client, on this transport."""
        return Provider(hubspot_app(CLIENT_ID, CLIENT_SECRET), httpx.AsyncClient(transport=self))

    def user(self, *users: HubSpotUser) -> None:
        """The account has these users, each an owner of records."""
        for user in users:
            self._users[user.owner_id] = user

    def accept_code(self, code: str, user: HubSpotUser) -> None:
        """HubSpot's page hands the rep's browser `code` for `user` allowing Atlas's scopes."""
        self.user(user)
        with self._lock:
            self._codes[code] = _Grant(user, HUBSPOT_SCOPES)

    def signed_in(self, user: HubSpotUser) -> Tokens:
        """Tokens HubSpot gave `user`, as a finished sign-in stores them."""
        self.user(user)
        with self._lock:
            answer = self._issue(_Grant(user, HUBSPOT_SCOPES))
        expires_at = self._clock().timestamp() + _TOKEN_LIFE.total_seconds()
        return Tokens(answer["access_token"], answer["refresh_token"], expires_at, HUBSPOT_SCOPES)

    def expire_access(self) -> None:
        """HubSpot refuses every access token it gave so far."""
        with self._lock:
            self._dead |= set(self._tokens)

    def refuse_refreshes(self) -> None:
        """HubSpot refuses every refresh token: the rep uninstalled Atlas."""
        self._refusing_refreshes = True

    def fail(self, object: str, status: int) -> None:
        """HubSpot answers every search of `object` with `status`."""
        self._failures[object] = status

    def recover(self, object: str) -> None:
        """HubSpot answers searches of `object` again after `fail`."""
        self._failures.pop(object, None)

    def refuse_changes(self, message: str) -> None:
        """HubSpot refuses every change with its validation error, in these words."""
        self._refusal = message

    def refuse_notes(self, message: str) -> None:
        """HubSpot refuses every new note, in these words, while taking other changes."""
        self._note_refusal = message

    def allow_changes(self) -> None:
        """Restore changes after a scripted provider refusal."""
        self._refusal = None

    def after_writes(self, object: str, **properties: str) -> None:
        """A workflow in the account sets `properties` again on each record of `object` changed."""
        self._workflows[object] = properties

    def fail_reads_after_next_contact(self) -> None:
        """Allow current reads, then fail read-back once a subsequent write has happened."""
        self._read_failure_after_count = len(
            [write for write in self.writes if _undated(write.url.path).endswith("/contacts")]
        )

    def restore_reads(self) -> None:
        """Restore normal reads after a simulated read-back failure."""
        self._read_failure_after_count = None
        self._reads_fail_after_writes = False

    def fail_reads_after_writes(self) -> None:
        """Every read after a change answers 500."""
        self._reads_fail_after_writes = True

    @property
    def writes(self) -> list[Recorded]:
        """The engine's requests that changed the CRM (or tried to), in order."""
        return [r for r in self.requests if r not in self.throttled and _is_write(r)]

    def searches(self, object: str) -> list[Json]:
        """The bodies of the engine's searches of `object`, in order."""
        path = f"/crm/v3/objects/{object}/search"
        return [
            r.body
            for r in self.requests
            if _undated(r.url.path) == path and r not in self.throttled
        ]

    @property
    def refreshes(self) -> list[Recorded]:
        return [r for r in self.requests if r.form.get("grant_type") == "refresh_token"]

    @property
    def revoked(self) -> list[str]:
        """The refresh tokens the engine signed Atlas out with, in order."""
        prefix = "/oauth/v1/refresh-tokens/"
        return [
            r.url.path.removeprefix(prefix)
            for r in self.requests
            if r.method == "DELETE" and r.url.path.startswith(prefix)
        ]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        kind = request.headers.get("content-type", "")
        form = dict(parse_qsl(content.decode())) if "form-urlencoded" in kind else {}
        body = cast(Json, json.loads(content)) if "json" in kind and content else {}
        recorded = Recorded(request.method, request.url, request.headers, self._clock(), form, body)
        self.requests.append(recorded)
        path = request.url.path
        if request.url.host != "api.hubapi.com":
            return httpx.Response(404, text="Not found")
        if path == "/oauth/v3/token":
            return self._token(form)
        if path.startswith("/oauth/v1/access-tokens/"):
            return self._token_info(path.removeprefix("/oauth/v1/access-tokens/"))
        if path.startswith("/oauth/v1/refresh-tokens/") and request.method == "DELETE":
            token = path.removeprefix("/oauth/v1/refresh-tokens/")
            with self._lock:
                gone = self._refresh_tokens.pop(token, None)
            return httpx.Response(204) if gone else _error(404, "NOT_FOUND", "No such token.")
        grant = self._granted(request.headers)
        if grant is None:
            return _error(401, "INVALID_AUTHENTICATION", "Authentication credentials not found.")
        if self._over_limits(recorded):
            self.throttled.append(recorded)
            return httpx.Response(
                429,
                json={
                    "status": "error",
                    "message": "You have reached your secondly limit.",
                    "errorType": "RATE_LIMIT",
                },
            )
        if path == "/account-info/v3/details" and request.method == "GET":
            details = {"portalId": self.account.hub_id, "timeZone": self.account.time_zone}
            return httpx.Response(200, json=details)
        return self._crm(request.method, path, request.url.params, body)

    def _crm(self, method: str, path: str, params: Any, body: Json) -> httpx.Response:
        path = _undated(path)
        parts = path.strip("/").split("/")
        if path == "/crm/v3/owners" or path == "/crm/v3/owners/":
            return httpx.Response(200, json=self._owners(params.get("email", "")))
        if parts[:3] == ["crm", "v3", "owners"] and len(parts) == 4:
            found = [owner for owner in self._owners("")["results"] if owner["id"] == parts[3]]
            if not found:
                return _error(404, "OBJECT_NOT_FOUND", f"No owner {parts[3]}.")
            return httpx.Response(200, json=found[0])
        if parts[:3] == ["crm", "v3", "objects"] and len(parts) > 3 and parts[3] not in MODIFIED:
            return _error(404, "OBJECT_NOT_FOUND", f"No such object type: {parts[3]}")
        if (
            parts[:3] == ["crm", "v3", "objects"]
            and method in ("PATCH", "POST")
            and (method == "PATCH" and len(parts) == 5 or method == "POST" and len(parts) == 4)
        ):
            return self._change(method, parts, body)
        if (self._reads_fail_after_writes and self.writes) or (
            self._read_failure_after_count is not None
            and len(
                [write for write in self.writes if _undated(write.url.path).endswith("/contacts")]
            )
            > self._read_failure_after_count
        ):
            return _error(500, "ERROR", "HubSpot failed.")
        if path == "/crm/v3/pipelines/deals":
            return httpx.Response(200, json=self.crm.pipelines())
        if parts[:3] == ["crm", "v3", "objects"] and len(parts) == 5 and method == "POST":
            object, action = parts[3], parts[4]
            if action == "search":
                if object in self._failures:
                    return _error(self._failures[object], "ERROR", "HubSpot failed.")
                status, answer = self.crm.search(object, body)
                return httpx.Response(status, json=answer)
        if parts[:3] == ["crm", "v3", "objects"] and len(parts) == 5 and method == "GET":
            asked = [p for each in params.get_list("properties") for p in each.split(",") if p]
            status, answer = self.crm.read(parts[3], parts[4], asked)
            return httpx.Response(status, json=answer)
        if parts[:3] == ["crm", "v3", "objects"] and parts[4:] == ["batch", "read"]:
            return httpx.Response(200, json=self.crm.batch_read(parts[3], body))
        if parts[:3] == ["crm", "v4", "associations"] and parts[5:] == ["batch", "read"]:
            return httpx.Response(200, json=self.crm.associations(parts[3], parts[4], body))
        return _error(404, "OBJECT_NOT_FOUND", f"No such endpoint: {method} {path}")

    def _change(self, method: str, parts: list[str], body: Json) -> httpx.Response:
        if self._refusal is not None:
            return _error(400, "VALIDATION_ERROR", self._refusal)
        object = parts[3]
        if object == "notes" and self._note_refusal is not None:
            return _error(400, "VALIDATION_ERROR", self._note_refusal)
        if method == "POST":
            status, answer = self.crm.create(object, body)
            return httpx.Response(status, json=answer)
        status, answer = self.crm.update(object, parts[4], body)
        if status == 200 and object in self._workflows:
            self.crm.change(object, parts[4], **self._workflows[object])
        return httpx.Response(status, json=answer)

    def _owners(self, email: str) -> Json:
        owners = [u for u in self._users.values() if not email or u.email == email]
        return {
            "results": [
                {
                    "id": u.owner_id,
                    "email": u.email,
                    "firstName": u.first_name,
                    "lastName": u.last_name,
                    "userId": u.user_id,
                    "archived": False,
                }
                for u in owners
            ]
        }

    def _token(self, form: dict[str, str]) -> httpx.Response:
        if (form.get("client_id"), form.get("client_secret")) != (CLIENT_ID, CLIENT_SECRET):
            return _oauth_error("BAD_CLIENT_ID", "Unknown client.")
        with self._lock:
            if form.get("grant_type") == "refresh_token":
                grant = self._refresh_tokens.get(form.get("refresh_token", ""))
                if grant is None or self._refusing_refreshes:
                    return _oauth_error("BAD_REFRESH_TOKEN", "missing or unknown refresh token")
                answer = self._issue(grant, refresh=form["refresh_token"])
                return httpx.Response(200, json=answer)
            if form.get("grant_type") != "authorization_code" or not form.get("redirect_uri"):
                return _oauth_error("BAD_REQUEST", "Missing parameters.")
            grant = self._codes.pop(form.get("code", ""), None)
            if grant is None:
                return _oauth_error("BAD_AUTH_CODE", "missing or unknown auth code")
            return httpx.Response(200, json=self._issue(grant))

    def _issue(self, grant: _Grant, *, refresh: str | None = None) -> Json:
        """New tokens for `grant` (a refresh keeps its refresh token). Called under the lock."""
        self._serial += 1
        access = f"hubspot-access-{self._serial}"
        refresh = refresh or f"hubspot-refresh-{self._serial}"
        self._tokens[access] = (grant, self._clock() + _TOKEN_LIFE)
        self._refresh_tokens[refresh] = grant
        return {
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": int(_TOKEN_LIFE.total_seconds()),
            "token_type": "bearer",
            "hub_id": self.account.hub_id,
            "user_id": grant.user.user_id,
            "scopes": list(grant.scopes),
        }

    def _token_info(self, token: str) -> httpx.Response:
        with self._lock:
            held = self._tokens.get(token)
        if held is None:
            return _error(404, "NOT_FOUND", "Token not found.")
        grant, expires = held
        return httpx.Response(
            200,
            json={
                "token": token,
                "user": grant.user.email,
                "hub_domain": self.account.domain,
                "scopes": list(grant.scopes),
                "hub_id": self.account.hub_id,
                "app_id": 1234,
                "expires_in": int((expires - self._clock()).total_seconds()),
                "user_id": grant.user.user_id,
                "token_type": "access",
            },
        )

    def _granted(self, headers: httpx.Headers) -> _Grant | None:
        token = headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            held = self._tokens.get(token)
            if held is None or token in self._dead or self._clock() >= held[1]:
                return None
            return held[0]

    def _over_limits(self, request: Recorded) -> bool:
        """Whether `request` passes HubSpot's limits: five searches a second, 110 requests in
        ten seconds, counting those answered before it."""
        answered = [r for r in self.requests[:-1] if r not in self.throttled and _is_crm(r)]
        in_ten = [r for r in answered if request.at - r.at < timedelta(seconds=10)]
        if len(in_ten) >= _REQUESTS_IN_TEN_SECONDS:
            return True
        if not request.url.path.endswith("/search"):
            return False
        searches = [r for r in in_ten if r.url.path.endswith("/search")]
        in_a_second = [r for r in searches if request.at - r.at < timedelta(seconds=1)]
        return len(in_a_second) >= _SEARCHES_A_SECOND


def _undated(path: str) -> str:
    """A dated path as its undated one (`/crm/objects/2026-09/0-3/search` is
    `/crm/v3/objects/deals/search`), so the fake answers both alike; any other path as it is."""
    dated = _DATED.match(path)
    if dated is None:
        return path
    object = _OBJECT_TYPES.get(dated.group(1), dated.group(1))
    return f"/crm/v3/objects/{object}{path[dated.end() :]}"


def _is_crm(request: Recorded) -> bool:
    return request.url.path.startswith("/crm/")


def _is_write(request: Recorded) -> bool:
    parts = _undated(request.url.path).strip("/").split("/")
    if parts[:3] != ["crm", "v3", "objects"]:
        return False
    return (request.method, len(parts)) in (("PATCH", 5), ("POST", 4))


def _error(status: int, category: str, message: str) -> httpx.Response:
    return httpx.Response(
        status, json={"status": "error", "message": message, "category": category}
    )


def _oauth_error(status: str, message: str) -> httpx.Response:
    """HubSpot's OAuth endpoints name their refusal in `status`."""
    return httpx.Response(400, json={"status": status, "message": message})
