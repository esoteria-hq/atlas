"""Scripted fake of one app's MCP server and its sign-in server, served to the engine's HTTP client
in-process: any app of the apps table reached through its MCP server, told apart by an `McpVendor`
saying where it answers and how (`tests/fakes/mcp_vendors.py` has one per app). An app the rep
connects with a key (SignalHire's) takes the keys the test gives (`fake.give_key(key, user)`) as
its bearer, until it takes one back (`fake.take_back(key)`), and has no sign-in server.

The fake is an httpx transport, so there is no network and no port: the engine's provider for the
app is built on it (`fake.provider()`), and `fake.requests` records every request in order.

    fake = FakeMcpVendor(clock, HUNTER)                         # the engine's clock
    priya = VendorUser("priya@acme.com", name="Priya Rao", team="1001")
    code = fake.sign_in(consent_url, priya)                     # Allow on the app's page

It answers as an MCP server does (the 2025-06-18 authorization spec): the server's
protected-resource metadata, served at its address's path, at its host's root or both as the vendor
serves it, names its resource and its authorization server, whose metadata (at its well-known
address, the issuer's path after the name, RFC 8414) names the authorize, token and registration
endpoints (no registration where the vendor registers no clients, as Affinity's), and a revocation
endpoint where the vendor has one, each on the issuer's host or on another of the vendor's, and
whether it reads a client's description (a client ID metadata document) from the address that is
the client's id; it names its issuer as the vendor does, which may not be the server it is
served from (Prospeo's). A client registers itself (`fake.registrations`) with its return address,
asking no secret, or, where the vendor reads descriptions, is known by its description's https
address: the app's page reads it there (`fake.read_descriptions_with(fetch)` says how, and
`fake.descriptions_read` records each) and takes it only when it names that address as its id, a
name, a public client and the return address asked. A vendor that gives secrets (Day.ai) answers
a registration with a secret, and its token endpoint then refuses that client without it. A vendor
that registers no clients but knows Esoteria's from its developer console (Asana's) takes that
client at whatever return address it comes back to, and its token endpoint asks its secret. The
app's page accepts only a client so registered or described, its return address,
a PKCE S256 challenge and the vendor's resource, and the code it gives is good once, for that
client and return address, with the matching verifier. An access token lasts the vendor's
`token_life` (`TOKEN_LIFE` unless it says otherwise) on the fake clock; a refresh answers new
tokens, and each refresh token works once (`fake.refreshes`); a vendor that gives no refresh token
(Anymail Finder) answers only an access token. Revoking a token kills it.

The MCP server (`POST` at its address, its host's root when it has no path, Streamable HTTP,
JSON-RPC 2.0) takes `initialize`
(answering an `Mcp-Session-Id`), `notifications/initialized`, `tools/list` (`list_page_size`
tools a page when set, each page's `nextCursor` naming the next) and `tools/call`. Its
tools are the vendor's tool saying who is signed in, which answers for the user who signed in, and
those the test adds (`fake.add_tool(name, answer)`, with a description, an input schema and
annotations if it likes; `answer` is JSON, words the server sends as they are (Attio's TOON), or
made from the call's arguments). Each answers as a text block of JSON or those words, or fails as
the test said (`fake.fail(tool, words)`, `isError`), or is limited
(`fake.limit(tool, retry_after=)`, HTTP 429), or fails on the server's side after running
(`fake.fail_on_its_side(tool)`, HTTP 500), or is cut off after running (`fake.cut_off(tool)`), or
waits at a `Hold` until the test releases it (`fake.hold(tool)`). The account has `fake.credits`
left, which the tool saying who is signed in reports and each call of a tool the test charges for
(`fake.charge(tool, credits)`) spends, once it runs.
`fake.tool_calls` records each call. A request without a token the app gave or a key it takes, or
with a token that has run out, is HTTP 401, a key it doesn't take said so in its words.
`fake.expire_access(email)` makes the app refuse the user's access tokens so far;
`fake.refuse_refreshes(email)` answers `invalid_grant` to refreshing them. With `fake.down` set,
the app can't be reached at all.
"""

import base64
import hashlib
import itertools
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx

from atlas.apps import app_named, connects_with_key
from atlas.integrations.api_keys import key_app
from atlas.integrations.mcp_apps import oauth_app
from atlas.integrations.providers import Provider
from tests.fakes.fake_openai import Hold

type Json = dict[str, Any]

TOKEN_LIFE = timedelta(hours=1)


@dataclass(frozen=True)
class VendorUser:
    """One user of the app, in one team or workspace of it."""

    email: str
    name: str = ""
    team: str = "t-1"


@dataclass(frozen=True)
class McpVendor:
    """Where one app's MCP server and sign-in server answer, and how."""

    # The app's id in the apps table.
    app: str
    # The MCP server's address, as the apps table has it.
    mcp_url: str
    # The resource its protected-resource metadata names: the address, or its origin.
    resource: str
    # Whether that metadata is served at the address's path too, or only at the host's root.
    metadata_at_path: bool
    issuer: str
    # Each endpoint: a path on the issuer's host, or a whole address on another of the vendor's;
    # no registration endpoint where the vendor registers no clients (Affinity's).
    authorize_path: str
    token_path: str
    register_path: str | None
    revoke_path: str | None
    scopes: tuple[str, ...]
    # The tool that says who is signed in, and its answer for a user with the credits the account
    # has left; None when it has none.
    account_tool: str | None
    account: Callable[[VendorUser, float], Json]
    # Whether the resource's metadata is served at the host's root (Streak's is only at its path).
    metadata_at_root: bool = True
    # The issuer the sign-in server's metadata names, when it isn't the one it is served at
    # (Prospeo's, served at mcp.prospeo.io, names prod.prospeo.io).
    named_issuer: str | None = None
    # Whether a sign-in gives a refresh token (Anymail Finder's gives none), and how long an
    # access token lasts.
    refreshes: bool = True
    token_life: timedelta = TOKEN_LIFE
    # Whether its sign-in server reads a client's description from the address that is its id
    # (`client_id_metadata_document_supported`: Affinity's, and TheirStack's beside registration).
    reads_descriptions: bool = False
    # Whether its registration gives each client a secret, which its token endpoint then asks
    # for in the form (`client_secret_post`: Day.ai's), though the client asked to be public.
    gives_secrets: bool = False
    # Whether its MCP server takes a key the rep pastes as its bearer, rather than a sign-in's
    # token (SignalHire's).
    takes_keys: bool = False
    # The client Esoteria registered in the vendor's developer console, its id and secret, where
    # the vendor registers none itself (Asana's): the engine's provider holds it, as a server whose
    # key file holds it does, and the token endpoint asks for its secret.
    esoterias_client: tuple[str, str] | None = None
    # The consent page's parameter without which a sign-in gives no refresh token (Dropbox's
    # `token_access_type=offline`); None where every sign-in gives one.
    refresh_asked: tuple[str, str] | None = None
    # Whether its revocation endpoint takes the access token as its bearer and no form (Dropbox's
    # RPC), signing out the whole sign-in, rather than RFC 7009's form.
    revokes_by_bearer: bool = False


@dataclass(frozen=True)
class Recorded:
    method: str
    url: httpx.URL
    headers: httpx.Headers
    form: dict[str, str] = field(default_factory=dict[str, str])
    body: Json = field(default_factory=dict[str, Any])


@dataclass(frozen=True)
class _Tool:
    answer: Json | str | Callable[[Json], Json | str]
    description: str
    input_schema: Json
    annotations: Json | None


@dataclass(frozen=True)
class _Code:
    user: VendorUser
    client_id: str
    redirect_uri: str
    challenge: str
    scopes: tuple[str, ...]
    refreshes: bool


@dataclass(frozen=True)
class _Grant:
    """One sign-in: what every token it gives, refreshed ones too, stands for."""

    user: VendorUser
    client_id: str
    scopes: tuple[str, ...]
    sign_in: int
    refreshes: bool


@dataclass(frozen=True)
class _Access:
    grant: _Grant
    expires_at: datetime


