"""Scripted fake of Pipedrive's sign-in and API, served to the engine's HTTP client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Pipedrive provider
is built on it (`fake.provider()`), and `fake.requests` records every request in order, with the
fake clock's time it came at.

    fake = FakePipedrive(clock)                                # the engine's clock
    maya = PipedriveUser(9101, "maya@northwind.io", "Maya Chen")
    fake.accept_code("code-1", maya)                           # Pipedrive's page's code

One company account (`fake.company`: its id, name and company domain, whose API is at
`fake.api_domain`) with its users (`fake.user(...)`; `accept_code` and `signed_in` add theirs).
Sign-in is OAuth at oauth.pipedrive.com: `POST /oauth/token` takes the client's id and secret by
HTTP Basic and answers hour-long access tokens with the company's `api_domain`; each refresh
answers a new refresh token and the one it used stops working (`fake.refreshes`). A code it wasn't
given, or given twice, is refused (`invalid_grant`), and so is any refresh after
`fake.refuse_refreshes()`. `POST /oauth/revoke` signs Atlas out (`fake.revoked`).
`GET /api/v1/users/me` on the company's domain says whose a token is. A user's personal API token
(`fake.api_token(user)`) goes in an `x-api-token` header, never as a Bearer, and is asked whose it
is at `api.pipedrive.com` too.

Any other request is the company's API, answered over `fake.crm` (`tests/fakes/pipedrive_crm.py`):
v2 lists of organizations, persons, deals (archived ones only in `/api/v2/deals/archived`) and
activities, the pipeline's stages, v1 notes and v1 recents, and v2's persons and organizations
searches. An access
token that ran out, or any after `fake.expire_access()`, is 401, and one on another company's
domain is 404. Pipedrive's burst limit is kept on the fake clock: more than 20 requests in two
seconds is 429 (`fake.throttled`).
`fake.fail(object, status)` answers every list of `object` with `status`; `fake.lists(object)` are
the queries the engine listed it with, `fake.searches` those it searched persons with, and
`fake.organization_searches` those it searched organizations with.

A change the rep approved: `PATCH /api/v2/<object>/<id>` updates a deal or person (a stage must be
one of the pipeline's) and `POST /api/v1/notes` makes a note as the token's user; `GET
/api/v1/users/<id>` names a user. `fake.writes` are those changing requests, in order, and
`fake.refuse_changes(message)` refuses every one with Pipedrive's error in those words (a 400, or
the `status` given).
"""

import base64
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast
from urllib.parse import parse_qsl

import httpx

from atlas.integrations.pipedrive import PIPEDRIVE_SCOPES, pipedrive_app
from atlas.integrations.providers import Provider
from atlas.integrations.tokens import Tokens
from tests.fakes.pipedrive_crm import PipedriveCrm

type Json = dict[str, Any]

CLIENT_ID = "pipedrive-client-id"
CLIENT_SECRET = "pipedrive-client-secret"
_TOKEN_LIFE = timedelta(seconds=3599)
# Pipedrive's burst limit on its smallest plan: requests a token may make in two seconds.
_BURST = 20
_BURST_SECONDS = 2
_V2_LISTS = frozenset({"organizations", "persons", "deals", "activities"})
_BASIC = "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()


@dataclass(frozen=True)
class PipedriveCompany:
    id: int
    name: str
    # Its company domain: its API is at https://<domain>.pipedrive.com.
    domain: str


NORTHWIND = PipedriveCompany(7701, "Northwind", "northwind")


@dataclass(frozen=True)
class PipedriveUser:
    """One user of the company's account; records are owned by user id."""

    id: int
    email: str
    name: str = ""


@dataclass(frozen=True)
class Recorded:
    method: str
    url: httpx.URL
    headers: httpx.Headers
    at: datetime
    form: dict[str, str] = field(default_factory=dict[str, str])
    body: Json = field(default_factory=dict[str, Any])


