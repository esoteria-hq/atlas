"""Scripted fake of a finance provider's MCP server and its sign-in, served to the engine's HTTP
client in-process: the machinery Brex, Mercury, Expensify and Navan share. Each provider's fake is
a subclass naming its addresses, scopes and tools (`tests/fakes/fake_brex.py` and its siblings).

The fake is an httpx transport, so there is no network and no port: the engine's provider is built
on it (`fake.provider()`), and `fake.requests` records every request in order.

    fake = FakeBrex(clock)                                            # the engine's clock
    priya = FinanceUser("bu-priya", "priya@acme.com", "Priya", "Rao")
    code = fake.sign_in(consent_url, priya)                           # Allow on the page

The MCP server's protected-resource metadata (at `RESOURCE_METADATA`) names the issuer first among
its authorization servers; that server's metadata (at `SERVER_METADATA`) names the authorize,
token and revocation endpoints and dynamic registration. A client registers itself
(`fake.registrations`) with its return address; the page accepts only a registered client, its
registered return address, a PKCE S256 challenge and the MCP server as `resource`, and the code it
gives is good once, for that client and return address, with the matching verifier. An access
token lasts `TOKEN_LIFE` on the fake clock; a refresh answers new tokens and each refresh token
works once (`fake.refreshes`). Revoking a token kills it (`fake.revoked`).

Two quirks some sign-in servers have can be switched on: `fake.issuer_ends_with_slash` (the issuer
written with a trailing slash, in the resource's metadata and the server's alike; Mercury's and
Navan's always are) and `fake.authorize_query` (Ramp's authorize address carries a query, which
the page then requires).

The MCP server (`POST` to `RESOURCE`, Streamable HTTP, JSON-RPC 2.0) takes `initialize`
(answering an `Mcp-Session-Id`), `notifications/initialized`, `tools/list` and `tools/call` for its
tools: those Atlas may call (`ALLOWED`) and others Atlas must never call (`NEVER_CALLED`). The
provider's who-signed-in tool answers the user (`_who`); any other tool answers what the test
scripted (`fake.answer(tool, result)`, or for one user `fake.answer(tool, result, user=email)`),
else `{}`, as a text block of JSON, or fails as the test said (`fake.fail(tool, words, user=)`,
`isError`). `fake.fail_on_its_side(tool)` answers its calls HTTP 502, as the provider failing on
its side after it may have done them; `fake.hold(tool)` makes its calls wait at a `Hold` until the
test releases it. `fake.tool_calls` records each call as (tool, arguments, the user's email).

A request without a token the fake gave, or with one that has run out, is HTTP 401.
`fake.expire_access(email)` refuses the user's access tokens so far; `fake.refuse_refreshes(email)`
answers `invalid_grant` to refreshing them. With `fake.down` set, nothing can be reached at all.
"""

import base64
import hashlib
import itertools
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, ClassVar
from urllib.parse import parse_qsl, urlsplit

import httpx

from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider
from tests.fakes.fake_openai import Hold

type Json = dict[str, Any]

TOKEN_LIFE = timedelta(hours=1)


@dataclass(frozen=True)
class FinanceUser:
    """One user of a finance provider, in one company's account there (`org_id`, `org_name`)."""

    user_id: str
    email: str
    first_name: str = ""
    last_name: str = ""
    org_id: str = ""
    org_name: str = ""


@dataclass(frozen=True)
class Recorded:
    method: str
    url: httpx.URL
    headers: httpx.Headers
    form: dict[str, str] = field(default_factory=dict[str, str])
    body: Json = field(default_factory=dict[str, Any])


@dataclass(frozen=True)
class _Code:
    user: FinanceUser
    client_id: str
    redirect_uri: str
    challenge: str
    scopes: tuple[str, ...]


@dataclass(frozen=True)
class _Grant:
    user: FinanceUser
    client_id: str
    scopes: tuple[str, ...]
    sign_in: int


@dataclass(frozen=True)
class _Access:
    grant: _Grant
    expires_at: datetime


