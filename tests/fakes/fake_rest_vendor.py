"""Scripted fake of an app of the apps table reached through its own API, and of its sign-in
server, served to the engine's HTTP client in-process: any app with an `ApiRoute`, told apart by a
`RestVendor` saying where it answers and how the rep connects it (`tests/fakes/rest_vendors.py` has
Copper's and Tomba's sign-ins, and Nutshell's, Icypeas's, FullEnrich's, ZeroBounce's, Coresignal's
and Smartlead's keys).

The fake is an httpx transport, so there is no network and no port: the engine's provider for the
app is built on it (`fake.provider()`), and `fake.requests` records every request in order.

    fake = FakeRestVendor(clock, TOMBA)                      # the engine's clock
    code = fake.sign_in(consent_url, VendorUser("priya@acme.com", name="Priya Rao"))

It serves the app's committed catalogue (`atlas.integrations.api_apps.methods`): each method at
its path under the API's base, so a request reaches the method its HTTP method and path name,
literal paths before those with parameters (`/bulk/types` before `/bulk/{type}`), a whole
number where the catalogue says one goes before any words (Coresignal's `/collect/{company_id}`
before `/collect/{shorthand_name}`), and methods at one path told apart by the body fields each
always sends (Smartlead's campaign statuses).
`fake.calls` records each as an `ApiCall` (the method's id, its path parameters, its query and its
JSON body). A method answers what the test said (`fake.answer(method, answer)`, JSON or made from
the call), its entry's who-is-signed-in method answers for the user signed in, from
`vendor.account` and the credits the account has used (`fake.used`), and any other answers `{}`.
A method can fail as the test says (`fake.fail(method, status, said=)`, the app's words in its
error body), and spend credits once it runs (`fake.charge(method, credits)`). A request without a
token the app gave, or with one that has run out, is HTTP 401; one without a header the vendor
requires (Copper's `X-PW-Application`) is HTTP 400. With `fake.down` set, the app can't be reached
at all. A vendor naming a credits header (Coresignal's `x-credits-remaining`) sends, with each
answer, its allowance less the credits used.

An app the rep connects with a key (`key`) takes the keys the test gives it (`fake.give_key(key,
user)`), each carried as its entry's `ApiRoute.auth` says: a Bearer token (FullEnrich's), the
whole `Authorization` header (Icypeas's), an `apikey` header (Coresignal's), HTTP Basic with the
user's login email as its user name (Nutshell's), or the `api_key` query parameter (Smartlead's,
ZeroBounce's), or that field of the JSON body for a method taking it there (ZeroBounce's batch
check), which `fake.calls` leaves out of each call's query and body. Any other is refused with the
vendor's words for a refused key (`key_refused`), as is a key the test takes back
(`fake.take_back(key)`): HTTP 401, or the status the vendor answers such a key with
(`key_refused_status`: ZeroBounce's 200 and -1 credits).

It signs in one of two ways, as the vendor does. Through the app Esoteria registers with it
(`esoterias_app`, Copper's): the consent page takes only that client, its return address and the
vendor's scopes, and no PKCE; the code is exchanged with the client's secret, for a token that
never runs out and no refresh token. Or registering itself (`registers_itself`, Tomba's): its
authorization server's metadata names the authorize, token, registration and revocation
endpoints; a client registers itself (`fake.registrations`) with its return address, asking no
secret; the consent page takes only a registered client, its return address, a PKCE S256
challenge and no `resource` (an API's server names none); the code is good once with the matching
verifier; an access token lasts the vendor's `token_life` on the fake clock and each refresh token
works once (`fake.refreshes`); revoking a token kills it. `fake.expire_access(email)` makes the
app refuse the user's access tokens so far.
"""

import base64
import binascii
import hashlib
import itertools
import json
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal, cast
from urllib.parse import parse_qsl, urlsplit

import httpx

from atlas.apps import ApiRoute, app_named
from atlas.integrations import api_apps, api_keys, api_sign_ins
from atlas.integrations.api_catalogue import Method
from atlas.integrations.providers import Provider
from tests.fakes.fake_mcp_vendor import Recorded, VendorUser

type Json = dict[str, Any]
# What the app answers: an object, or a list (Copper's searches answer bare lists of records,
# Coresignal's of ids).
type Answer = Json | list[Json] | list[int]
# The query parameter a key travels as, for an app whose entry says so (Smartlead's).
QUERY_KEY = "api_key"