class FakePipedrive(httpx.AsyncBaseTransport):
    """Pipedrive's OAuth, who signed in, and the API over one company's account."""

    def __init__(
        self, clock: Callable[[], datetime], company: PipedriveCompany = NORTHWIND
    ) -> None:
        self.company = company
        self.crm = PipedriveCrm(clock)
        self.requests: list[Recorded] = []
        # The requests answered 429 for passing Pipedrive's burst limit.
        self.throttled: list[Recorded] = []
        self._failures: dict[str, int] = {}
        self._refusal: tuple[str, int] | None = None
        self._clock = clock
        self._users: dict[int, PipedriveUser] = {}
        self._codes: dict[str, PipedriveUser] = {}
        self._tokens: dict[str, tuple[PipedriveUser, datetime]] = {}
        self._refresh_tokens: dict[str, PipedriveUser] = {}
        self._api_tokens: dict[str, PipedriveUser] = {}
        self._dead: set[str] = set()
        self._refusing_refreshes = False
        self._serial = 0
        self._lock = threading.Lock()

    @property
    def api_domain(self) -> str:
        return f"https://{self.company.domain}.pipedrive.com"

    def provider(self) -> Provider:
        """The engine's Pipedrive provider: the fake's OAuth client, on this transport."""
        return Provider(pipedrive_app(CLIENT_ID, CLIENT_SECRET), httpx.AsyncClient(transport=self))

    def user(self, *users: PipedriveUser) -> None:
        """The company's account has these users."""
        for user in users:
            self._users[user.id] = user

    def accept_code(self, code: str, user: PipedriveUser) -> None:
        """Pipedrive's page hands the rep's browser `code` for `user` allowing Atlas's app."""
        self.user(user)
        with self._lock:
            self._codes[code] = user

    def signed_in(self, user: PipedriveUser) -> Tokens:
        """Tokens Pipedrive gave `user`, as a finished sign-in stores them."""
        self.user(user)
        with self._lock:
            answer = self._issue(user)
        expires_at = self._clock().timestamp() + _TOKEN_LIFE.total_seconds()
        return Tokens(
            answer["access_token"],
            answer["refresh_token"],
            expires_at,
            PIPEDRIVE_SCOPES,
            self.api_domain,
        )

    def api_token(self, user: PipedriveUser) -> str:
        """The personal API token `user` copies from Pipedrive's settings."""
        self.user(user)
        with self._lock:
            self._serial += 1
            token = f"{self._serial:040x}"
            self._api_tokens[token] = user
            return token

    def expire_access(self) -> None:
        """Pipedrive refuses every access token it gave so far."""
        with self._lock:
            self._dead |= set(self._tokens)

    def refuse_refreshes(self) -> None:
        """Pipedrive refuses every refresh token: the rep uninstalled Atlas."""
        self._refusing_refreshes = True

    def fail(self, object: str, status: int) -> None:
        """Pipedrive answers every list of `object` with `status`."""
        self._failures[object] = status

    def refuse_changes(self, message: str, status: int = 400) -> None:
        """Pipedrive refuses every change with its error, in these words."""
        self._refusal = (message, status)

    @property
    def writes(self) -> list[Recorded]:
        """The engine's requests that changed the account (or tried to), in order."""
        return [
            r
            for r in self.requests
            if r not in self.throttled and r.method in ("PATCH", "POST")
            and r.url.host != "oauth.pipedrive.com"
        ]  # fmt: skip

    def lists(self, object: str) -> list[dict[str, str]]:
        """The queries the engine listed `object` with, in order (notes', recents' and archived
        deals' too)."""
        paths = {f"/api/v2/{object}", f"/api/v2/{object}/archived", f"/api/v1/{object}"}
        return [
            dict(r.url.params)
            for r in self.requests
            if r not in self.throttled
            and (
                r.url.path in paths
                or (r.url.path == "/api/v1/recents" and r.url.params.get("items") == object[:-1])
            )
        ]

    @property
    def searches(self) -> list[dict[str, str]]:
        """The queries the engine searched persons with, in order."""
        return [
            dict(r.url.params)
            for r in self.requests
            if r not in self.throttled and r.url.path == "/api/v2/persons/search"
        ]

    @property
    def organization_searches(self) -> list[dict[str, str]]:
        """The queries the engine searched organizations with, in order."""
        return [
            dict(r.url.params)
            for r in self.requests
            if r not in self.throttled and r.url.path == "/api/v2/organizations/search"
        ]

    @property
    def refreshes(self) -> list[Recorded]:
        return [r for r in self.requests if r.form.get("grant_type") == "refresh_token"]

    @property
    def revoked(self) -> list[str]:
        """The refresh tokens the engine signed Atlas out with, in order."""
        return [r.form.get("token", "") for r in self.requests if r.url.path == "/oauth/revoke"]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        kind = request.headers.get("content-type", "")
        form = dict(parse_qsl(content.decode())) if "form-urlencoded" in kind else {}
        body = cast(Json, json.loads(content)) if "json" in kind and content else {}
        recorded = Recorded(request.method, request.url, request.headers, self._clock(), form, body)
        self.requests.append(recorded)
        host, path = request.url.host, request.url.path
        if host == "oauth.pipedrive.com":
            if request.headers.get("authorization") != _BASIC:
                return _oauth_error(401, "invalid_client", "Unknown client.")
            if path == "/oauth/token" and request.method == "POST":
                return self._token(form)
            if path == "/oauth/revoke" and request.method == "POST":
                with self._lock:
                    self._refresh_tokens.pop(form.get("token", ""), None)
                return httpx.Response(200)
            return httpx.Response(404, text="Not found")
        anywhere = host == "api.pipedrive.com" and path == "/api/v1/users/me"
        if host != f"{self.company.domain}.pipedrive.com" and not anywhere:
            return httpx.Response(404, text="Not found")
        user = self._granted(request.headers)
        if user is None:
            return _error(401, "unauthorized access")
        if self._over_the_burst(recorded):
            self.throttled.append(recorded)
            headers = {"x-ratelimit-limit": str(_BURST), "x-ratelimit-reset": str(_BURST_SECONDS)}
            return httpx.Response(
                429,
                headers=headers,
                json={"success": False, "error": "Request over limit", "errorCode": 429},
            )
        if path == "/api/v1/users/me":
            return httpx.Response(200, json={"success": True, "data": self._me(user)})
        if path.startswith("/api/v1/users/"):
            found = self._users.get(int(path.rsplit("/", 1)[1] or 0))
            if found is None:
                return _error(404, "User not found")
            data = {"id": found.id, "name": found.name, "email": found.email}
            return httpx.Response(200, json={"success": True, "data": data})
        if request.method in ("PATCH", "POST"):
            return self._change(request.method, path, body, user)
        return self._api(request.method, path, dict(request.url.params))

    def _change(self, method: str, path: str, body: Json, user: PipedriveUser) -> httpx.Response:
        if self._refusal is not None:
            return _error(self._refusal[1], self._refusal[0])
        if method == "POST" and path == "/api/v2/persons":
            return _answered(self.crm.create_person(body, user=user.id))
        if method == "POST" and path == "/api/v1/notes":
            return _answered(self.crm.add_note(body, user=user.id))
        parts = path.strip("/").split("/")
        if method == "PATCH" and parts[:2] == ["api", "v2"] and len(parts) == 4:
            return _answered(self.crm.update(parts[2], int(parts[3]), body))
        return _error(404, f"No such endpoint: {method} {path}")

    def _api(self, method: str, path: str, params: dict[str, str]) -> httpx.Response:
        parts = path.strip("/").split("/")
        object = parts[2] if len(parts) == 3 or path == "/api/v2/deals/archived" else ""
        if method != "GET":
            return _error(405, f"The pretend Pipedrive doesn't {method} {path}")
        if path == "/api/v2/stages":
            return httpx.Response(200, json=self.crm.stages())
        if path == "/api/v2/persons/search":
            return _answered(self.crm.search_persons(params))
        if path == "/api/v2/organizations/search":
            return _answered(self.crm.search_organizations(params))
        listed = f"{params.get('items', '')}s" if object == "recents" else object
        failure = self._failures.get(listed)
        if failure is not None:
            return _error(failure, "Pipedrive failed.")
        if path == "/api/v2/deals/archived":
            return _answered(self.crm.list_v2("deals", params, archived=True))
        if parts[:2] == ["api", "v2"] and object in _V2_LISTS:
            return _answered(self.crm.list_v2(object, params))
        if path == "/api/v1/notes":
            return _answered(self.crm.notes(params))
        if path == "/api/v1/recents":
            return httpx.Response(200, json=self.crm.recents(params))
        return _error(404, f"No such endpoint: {method} {path}")

    def _over_the_burst(self, request: Recorded) -> bool:
        """Whether `request` passes Pipedrive's burst limit, counting the API requests answered
        before it."""
        answered = [
            r
            for r in self.requests[:-1]
            if r not in self.throttled and r.url.host != "oauth.pipedrive.com"
        ]
        window = timedelta(seconds=_BURST_SECONDS)
        return len([r for r in answered if request.at - r.at < window]) >= _BURST

    def _me(self, user: PipedriveUser) -> Json:
        return {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "company_id": self.company.id,
            "company_name": self.company.name,
            "company_domain": self.company.domain,
            "active_flag": True,
        }

    def _token(self, form: dict[str, str]) -> httpx.Response:
        with self._lock:
            if form.get("grant_type") == "refresh_token":
                user = self._refresh_tokens.pop(form.get("refresh_token", ""), None)
                if user is None or self._refusing_refreshes:
                    return _oauth_error(400, "invalid_grant", "Invalid refresh token")
                return httpx.Response(200, json=self._issue(user))
            if form.get("grant_type") != "authorization_code" or not form.get("redirect_uri"):
                return _oauth_error(400, "invalid_request", "Missing parameters.")
            user = self._codes.pop(form.get("code", ""), None)
            if user is None:
                return _oauth_error(400, "invalid_grant", "Invalid authorization code")
            return httpx.Response(200, json=self._issue(user))

    def _issue(self, user: PipedriveUser) -> Json:
        """New tokens for `user`, a new refresh token among them. Called under the lock."""
        self._serial += 1
        access = f"pipedrive-access-{self._serial}"
        refresh = f"pipedrive-refresh-{self._serial}"
        self._tokens[access] = (user, self._clock() + _TOKEN_LIFE)
        self._refresh_tokens[refresh] = user
        return {
            "access_token": access,
            "token_type": "Bearer",
            "refresh_token": refresh,
            "scope": ",".join(PIPEDRIVE_SCOPES),
            "expires_in": int(_TOKEN_LIFE.total_seconds()),
            "api_domain": self.api_domain,
        }

    def _granted(self, headers: httpx.Headers) -> PipedriveUser | None:
        if "x-api-token" in headers:
            return self._api_tokens.get(headers["x-api-token"])
        token = headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            held = self._tokens.get(token)
            if held is None or token in self._dead or self._clock() >= held[1]:
                return None
            return held[0]


def _answered(answered: tuple[int, Json]) -> httpx.Response:
    status, answer = answered
    return httpx.Response(status, json=answer)


def _error(status: int, message: str) -> httpx.Response:
    return httpx.Response(
        status, json={"success": False, "error": message, "errorCode": status, "data": None}
    )


def _oauth_error(status: int, error: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"success": False, "message": message, "error": error})