class FakeFinanceMcp(httpx.AsyncBaseTransport):
    """A finance provider's sign-in server and MCP server; a subclass names its own."""

    # The provider as the rep knows it: "Brex".
    NAME: ClassVar[str]
    # Each token, code and client the fake gives starts with it: "brex".
    PREFIX: ClassVar[str]
    # The MCP server's address, and where its protected-resource metadata is served.
    RESOURCE: ClassVar[str]
    RESOURCE_METADATA: ClassVar[str]
    # The issuer, without a trailing slash, and where its metadata is served.
    ISSUER: ClassVar[str]
    SERVER_METADATA: ClassVar[str]
    # Authorization servers the resource's metadata names after the issuer.
    OTHER_SERVERS: ClassVar[tuple[str, ...]] = ()
    AUTHORIZE_URL: ClassVar[str]
    TOKEN_URL: ClassVar[str]
    REGISTER_URL: ClassVar[str]
    REVOKE_URL: ClassVar[str | None] = None
    SCOPES: ClassVar[tuple[str, ...]]
    ALLOWED: ClassVar[tuple[str, ...]]
    NEVER_CALLED: ClassVar[tuple[str, ...]] = ()
    # Whether the issuer is always written with a trailing slash.
    SLASHED: ClassVar[bool] = False

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self.requests: list[Recorded] = []
        self.down = False
        self.issuer_ends_with_slash = self.SLASHED
        # A query the authorize address carries, which the page then requires.
        self.authorize_query: str | None = None
        self._clock = clock
        self._answers: dict[tuple[str, str | None], Json] = {}
        self._failures: dict[tuple[str, str | None], str] = {}
        self._on_its_side: set[str] = set()
        self._holds: dict[str, Hold] = {}
        self._clients: dict[str, tuple[str, ...]] = {}
        self._codes: dict[str, _Code] = {}
        self._tokens: dict[str, _Access] = {}
        self._refresh_tokens: dict[str, _Grant] = {}
        self._dead: set[str] = set()
        self._refused_refreshes: set[_Grant] = set()
        self._sessions: dict[str, str] = {}
        self._ids = itertools.count(1)
        self._client_ids = itertools.count(1)
        self._token_ids = itertools.count(1)
        self._sign_ins = itertools.count(1)
        self._lock = threading.Lock()

    def app(self) -> OAuthApp:
        """The engine's sign-in for this provider."""
        raise NotImplementedError

    def provider(self) -> Provider:
        """The engine's provider, on this transport."""
        return Provider(self.app(), httpx.AsyncClient(transport=self))

    def sign_in(self, consent_url: str, user: FinanceUser) -> str:
        """`user` presses Allow on the page `consent_url` opens: the code the provider sends the
        rep's browser back with. Fails the test when the page wouldn't take the link."""
        parts = urlsplit(consent_url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == self.AUTHORIZE_URL
        query = dict(parse_qsl(parts.query))
        if self.authorize_query is not None:
            for name, value in parse_qsl(self.authorize_query):
                assert query.get(name) == value, f"{self.NAME}'s page needs {name}={value}"
        client_id, redirect_uri = query["client_id"], query["redirect_uri"]
        assert redirect_uri in self._clients[client_id], f"{self.NAME} knows no such address"
        assert query["response_type"] == "code"
        assert query["code_challenge_method"] == "S256"
        assert query["resource"] == self.RESOURCE
        code = f"{self.PREFIX}-code-{next(self._ids)}"
        scopes = tuple(query.get("scope", " ".join(self.SCOPES)).split())
        with self._lock:
            self._codes[code] = _Code(
                user, client_id, redirect_uri, query["code_challenge"], scopes
            )
        return code

    def returned(self, consent_url: str, user: FinanceUser) -> dict[str, str]:
        """What the rep's browser comes back to Atlas with once `user` is done on the page: a
        code, or the provider's refusal (`_refusal`), with the sign-in's state."""
        state = dict(parse_qsl(urlsplit(consent_url).query))["state"]
        refusal = self._refusal(user)
        if refusal is not None:
            return {**refusal, "state": state}
        return {"code": self.sign_in(consent_url, user), "state": state}

    def answer(self, tool: str, result: Json, *, user: str | None = None) -> None:
        """Every call of `tool` answers `result`; for `user` (an email) alone when given."""
        self._answers[(tool, user)] = result

    def fail(self, tool: str, words: str, *, user: str | None = None) -> None:
        """Every call of `tool` answers as a tool that failed (`isError`), in `words`; for `user`
        alone when given."""
        self._failures[(tool, user)] = words

    def fail_on_its_side(self, tool: str) -> None:
        """Every call of `tool` answers HTTP 502, failing on the provider's side."""
        self._on_its_side.add(tool)

    def hold(self, tool: str) -> Hold:
        """Every call of `tool` waits at the hold this answers until the test releases it."""
        hold = self._holds[tool] = Hold()
        return hold

    def expire_access(self, email: str) -> None:
        """Refuse every access token given `email` so far."""
        with self._lock:
            self._dead |= {t for t, a in self._tokens.items() if a.grant.user.email == email}

    def refuse_refreshes(self, email: str) -> None:
        """Answer `invalid_grant` to refreshing any of `email`'s tokens so far."""
        with self._lock:
            grants = {a.grant for a in self._tokens.values() if a.grant.user.email == email}
            self._refused_refreshes |= grants

    @property
    def issuer(self) -> str:
        return self.ISSUER + "/" if self.issuer_ends_with_slash else self.ISSUER

    @property
    def registrations(self) -> list[Recorded]:
        return [r for r in self.requests if str(r.url) == self.REGISTER_URL]

    @property
    def refreshes(self) -> list[Recorded]:
        return [
            r
            for r in self.requests
            if _address(r.url) == self.TOKEN_URL and r.form.get("grant_type") == "refresh_token"
        ]

    @property
    def revoked(self) -> list[str]:
        return [
            r.form.get("token", "") for r in self.requests if _address(r.url) == self.REVOKE_URL
        ]

    @property
    def tool_calls(self) -> list[tuple[str, Json, str]]:
        """Each `tools/call` the server was sent, as (tool, arguments, the user's email), in
        order."""
        return [
            (
                str(r.body["params"]["name"]),
                dict(r.body["params"].get("arguments") or {}),
                self._sessions.get(r.headers.get("mcp-session-id", ""), ""),
            )
            for r in self.requests
            if _address(r.url) == self.RESOURCE and r.body.get("method") == "tools/call"
        ]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        kind = request.headers.get("content-type", "")
        form = dict(parse_qsl(content.decode())) if "form-urlencoded" in kind else {}
        body: Json = json.loads(content) if "json" in kind and content else {}
        self.requests.append(Recorded(request.method, request.url, request.headers, form, body))
        if self.down:
            raise httpx.ConnectError(f"The pretend {self.NAME} can't be reached.", request=request)
        match request.method, _address(request.url):
            case "GET", self.RESOURCE_METADATA:
                return httpx.Response(200, json=self._resource_metadata())
            case "GET", self.SERVER_METADATA:
                return httpx.Response(200, json=self._server_metadata())
            case "POST", self.REGISTER_URL:
                return self._register(body)
            case "POST", self.TOKEN_URL:
                return self._token(form)
            case "POST", self.REVOKE_URL if self.REVOKE_URL:
                with self._lock:
                    self._dead.add(form.get("token", ""))
                return httpx.Response(200)
            case "POST", self.RESOURCE:
                tool = str(body.get("params", {}).get("name", ""))
                if body.get("method") == "tools/call" and tool in self._holds:
                    await self._holds[tool].reach()
                if body.get("method") == "tools/call" and tool in self._on_its_side:
                    return httpx.Response(502, text="Bad gateway")
                return self._mcp(request.headers, body)
            case _:
                return self._other(request)

    def _who(self, tool: str, user: FinanceUser) -> Json | None:
        """What the provider's who-signed-in tool answers `user`; None for any other tool."""
        return None

    def _refusal(self, user: FinanceUser) -> dict[str, str] | None:
        """The error the page sends `user` back with instead of a code; None when it allows."""
        return None

    def _other(self, request: httpx.Request) -> httpx.Response:
        """Any request the shared routes don't take."""
        return httpx.Response(404, text="Not found")

    def _signed_in(self, headers: httpx.Headers) -> FinanceUser | None:
        """Whose live access token the request bears; None for none."""
        token = headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            access = self._tokens.get(token)
            dead = token in self._dead
        if access is None or dead or self._clock() >= access.expires_at:
            return None
        return access.grant.user

    def _register(self, body: Json) -> httpx.Response:
        given: list[object] = body.get("redirect_uris") or []
        redirect_uris = tuple(str(uri) for uri in given)
        if not redirect_uris or body.get("token_endpoint_auth_method") != "none":
            return httpx.Response(400, json={"error": "invalid_client_metadata"})
        client_id = f"{self.PREFIX}-client-{next(self._client_ids)}"
        with self._lock:
            self._clients[client_id] = redirect_uris
        return httpx.Response(
            201,
            json={
                "client_id": client_id,
                "redirect_uris": list(redirect_uris),
                "token_endpoint_auth_method": "none",
            },
        )

    def _token(self, form: dict[str, str]) -> httpx.Response:
        if form.get("client_id") not in self._clients:
            return _refused("invalid_client", 401)
        if form.get("resource") != self.RESOURCE:
            return _refused("invalid_target")
        if form.get("grant_type") == "refresh_token":
            return self._refresh(form)
        with self._lock:
            code = self._codes.pop(form.get("code", ""), None)
        if (
            code is None
            or code.client_id != form["client_id"]
            or code.redirect_uri != form.get("redirect_uri")
            or _challenge(form.get("code_verifier", "")) != code.challenge
        ):
            return _refused("invalid_grant")
        grant = _Grant(code.user, code.client_id, code.scopes, next(self._sign_ins))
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

    def _issue(self, grant: _Grant) -> Json:
        """New tokens for `grant`. Called under the lock."""
        serial = next(self._token_ids)
        access, refresh = f"{self.PREFIX}-access-{serial}", f"{self.PREFIX}-refresh-{serial}"
        self._tokens[access] = _Access(grant, self._clock() + TOKEN_LIFE)
        self._refresh_tokens[refresh] = grant
        return {
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": int(TOKEN_LIFE.total_seconds()),
            "refresh_token": refresh,
            "scope": " ".join(grant.scopes),
        }

    def _mcp(self, headers: httpx.Headers, body: Json) -> httpx.Response:
        user = self._signed_in(headers)
        if user is None:
            return httpx.Response(401, json={"error": "invalid_token"})
        method = body.get("method")
        if method == "initialize":
            session = f"session-{next(self._ids)}"
            self._sessions[session] = user.email
            result = {
                "protocolVersion": body["params"]["protocolVersion"],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": f"{self.PREFIX}-mcp", "version": "beta"},
            }
            return _rpc(body["id"], result, {"Mcp-Session-Id": session})
        if headers.get("mcp-session-id") not in self._sessions:
            return httpx.Response(400, json={"error": "No valid session"})
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            tools = [{"name": name, "inputSchema": {"type": "object"}} for name in self._tools]
            return _rpc(body["id"], {"tools": tools})
        if method == "tools/call":
            return self._tool(body, user)
        error = {"code": -32601, "message": "Method not found"}
        return _answer({"jsonrpc": "2.0", "id": body.get("id"), "error": error}, {})

    @property
    def _tools(self) -> tuple[str, ...]:
        return self.ALLOWED + self.NEVER_CALLED

    def _tool(self, body: Json, user: FinanceUser) -> httpx.Response:
        name = str(body["params"]["name"])
        if name not in self._tools:
            error = {"code": -32602, "message": f"Unknown tool: {name}"}
            return _answer({"jsonrpc": "2.0", "id": body["id"], "error": error}, {})
        failure = self._failures.get((name, user.email), self._failures.get((name, None)))
        if failure is not None:
            failed = {"content": [{"type": "text", "text": failure}], "isError": True}
            return _rpc(body["id"], failed)
        scripted = self._answers.get((name, user.email), self._answers.get((name, None)))
        who = self._who(name, user)
        answer = who if who is not None else scripted or {}
        return _rpc(body["id"], {"content": [{"type": "text", "text": json.dumps(answer)}]})

    def _resource_metadata(self) -> Json:
        return {
            "resource": self.RESOURCE,
            "authorization_servers": [self.issuer, *self.OTHER_SERVERS],
            "bearer_methods_supported": ["header"],
        }

    def _server_metadata(self) -> Json:
        query = f"?{self.authorize_query}" if self.authorize_query else ""
        metadata: Json = {
            "issuer": self.issuer,
            "authorization_endpoint": self.AUTHORIZE_URL + query,
            "token_endpoint": self.TOKEN_URL,
            "registration_endpoint": self.REGISTER_URL,
            "scopes_supported": list(self.SCOPES),
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
            "code_challenge_methods_supported": ["S256"],
        }
        if self.REVOKE_URL:
            metadata["revocation_endpoint"] = self.REVOKE_URL
        return metadata


def _address(url: httpx.URL) -> str:
    """`url` without its query."""
    return f"{url.scheme}://{url.host}{url.path}"


def _rpc(id_: object, result: Json, headers: dict[str, str] | None = None) -> httpx.Response:
    return _answer({"jsonrpc": "2.0", "id": id_, "result": result}, headers or {})


def _answer(message: Json, headers: dict[str, str]) -> httpx.Response:
    return httpx.Response(200, json=message, headers=headers)


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _refused(error: str, status: int = 400) -> httpx.Response:
    return httpx.Response(status, json={"error": error, "error_description": error})