@dataclass(frozen=True)
class RestVendor:
    """Where one app's API and sign-in server answer, and how."""

    # The app's id in the apps table.
    app: str
    signs_in: Literal["esoterias_app", "registers_itself", "key"]
    # The method saying who is signed in (for a key, the read testing it), and its answer for a
    # user given the credits used.
    account_method: str
    account: Callable[[VendorUser, float], Answer]
    # The consent page and the token endpoint, whole addresses, for an app the rep signs in to.
    authorize_url: str = ""
    token_url: str = ""
    scopes: tuple[str, ...] = ()
    # Esoteria's registered client there, for an app signing in through it.
    client_id: str = ""
    client_secret: str = ""
    # The authorization server's issuer, and its registration and revocation endpoints, for an
    # app the profile registers itself with.
    issuer: str = ""
    register_url: str = ""
    revoke_url: str = ""
    # How long an access token lasts; None for one that never runs out (Copper's).
    token_life: timedelta | None = None
    # Headers every API request must carry.
    required_headers: Mapping[str, str] = field(default_factory=dict[str, str])
    # What the app answers a key it doesn't take, and with which HTTP status.
    key_refused: Json = field(default_factory=lambda: {"errors": {"message": "Invalid key."}})
    key_refused_status: int = 401
    # The answer header saying the credits left, and the account's allowance it counts down from.
    credits_header: str | None = None
    allowance: float = 0.0


@dataclass(frozen=True)
class ApiCall:
    """One request the app's API took, as the method it reached."""

    method: str
    path: dict[str, str]
    query: dict[str, str]
    body: Json


@dataclass(frozen=True)
class _Route:
    method: str
    http_method: str
    pattern: re.Pattern[str]
    # The same path with each parameter its catalogue says is a whole number taking digits alone
    # (Coresignal's `company_id`, beside its `shorthand_name` at the same place): tried first.
    strictly: re.Pattern[str]
    # How many path parameters it has, and how many of them take any words: literal paths are
    # tried first, then those whose parameters are whole numbers.
    parameters: int
    words: int
    # The body fields its method always sends, which tell it from another at the same path
    # (Smartlead's campaign statuses).
    sends: Mapping[str, object]


@dataclass(frozen=True)
class _Code:
    user: VendorUser
    client_id: str
    redirect_uri: str
    challenge: str
    scopes: tuple[str, ...]


@dataclass(frozen=True)
class _Grant:
    user: VendorUser
    client_id: str
    scopes: tuple[str, ...]
    sign_in: int


@dataclass(frozen=True)
class _Access:
    grant: _Grant
    expires_at: datetime | None


@dataclass(frozen=True)
class _Failure:
    status: int
    said: str