class FakeMcpVendor(httpx.AsyncBaseTransport):
    """One app's sign-in server and MCP server."""

    def __init__(self, clock: Callable[[], datetime], vendor: McpVendor) -> None:
        self.vendor = vendor
        self.requests: list[Recorded] = []
        # The app can't be reached at all.
        self.down = False
        # How many tools a page of the tool list holds; None lists them all at once.
        self.list_page_size: int | None = None
        # The credits the account has left.
        self.credits = 2380.0
        # Each client description the app's page read, as it read it.
        self.descriptions_read: list[Json] = []
        self._read_description: Callable[[str], Json | None] | None = None
        self._clock = clock
        self._tools: dict[str, _Tool] = {}
        self._failures: dict[str, str] = {}
        self._limits: dict[str, int] = {}
        self._charges: dict[str, float] = {}
        self._holds: dict[str, Hold] = {}
        self._fail_on_its_side: set[str] = set()
        self._cut_off: set[str] = set()
        self._clients: dict[str, tuple[str, ...]] = {}
        self._secrets: dict[str, str] = {}
        self._codes: dict[str, _Code] = {}
        self._tokens: dict[str, _Access] = {}
        self._refresh_tokens: dict[str, _Grant] = {}
        self._dead: set[str] = set()
        self._refused_refreshes: set[_Grant] = set()
        self._keys: dict[str, VendorUser] = {}
        self._sessions: set[str] = set()
        self._ids = itertools.count(1)
        self._client_ids = itertools.count(1)
        self._token_ids = itertools.count(1)
        self._sign_ins = itertools.count(1)
        self._lock = threading.Lock()

    def provider(self) -> Provider:
        """The engine's provider for the app, on this transport."""
        app = app_named(self.vendor.app)
        assert app is not None, f"the apps table has no {self.vendor.app}"
        named = (
            key_app(app)
            if connects_with_key(app)
            else oauth_app(app, *self.vendor.esoterias_client or ())
        )
        return Provider(named, httpx.AsyncClient(transport=self))

    def give_key(self, key: str, user: VendorUser) -> None:
        """The server takes `key` as `user`'s bearer from now on."""
        assert self.vendor.takes_keys, f"{self.vendor.app} takes no keys"
        self._keys[key] = user

    def take_back(self, key: str) -> None:
        """The server no longer takes `key`, as when the rep deletes it in the app."""
        self._keys.pop(key, None)

    def sign_in(self, consent_url: str, user: VendorUser) -> str:
        """`user` presses Allow on the page `consent_url` opens: the code the app sends the rep's
        browser back with. Fails the test when the app's page wouldn't take the link."""
        parts = urlsplit(consent_url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == self._at(
            self.vendor.authorize_path
        )
        query = dict(parse_qsl(parts.query))
        client_id, redirect_uri = query["client_id"], query["redirect_uri"]
        if client_id not in self._clients and self.vendor.reads_descriptions:
            self._read(client_id)
        # Esoteria's client returns to the gateway's address, which its console names.
        if client_id != self._esoterias_client_id:
            assert redirect_uri in self._clients[client_id], "the app knows no such return address"
        assert query["response_type"] == "code"
        assert query["code_challenge_method"] == "S256"
        assert query["resource"] == self.vendor.resource
        code = f"{self.vendor.app}-code-{next(self._ids)}"
        scopes = tuple(query.get("scope", " ".join(self.vendor.scopes)).split())
        asked = self.vendor.refresh_asked
        refreshes = asked is None or query.get(asked[0]) == asked[1]
        with self._lock:
            self._codes[code] = _Code(
                user, client_id, redirect_uri, query["code_challenge"], scopes, refreshes
            )
        return code

    def read_descriptions_with(self, fetch: Callable[[str], Json | None]) -> None:
        """The app's page reads a client's description by `fetch`ing the address that is its id:
        the description it answers, None when it answers none."""
        self._read_description = fetch

    def _read(self, client_id: str) -> None:
        """Know the client by the description at `client_id`, as the draft asks: an https address
        with a path, answering a description that names that address as its id, a name, a public
        client and its return addresses. Fails the test when it doesn't."""
        parts = urlsplit(client_id)
        assert parts.scheme == "https" and parts.path.strip("/"), "a client id that isn't https"
        assert self._read_description is not None, "the test said nothing of where to read it"
        described = self._read_description(client_id)
        assert described is not None, "the client's description can't be read"
        assert described["client_id"] == client_id, "a description naming another client"
        assert described.get("client_name"), "a description without the client's name"
        assert described.get("token_endpoint_auth_method") == "none", "not a public client"
        self.descriptions_read.append(described)
        with self._lock:
            self._clients[client_id] = tuple(str(uri) for uri in described["redirect_uris"])

    def add_tool(
        self,
        name: str,
        answer: Json | str | Callable[[Json], Json | str],
        *,
        description: str = "",
        input_schema: Json | None = None,
        annotations: Json | None = None,
    ) -> None:
        """The server lists `name` from now on, and answers each call of it with `answer`."""
        schema = input_schema or {"type": "object", "properties": {}}
        self._tools[name] = _Tool(answer, description, schema, annotations)

    def fail(self, tool: str, words: str) -> None:
        """The server answers every call of `tool` as a tool that failed (`isError`), in `words`."""
        self._failures[tool] = words

    def limit(self, tool: str, *, retry_after: int) -> None:
        """The server answers every call of `tool` with HTTP 429, asking Atlas to wait
        `retry_after` seconds."""
        self._limits[tool] = retry_after

    def charge(self, tool: str, credits: float) -> None:
        """Each call of `tool` that runs spends `credits` of the account's."""
        self._charges[tool] = credits

    def hold(self, tool: str) -> Hold:
        """Each call of `tool` waits at the hold this returns until the test releases it."""
        self._holds[tool] = Hold()
        return self._holds[tool]

    def fail_on_its_side(self, tool: str) -> None:
        """The server runs each call of `tool`, spending what it charges, then answers HTTP 500."""
        self._fail_on_its_side.add(tool)

    def cut_off(self, tool: str) -> None:
        """The server runs each call of `tool`, spending what it charges, but its answer never
        arrives: the connection breaks."""
        self._cut_off.add(tool)

    def expire_access(self, email: str) -> None:
        """The app refuses every access token it gave `email` so far."""
        with self._lock:
            self._dead |= {t for t, a in self._tokens.items() if a.grant.user.email == email}

    def refuse_refreshes(self, email: str) -> None:
        """The app answers `invalid_grant` to refreshing any of `email`'s tokens so far: the rep
        took Atlas's access away in the app."""
        with self._lock:
            grants = {a.grant for a in self._tokens.values() if a.grant.user.email == email}
            self._refused_refreshes |= grants

    @property
    def registrations(self) -> list[Recorded]:
        register = self.vendor.register_path
        return [r for r in self.requests if register and self._is(r, register)]

    @property
    def refreshes(self) -> list[Recorded]:
        return [
            r
            for r in self.requests
            if self._is(r, self.vendor.token_path) and r.form.get("grant_type") == "refresh_token"
        ]

    @property
    def mcp_requests(self) -> list[Recorded]:
        return [r for r in self.requests if str(r.url) == self.vendor.mcp_url]

    @property
    def list_requests(self) -> list[Recorded]:
        """Each `tools/list` the server was sent, in order."""
        return [r for r in self.mcp_requests if r.body.get("method") == "tools/list"]

    @property
    def tool_calls(self) -> list[tuple[str, Json]]:
        """Each `tools/call` the server was sent, as (tool, arguments), in order."""
        return [
            (str(r.body["params"]["name"]), dict(r.body["params"].get("arguments") or {}))
            for r in self.mcp_requests
            if r.body.get("method") == "tools/call"
        ]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        kind = request.headers.get("content-type", "")
        form = dict(parse_qsl(content.decode())) if "form-urlencoded" in kind else {}
        body: Json = json.loads(content) if "json" in kind and content else {}
        self.requests.append(Recorded(request.method, request.url, request.headers, form, body))
        if self.down:
            raise httpx.ConnectError(f"The pretend {self.vendor.app} can't be reached.")
        where = f"{request.url.scheme}://{request.url.host}{request.url.path}"
        if request.method == "GET" and where in self._resource_metadata_urls():
            return httpx.Response(200, json=self._resource_metadata())
        if request.method == "GET" and where == self._well_known(self.vendor.issuer):
            return httpx.Response(200, json=self._server_metadata())
        if request.method != "POST":
            return httpx.Response(404, text="Not found")
        if where == self._mcp_address():
            hold = self._holds.get(_called(body)) if body.get("method") == "tools/call" else None
            if hold is not None:
                await hold.reach()
            answered = self._mcp(request.headers, body)
            if body.get("method") == "tools/call" and _called(body) in self._cut_off:
                raise httpx.ReadError(f"The pretend {self.vendor.app} broke off its answer.")
            return answered
        if self.vendor.register_path and where == self._at(self.vendor.register_path):
            return self._register(body)
        if where == self._at(self.vendor.token_path):
            return self._token(form)
        if self.vendor.revoke_path and where == self._at(self.vendor.revoke_path):
            if self.vendor.revokes_by_bearer:
                return self._revoke_bearer(request.headers, form)
            with self._lock:
                self._dead.add(form.get("token", ""))
            return httpx.Response(200, json={})
        return httpx.Response(404, text="Not found")

    def _register(self, body: Json) -> httpx.Response:
        given: list[object] = body.get("redirect_uris") or []
        redirect_uris = tuple(str(uri) for uri in given)
        grants: list[object] = body.get("grant_types") or []
        # A server that gives no refresh token registers no client that asks for one.
        refreshing = "refresh_token" in grants and not self.vendor.refreshes
        if not redirect_uris or body.get("token_endpoint_auth_method") != "none" or refreshing:
            return httpx.Response(400, json={"error": "invalid_client_metadata"})
        serial = next(self._client_ids)
        client_id = f"{self.vendor.app}-client-{serial}"
        registered: Json = {
            "client_id": client_id,
            "client_id_issued_at": int(self._clock().timestamp()),
            "redirect_uris": list(redirect_uris),
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
        }
        with self._lock:
            self._clients[client_id] = redirect_uris
            if self.vendor.gives_secrets:
                self._secrets[client_id] = f"{self.vendor.app}-secret-{serial}"
                registered["client_secret"] = self._secrets[client_id]
                registered["token_endpoint_auth_method"] = "client_secret_post"
        return httpx.Response(201, json=registered)

    @property
    def _esoterias_client_id(self) -> str | None:
        return self.vendor.esoterias_client[0] if self.vendor.esoterias_client else None

    def _token(self, form: dict[str, str]) -> httpx.Response:
        client_id = form.get("client_id", "")
        if client_id not in self._clients and client_id != self._esoterias_client_id:
            return _refused("invalid_client", 401)
        known = self.vendor.esoterias_client
        if known and client_id == known[0] and form.get("client_secret") != known[1]:
            return _refused("invalid_client", 401)
        if client_id in self._secrets and form.get("client_secret") != self._secrets[client_id]:
            return _refused("invalid_client", 401)
        if form.get("resource") != self.vendor.resource:
            return _refused("invalid_target")
        if form.get("grant_type") == "refresh_token" and self.vendor.refreshes:
            return self._refresh(form)
        if form.get("grant_type") != "authorization_code":
            return _refused("unsupported_grant_type")
        with self._lock:
            code = self._codes.pop(form.get("code", ""), None)
        if (
            code is None
            or code.client_id != form["client_id"]
            or code.redirect_uri != form.get("redirect_uri")
            or _challenge(form.get("code_verifier", "")) != code.challenge
        ):
            return _refused("invalid_grant")
        grant = _Grant(code.user, code.client_id, code.scopes, next(self._sign_ins), code.refreshes)
        with self._lock:
            return httpx.Response(200, json=self._issue(grant))

    def _refresh(self, form: dict[str, str]) -> httpx.Response:
        with self._lock:
            grant = self._refresh_tokens.get(form.get("refresh_token", ""))
            if grant is None or grant.client_id != form["client_id"]:
                return _refused("invalid_grant")
            if grant in self._refused_refreshes:
                return _refused("invalid_grant")
            del self._refresh_tokens[form["refresh_token"]]
            return httpx.Response(200, json=self._issue(grant))

    def _revoke_bearer(self, headers: httpx.Headers, form: dict[str, str]) -> httpx.Response:
        """Sign out the sign-in whose access token is the bearer, every token it gave with it;
        a form instead is refused, as Dropbox's RPC refuses it."""
        access = headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            known = self._tokens.get(access)
            if form or known is None or access in self._dead:
                return _refused("invalid_access_token", 401)
            self._dead |= {t for t, a in self._tokens.items() if a.grant == known.grant}
            for refresh in [r for r, g in self._refresh_tokens.items() if g == known.grant]:
                del self._refresh_tokens[refresh]
        return httpx.Response(200, json=None)

    def _issue(self, grant: _Grant) -> Json:
        """New tokens for `grant`. Called under the lock."""
        serial = next(self._token_ids)
        access = f"{self.vendor.app}-access-{serial}"
        self._tokens[access] = _Access(grant, self._clock() + self.vendor.token_life)
        issued: Json = {
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": int(self.vendor.token_life.total_seconds()),
            "scope": " ".join(grant.scopes),
        }
        if self.vendor.refreshes and grant.refreshes:
            refresh = f"{self.vendor.app}-refresh-{serial}"
            self._refresh_tokens[refresh] = grant
            issued["refresh_token"] = refresh
        return issued

    def _mcp(self, headers: httpx.Headers, body: Json) -> httpx.Response:
        user = self._bearer(headers.get("authorization", "").removeprefix("Bearer "))
        if user is None:
            metadata = f"{self._origin(self.vendor.mcp_url)}/.well-known/oauth-protected-resource"
            # As SignalHire's server words it (2026-10-12).
            refused = (
                {"error": "unauthorized", "error_description": "Invalid API key"}
                if self.vendor.takes_keys
                else {"error": "invalid_token"}
            )
            return httpx.Response(
                401,
                json=refused,
                headers={"WWW-Authenticate": f'Bearer resource_metadata="{metadata}"'},
            )
        method = body.get("method")
        if method == "initialize":
            session = f"session-{next(self._ids)}"
            self._sessions.add(session)
            result = {
                "protocolVersion": body["params"]["protocolVersion"],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": f"{self.vendor.app}-mcp", "version": "1.0.0"},
            }
            return _rpc(body["id"], result, {"Mcp-Session-Id": session})
        if headers.get("mcp-session-id") not in self._sessions:
            return httpx.Response(400, json={"error": "No valid session"})
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            return self._list_page(body)
        if method == "tools/call":
            return self._call(body, user)
        return _rpc_error(body.get("id"), {"code": -32601, "message": "Method not found"})

    def _bearer(self, token: str) -> VendorUser | None:
        """The user whose key, or whose access token, still good, `token` is; None for neither."""
        with self._lock:
            if token in self._keys:
                return self._keys[token]
            access = self._tokens.get(token)
            dead = token in self._dead
        if access is None or dead or self._clock() >= access.expires_at:
            return None
        return access.grant.user

    def _list_page(self, body: Json) -> httpx.Response:
        """The page of the tool list the request's cursor asks for (`page-N`), and the cursor of
        the next one while there is one."""
        listed = self._listed()
        size = self.list_page_size or len(listed) or 1
        params: Json = body.get("params") or {}
        cursor = str(params.get("cursor") or "page-1")
        page = int(cursor.removeprefix("page-"))
        result: Json = {"tools": listed[(page - 1) * size : page * size]}
        if page * size < len(listed):
            result["nextCursor"] = f"page-{page + 1}"
        return _rpc(body["id"], result)

    def _listed(self) -> list[Json]:
        tools = dict(self._tools)
        if self.vendor.account_tool:
            tools.setdefault(self.vendor.account_tool, _Tool({}, "", {"type": "object"}, None))
        listed: list[Json] = []
        for name, tool in tools.items():
            entry: Json = {
                "name": name,
                "description": tool.description,
                "inputSchema": tool.input_schema,
            }
            if tool.annotations is not None:
                entry["annotations"] = tool.annotations
            listed.append(entry)
        return listed

    def _call(self, body: Json, user: VendorUser) -> httpx.Response:
        name = str(body["params"]["name"])
        arguments = dict(body["params"].get("arguments") or {})
        if name in self._limits:
            wait = str(self._limits[name])
            return httpx.Response(
                429, json={"error": "rate_limited"}, headers={"Retry-After": wait}
            )
        if name in self._failures:
            failed = {"content": [{"type": "text", "text": self._failures[name]}]}
            return _rpc(body["id"], {**failed, "isError": True})
        answer: Json | str
        if name == self.vendor.account_tool:
            answer = self.vendor.account(user, self.credits)
        elif name in self._tools:
            given = self._tools[name].answer
            answer = given(arguments) if callable(given) else given
        else:
            return _rpc_error(body["id"], {"code": -32602, "message": f"Unknown tool: {name}"})
        with self._lock:
            self.credits -= self._charges.get(name, 0.0)
        if name in self._fail_on_its_side:
            return httpx.Response(500, json={"error": "internal_error"})
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return _rpc(body["id"], {"content": [{"type": "text", "text": text}]})

    def _resource_metadata_urls(self) -> set[str]:
        root = f"{self._origin(self.vendor.mcp_url)}/.well-known/oauth-protected-resource"
        path = urlsplit(self.vendor.mcp_url).path.rstrip("/")
        at_root = {root} if self.vendor.metadata_at_root else set[str]()
        return at_root | {root + path} if self.vendor.metadata_at_path else at_root

    def _resource_metadata(self) -> Json:
        return {
            "resource": self.vendor.resource,
            "authorization_servers": [self.vendor.issuer],
            "scopes_supported": list(self.vendor.scopes),
            "bearer_methods_supported": ["header"],
        }

    def _server_metadata(self) -> Json:
        grants = ["authorization_code", "refresh_token"] if self.vendor.refreshes else []
        metadata: Json = {
            "issuer": self.vendor.named_issuer or self.vendor.issuer,
            "authorization_endpoint": self._at(self.vendor.authorize_path),
            "token_endpoint": self._at(self.vendor.token_path),
            "response_types_supported": ["code"],
            "grant_types_supported": grants or ["authorization_code"],
            "scopes_supported": list(self.vendor.scopes),
            "token_endpoint_auth_methods_supported": ["client_secret_post"]
            if self.vendor.gives_secrets
            else ["client_secret_post", "none"],
            "code_challenge_methods_supported": ["S256"],
        }
        if self.vendor.register_path:
            metadata["registration_endpoint"] = self._at(self.vendor.register_path)
        if self.vendor.revoke_path:
            metadata["revocation_endpoint"] = self._at(self.vendor.revoke_path)
        if self.vendor.reads_descriptions:
            metadata["client_id_metadata_document_supported"] = True
        return metadata

    def _mcp_address(self) -> str:
        """Where the MCP server answers, as a request's scheme, host and path say it: without the
        query its address may carry (Atlassian's `?tools=all`)."""
        parts = urlsplit(self.vendor.mcp_url)
        return f"{parts.scheme}://{parts.netloc}{parts.path or '/'}"

    def _at(self, path: str) -> str:
        return path if path.startswith("https://") else self.vendor.issuer + path

    def _is(self, recorded: Recorded, path: str) -> bool:
        url = recorded.url
        return f"{url.scheme}://{url.host}{url.path}" == self._at(path)

    @staticmethod
    def _well_known(issuer: str) -> str:
        parts = urlsplit(issuer)
        path = parts.path.rstrip("/")
        return f"{parts.scheme}://{parts.netloc}/.well-known/oauth-authorization-server{path}"

    @staticmethod
    def _origin(url: str) -> str:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}"


def _called(body: Json) -> str:
    """The tool a `tools/call` request calls."""
    params: Json = body.get("params") or {}
    return str(params.get("name", ""))


def _rpc(id_: object, result: Json, headers: dict[str, str] | None = None) -> httpx.Response:
    message = {"jsonrpc": "2.0", "id": id_, "result": result}
    return httpx.Response(200, json=message, headers=headers or {})


def _rpc_error(id_: object, error: Json) -> httpx.Response:
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": id_, "error": error})


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _refused(error: str, status: int = 400) -> httpx.Response:
    return httpx.Response(status, json={"error": error, "error_description": error})