class FakeRestVendor(httpx.AsyncBaseTransport):
    """One app's API and its sign-in server."""

    def __init__(self, clock: Callable[[], datetime], vendor: RestVendor) -> None:
        self.vendor = vendor
        self.requests: list[Recorded] = []
        self.calls: list[ApiCall] = []
        self.down = False
        # The credits the account has used in its usage window.
        self.used = 0.0
        self._clock = clock
        app = app_named(vendor.app)
        assert app is not None and isinstance(app.route, ApiRoute)
        self._app = app
        self._base = app.route.base
        routes = [
            _route(method, method.url.removeprefix(self._base))
            for method in api_apps.methods(app).values()
        ]
        self._routes = sorted(routes, key=lambda route: (route.parameters, route.words))
        self._answers: dict[str, Answer | Callable[[ApiCall], Answer]] = {}
        self._failures: dict[str, _Failure] = {}
        self._charges: dict[str, float] = {}
        self._clients: dict[str, tuple[str, ...]] = {}
        self._codes: dict[str, _Code] = {}
        self._tokens: dict[str, _Access] = {}
        self._refresh_tokens: dict[str, _Grant] = {}
        self._dead: set[str] = set()
        # Each key the app takes, by the user it is.
        self._keys: dict[str, VendorUser] = {}
        self._ids = itertools.count(1)
        self._sign_ins = itertools.count(1)
        self._lock = threading.Lock()

    def provider(self) -> Provider:
        """The engine's provider for the app, on this transport, with Esoteria's client where the
        app signs in through it."""
        if self.vendor.signs_in == "key":
            return Provider(api_keys.key_app(self._app), httpx.AsyncClient(transport=self))
        oauth = api_sign_ins.oauth_app(self._app, self.vendor.client_id, self.vendor.client_secret)
        return Provider(oauth, httpx.AsyncClient(transport=self))

    def give_key(self, key: str, user: VendorUser) -> None:
        """The app takes `key` as `user`'s, with their email as its login where it asks one."""
        self._keys[key] = user

    def take_back(self, key: str) -> None:
        """The app no longer takes `key`, as when the rep deletes it there."""
        self._keys.pop(key, None)

    def sign_in(self, consent_url: str, user: VendorUser) -> str:
        """`user` presses Allow on the page `consent_url` opens: the code the app sends the rep's
        browser back with. Fails the test when the app's page wouldn't take the link."""
        parts = urlsplit(consent_url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == self.vendor.authorize_url
        query = dict(parse_qsl(parts.query))
        client_id, redirect_uri = query["client_id"], query["redirect_uri"]
        assert query["response_type"] == "code"
        assert query.get("state"), "a consent link with no state"
        if self.vendor.signs_in == "esoterias_app":
            assert client_id == self.vendor.client_id, "not Esoteria's client"
            assert "code_challenge" not in query
            challenge = ""
        else:
            assert redirect_uri in self._clients.get(client_id, ()), "an unknown return address"
            assert query["code_challenge_method"] == "S256"
            assert "resource" not in query, "an API's sign-in names no resource"
            challenge = query["code_challenge"]
        scopes = tuple(query.get("scope", "").split())
        assert scopes == self.vendor.scopes
        code = f"{self.vendor.app}-code-{next(self._ids)}"
        with self._lock:
            self._codes[code] = _Code(user, client_id, redirect_uri, challenge, scopes)
        return code

    def answer(self, method: str, answer: Answer | Callable[[ApiCall], Answer]) -> None:
        """The app answers each call of `method` with `answer`, or what it makes of the call."""
        self._answers[method] = answer

    def fail(self, method: str, status: int, *, said: str = "") -> None:
        """The app answers each call of `method` with HTTP `status`, saying `said`."""
        self._failures[method] = _Failure(status, said)

    def charge(self, method: str, credits: float) -> None:
        """Each call of `method` that runs uses `credits` of the account's."""
        self._charges[method] = credits

    def expire_access(self, email: str) -> None:
        """The app refuses every access token it gave `email` so far."""
        with self._lock:
            self._dead |= {t for t, a in self._tokens.items() if a.grant.user.email == email}

    def called(self, method: str) -> list[ApiCall]:
        """Each call of `method` the app took, in order."""
        return [call for call in self.calls if call.method == method]

    def signed_in_as(self, recorded: Recorded) -> str | None:
        """Whose live access token a request the app took carried, by email; None for none."""
        token = recorded.headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            access = self._tokens.get(token)
        return access.grant.user.email if access else None

    @property
    def registrations(self) -> list[Recorded]:
        return [r for r in self.requests if self._is(r, self.vendor.register_url)]

    @property
    def token_requests(self) -> list[Recorded]:
        return [r for r in self.requests if self._is(r, self.vendor.token_url)]

    @property
    def refreshes(self) -> list[Recorded]:
        return [r for r in self.token_requests if r.form.get("grant_type") == "refresh_token"]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        kind = request.headers.get("content-type", "")
        form = dict(parse_qsl(content.decode())) if "form-urlencoded" in kind else {}
        body: Json = json.loads(content) if "json" in kind and content else {}
        self.requests.append(Recorded(request.method, request.url, request.headers, form, body))
        if self.down:
            raise httpx.ConnectError(f"The pretend {self.vendor.app} can't be reached.")
        where = f"{request.url.scheme}://{request.url.host}{request.url.path}"
        # Tomba's sign-in endpoints are under its API's base.
        signing_in = (self.vendor.token_url, self.vendor.register_url, self.vendor.revoke_url)
        if where.startswith(self._base + "/") and where not in signing_in:
            return self._api(request, where.removeprefix(self._base), body)
        return self._sign_in_server(request.method, where, form, body)

    def _sign_in_server(
        self, method: str, where: str, form: dict[str, str], body: Json
    ) -> httpx.Response:
        if self.vendor.signs_in == "registers_itself":
            metadata = f"{self.vendor.issuer}/.well-known/oauth-authorization-server"
            if method == "GET" and where == metadata:
                return httpx.Response(200, json=self._metadata())
            if method == "POST" and where == self.vendor.register_url:
                return self._register(body)
            if method == "POST" and where == self.vendor.revoke_url:
                with self._lock:
                    self._dead.add(form.get("token", ""))
                return httpx.Response(200, json={})
        if method == "POST" and where == self.vendor.token_url:
            return self._token(form)
        return httpx.Response(404, json={"error": "not_found"})

    def _metadata(self) -> Json:
        return {
            "issuer": self.vendor.issuer,
            "authorization_endpoint": self.vendor.authorize_url,
            "token_endpoint": self.vendor.token_url,
            "registration_endpoint": self.vendor.register_url,
            "revocation_endpoint": self.vendor.revoke_url,
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "scopes_supported": [*self.vendor.scopes, "account"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["client_secret_post", "none"],
            "client_id_metadata_document_supported": True,
        }

    def _register(self, body: Json) -> httpx.Response:
        given: list[object] = body.get("redirect_uris") or []
        if not given or body.get("token_endpoint_auth_method") != "none":
            return httpx.Response(400, json={"error": "invalid_client_metadata"})
        client_id = f"{self.vendor.app}-client-{next(self._ids)}"
        with self._lock:
            self._clients[client_id] = tuple(str(uri) for uri in given)
        return httpx.Response(201, json={"client_id": client_id, "redirect_uris": given})

    def _token(self, form: dict[str, str]) -> httpx.Response:
        if self.vendor.signs_in == "esoterias_app" and (
            form.get("client_id"),
            form.get("client_secret"),
        ) != (self.vendor.client_id, self.vendor.client_secret):
            return _refused("invalid_client", 401)
        if (
            self.vendor.signs_in == "registers_itself"
            and form.get("client_id") not in self._clients
        ):
            return _refused("invalid_client", 401)
        if form.get("grant_type") == "refresh_token":
            return self._refresh(form)
        with self._lock:
            code = self._codes.pop(form.get("code", ""), None)
        if (
            form.get("grant_type") != "authorization_code"
            or code is None
            or code.client_id != form["client_id"]
            or code.redirect_uri != form.get("redirect_uri")
            or (code.challenge and _challenge(form.get("code_verifier", "")) != code.challenge)
        ):
            return _refused("invalid_grant")
        grant = _Grant(code.user, code.client_id, code.scopes, next(self._sign_ins))
        with self._lock:
            return httpx.Response(200, json=self._issue(grant))

    def _refresh(self, form: dict[str, str]) -> httpx.Response:
        with self._lock:
            grant = self._refresh_tokens.pop(form.get("refresh_token", ""), None)
            if grant is None or grant.client_id != form["client_id"]:
                return _refused("invalid_grant")
            return httpx.Response(200, json=self._issue(grant))

    def _issue(self, grant: _Grant) -> Json:
        """New tokens for `grant`. Called under the lock."""
        serial = next(self._ids)
        access = f"{self.vendor.app}-access-{serial}"
        life = self.vendor.token_life
        self._tokens[access] = _Access(grant, self._clock() + life if life else None)
        issued: Json = {
            "access_token": access,
            "token_type": "Bearer",
            "scope": " ".join(grant.scopes),
        }
        if life is not None:
            refresh = f"{self.vendor.app}-refresh-{serial}"
            self._refresh_tokens[refresh] = grant
            issued |= {"refresh_token": refresh, "expires_in": int(life.total_seconds())}
        return issued

    def _api(self, request: httpx.Request, path: str, body: Json) -> httpx.Response:
        keyed = self.vendor.signs_in == "key"
        user = self._keyed(request, body) if keyed else self._signed_in(request)
        if user is None and keyed:
            return httpx.Response(self.vendor.key_refused_status, json=self.vendor.key_refused)
        if user is None:
            return httpx.Response(401, json={"errors": {"message": "Invalid token."}})
        for name, value in self.vendor.required_headers.items():
            if request.headers.get(name) != value:
                return httpx.Response(400, json={"message": f"Missing {name} header."})
        query = {k: v for k, v in request.url.params.items() if k != QUERY_KEY}
        call = self._call(request.method, path, query, _without_key(body))
        if call is None:
            return httpx.Response(404, json={"message": "No such route."})
        self.calls.append(call)
        failure = self._failures.get(call.method)
        if failure is not None:
            said: Json = {"errors": {"message": failure.said}} if failure.said else {}
            return httpx.Response(failure.status, json=said)
        with self._lock:
            self.used += self._charges.get(call.method, 0.0)
        headers = self._credits_left()
        if call.method == self.vendor.account_method and not (
            call.method in self._answers and call.body.get("id")
        ):
            answer = self.vendor.account(user, self.used)
            return httpx.Response(200, json=answer, headers=headers)
        given = self._answers.get(call.method, {})
        return httpx.Response(200, json=given(call) if callable(given) else given, headers=headers)

    def _signed_in(self, request: httpx.Request) -> VendorUser | None:
        """Whose live access token the request carries; None for none."""
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            access = self._tokens.get(token)
            dead = token in self._dead
        expired = access is not None and access.expires_at and self._clock() >= access.expires_at
        return None if access is None or dead or expired else access.grant.user

    def _keyed(self, request: httpx.Request, body: Json) -> VendorUser | None:
        """Whose key the request carries, as the app's entry says a key travels (in the query or,
        for a method taking it there, the JSON body, for `api_key`); None for a key it doesn't
        take, or Basic auth naming another login."""
        auth = cast(ApiRoute, self._app.route).auth
        if auth == "api_key":
            return self._keys.get(request.url.params.get(QUERY_KEY) or _key_in(body))
        if auth == "apikey":
            return self._keys.get(request.headers.get("apikey", ""))
        if auth == "authorization":
            return self._keys.get(request.headers.get("authorization", ""))
        if auth == "bearer":
            return self._keys.get(request.headers.get("authorization", "").removeprefix("Bearer "))
        try:
            given = base64.b64decode(
                request.headers.get("authorization", "").removeprefix("Basic ")
            )
        except binascii.Error:
            return None
        login, _, key = given.decode().partition(":")
        user = self._keys.get(key)
        return user if user is not None and user.email == login.strip().lower() else None

    def _credits_left(self) -> dict[str, str]:
        header = self.vendor.credits_header
        return {header: f"{self.vendor.allowance - self.used:g}"} if header else {}

    def _call(
        self, http_method: str, path: str, query: dict[str, str], body: Json
    ) -> ApiCall | None:
        for strictly in (True, False):
            for route in self._routes:
                matched = (route.strictly if strictly else route.pattern).fullmatch(path)
                sent = all(body.get(name) == value for name, value in route.sends.items())
                if route.http_method == http_method and matched and sent:
                    return ApiCall(route.method, matched.groupdict(), query, body)
        return None

    def _is(self, recorded: Recorded, url: str) -> bool:
        where = f"{recorded.url.scheme}://{recorded.url.host}{recorded.url.path}"
        return bool(url) and where == url


def _route(method: Method, path: str) -> _Route:
    """Where a method of the catalogue answers: its path, each parameter one segment."""
    parts = re.split(r"(\{[A-Za-z0-9_]+\})", path)
    named = [part[1:-1] for part in parts if part.startswith("{")]
    numbers = {name for name in named if method.parameters[name].get("type") == "integer"}

    def pattern(strictly: bool) -> re.Pattern[str]:
        def segment(part: str) -> str:
            if not part.startswith("{"):
                return re.escape(part)
            takes = r"\d+" if strictly and part[1:-1] in numbers else "[^/]+"
            return f"(?P<{part[1:-1]}>{takes})"

        return re.compile("".join(segment(part) for part in parts))

    words = len(named) - len(numbers)
    return _Route(
        method.id,
        method.http_method,
        pattern(False),
        pattern(True),
        len(named),
        words,
        method.sends,
    )


def _key_in(body: Json) -> str:
    """The key a request's JSON body carries (ZeroBounce's batch check's); empty for none."""
    given = cast(object, body)
    if not isinstance(given, dict):
        return ""
    return str(cast(Json, given).get(QUERY_KEY, ""))


def _without_key(body: Json) -> Json:
    """A request's JSON body as its call records it: without a key it carries (a body that is one
    list, Nutshell's JSON Patch, as it is)."""
    if not isinstance(cast(object, body), dict):
        return body
    return {name: value for name, value in body.items() if name != QUERY_KEY}


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _refused(error: str, status: int = 400) -> httpx.Response:
    return httpx.Response(status, json={"error": error, "error_description": error})
