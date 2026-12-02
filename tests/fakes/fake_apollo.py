"""Scripted fake of Apollo's MCP server and its sign-in, served to the engine's HTTP client
in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Apollo provider
is built on it (`fake.provider()`), and `fake.requests` records every request in order.

    fake = FakeApollo(clock)                                          # the engine's clock
    priya = ApolloUser("u-priya", "priya@acme.com", name="Priya Rao", team_id="t-acme")
    code = fake.sign_in(consent_url, priya)                           # Allow on Apollo's page

Apollo answers as its MCP server does (live metadata read 2026-10-10): the protected resource's
metadata names `https://mcp.apollo.io` as its authorization server, whose metadata names the
authorize, token, revocation and registration endpoints. A client registers itself
(`fake.registrations`) with its return address; Apollo's page accepts only a registered client,
its registered return address, a PKCE S256 challenge and the MCP server as `resource`, and the
code it gives is good once, for that client and return address, with the matching verifier. An
access token lasts `TOKEN_LIFE` on the fake clock; a refresh answers a new access token and a new
refresh token, and each refresh token works once (`fake.refreshes`). Revoking a token kills it
(`fake.revoked`).

The MCP server (`POST /mcp`, Streamable HTTP, JSON-RPC 2.0) takes `initialize` (answering an
`Mcp-Session-Id`), `notifications/initialized`, `tools/list` and `tools/call` for its tools: the
ones Atlas may call and others Atlas must never call (`NEVER_CALLED`). `apollo_users_api_profile`
answers who signed in; any other tool answers what the test scripted (`fake.answer(tool,
result)`), else `{}`, as a text block of JSON, or fails as the test said (`fake.fail(tool,
words)`, `isError`). `fake.tool_calls` records each call. With
`fake.streams` set, every JSON-RPC answer comes as a `text/event-stream`.

People search (`apollo_mixed_people_api_search`, Apollo's `POST /api/v1/mixed_people/api_search`)
looks through the people the test gave Apollo (`fake.add_people(ApolloPerson(...))`) unless the
test scripted its answer: titles (every word of a title given, ignoring case, as with similar
titles), seniorities, the person's place and the company's, company size ranges ("200,2000";
one without both ends filters nothing, as Apollo ignores what it can't read),
company domains and keywords (in the title, company or industry). It answers a page at a time
(`page` from 1, `per_page` 10 by default, at most 100; nothing past page 500) as Apollo's
documentation shows (https://docs.apollo.io/reference/people-api-search): `total_entries` and the
page's people, each only their id, first name, last name hidden but for its first two letters and
last (`last_name_obfuscated`, "We***r"), title, `has_*` flags for what Apollo holds (city, state,
country, email, phone) and their company's name with its own `has_*` flags; never an email,
place, LinkedIn or web address.

Bulk match (`apollo_people_bulk_match`, Apollo's `POST /api/v1/people/bulk_match`) matches up to
10 `details` each call (an `id`, else a first and last name with a company domain or name)
against those people, each match the whole person (full name, LinkedIn, city, state, country,
title, company with its domain and web address; https://docs.apollo.io/reference/bulk-people-enrichment),
and spends lead credits as Apollo does: 1 for each person matched with an
email (`ApolloPerson.email`), nothing for one matched without (email `null`, status
`unavailable`) or not matched (`null` in `matches`). It answers `credits_consumed` (left out
with `fake.reports_credits` off). The team's lead credits are `fake.credits` (`credits_limit`
in all); a call that would spend more than is left fails, in Apollo's words, spending nothing.
`fake.cut_off_bulk_match(after=n)` lets `n` bulk matches through, then drops the connection
after the next one is received and spent; with `fake.bulk_match_hold` set, a bulk match waits
there until the test releases it; `fake.fail_on_its_side(after=n)` lets `n` through, then
answers the next one HTTP 502 once it was received and spent. Credit usage
(`apollo_usage_stats_credit_usage_stats`) answers each credit type's `limit`, `consumed` and
`left_over`, as Apollo's `GET /api/v1/usage_stats/credit_usage_stats` does.

A request without a token Apollo gave, or with one that has run out, is HTTP 401.
`fake.expire_access(email)` makes Apollo refuse the user's access tokens so far;
`fake.refuse_refreshes(email)` answers `invalid_grant` to refreshing them. With `fake.down` set,
Apollo can't be reached at all.
"""

import base64
import hashlib
import itertools
import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx

from atlas.integrations.apollo import apollo_app
from atlas.integrations.providers import Provider
from tests.fakes.fake_openai import Hold

type Json = dict[str, Any]

ISSUER = "https://mcp.apollo.io"
MCP_URL = f"{ISSUER}/mcp"
AUTHORIZE_PATH = "/mcp/oauth_metadata/redirect_to_authorize"
TOKEN_PATH = "/api/v1/oauth/token"
REVOKE_PATH = "/api/v1/oauth/revoke"
REGISTER_PATH = "/api/v1/oauth/applications/register_oauth_client"
TOKEN_LIFE = timedelta(hours=2)

# Tools Apollo's server has that Atlas may call.
ALLOWED = (
    "apollo_mixed_people_api_search",
    "apollo_mixed_companies_search",
    "apollo_organizations_enrich",
    "apollo_people_match",
    "apollo_people_bulk_match",
    "apollo_contacts_search",
    "apollo_usage_stats_credit_usage_stats",
    "apollo_users_api_profile",
)
PEOPLE_SEARCH = "apollo_mixed_people_api_search"
BULK_MATCH = "apollo_people_bulk_match"
CREDIT_USAGE = "apollo_usage_stats_credit_usage_stats"
OUT_OF_CREDITS = (
    "You don't have enough credits to complete this request. Upgrade your plan or buy more credits."
)
# Tools Apollo's server has that Atlas must never call: sending, sequences, buying mailboxes.
NEVER_CALLED = (
    "apollo_emailer_messages_send_now",
    "apollo_emailer_campaigns_add_contact_ids",
    "apollo_email_account_purchase_create",
    "apollo_contacts_create",
)
_SCOPES = (
    "read_user_profile",
    "mixed_people_api_search",
    "mixed_companies_search",
    "organizations_enrich",
    "people_match",
    "people_bulk_match",
    "contacts_search",
    "credit_usage_stats_read",
    "emailer_messages_send_now",
)


@dataclass(frozen=True)
class ApolloUser:
    """One Apollo user, in one Apollo team."""

    user_id: str
    email: str
    name: str = ""
    team_id: str = "t-acme"
    team_name: str = "Acme"


@dataclass(frozen=True)
class ApolloPerson:
    """One person Apollo's people search can find."""

    person_id: str
    first_name: str
    last_name: str
    title: str
    company: str
    domain: str
    employees: int
    city: str = ""
    state: str = ""
    country: str = ""
    seniority: str = "head"
    industry: str = ""
    # The work email bulk match reveals; empty when Apollo has none.
    email: str = ""

    def matched(self) -> Json:
        """As bulk match answers it: the whole person, and the email when Apollo has one."""
        return {
            "id": self.person_id,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "name": f"{self.first_name} {self.last_name}",
            "linkedin_url": f"http://www.linkedin.com/in/{self.person_id}",
            "title": self.title,
            "email": self.email or None,
            "email_status": "verified" if self.email else "unavailable",
            "city": self.city or None,
            "state": self.state or None,
            "country": self.country or None,
            "seniority": self.seniority,
            "organization": {
                "id": f"org-{self.domain}",
                "name": self.company,
                "primary_domain": self.domain,
                "website_url": f"http://www.{self.domain}",
                "estimated_num_employees": self.employees,
            },
        }

    def found(self) -> Json:
        """As people search answers it: never the whole last name, a place, LinkedIn or the
        company's web address, only flags saying whether Apollo holds them."""
        return {
            "id": self.person_id,
            "first_name": self.first_name,
            "last_name_obfuscated": f"{self.last_name[:2]}***{self.last_name[-1]}",
            "title": self.title,
            "last_refreshed_at": "2026-10-01T00:00:00.000+00:00",
            "has_email": bool(self.email),
            "has_city": bool(self.city),
            "has_state": bool(self.state),
            "has_country": bool(self.country),
            "has_direct_phone": "Maybe: please request direct dial via people/bulk_match",
            "organization": {
                "name": self.company,
                "has_industry": bool(self.industry),
                "has_phone": False,
                "has_city": True,
                "has_state": True,
                "has_country": True,
                "has_zip_code": False,
                "has_revenue": False,
                "has_employee_count": True,
            },
        }


@dataclass(frozen=True)
class Recorded:
    method: str
    url: httpx.URL
    headers: httpx.Headers
    form: dict[str, str] = field(default_factory=dict[str, str])
    body: Json = field(default_factory=dict[str, Any])


@dataclass(frozen=True)
class _Code:
    user: ApolloUser
    client_id: str
    redirect_uri: str
    challenge: str
    scopes: tuple[str, ...]


@dataclass(frozen=True)
class _Grant:
    """One sign-in: what every token it gives, refreshed ones too, stands for."""

    user: ApolloUser
    client_id: str
    scopes: tuple[str, ...]
    sign_in: int


@dataclass(frozen=True)
class _Access:
    grant: _Grant
    expires_at: datetime


class FakeApollo(httpx.AsyncBaseTransport):
    """Apollo's sign-in server and MCP server."""

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self.requests: list[Recorded] = []
        # Answer every JSON-RPC request as a server-sent event stream.
        self.streams = False
        # Apollo can't be reached at all.
        self.down = False
        # The team's lead credits left this cycle, and in all.
        self.credits = 100.0
        self.credits_limit = 100.0
        # Bulk match says what it spent.
        self.reports_credits = True
        self._cut_off_after: int | None = None
        self._fails_after: int | None = None
        self.bulk_match_hold: Hold | None = None
        self._clock = clock
        self._answers: dict[str, Json] = {}
        self._people: list[ApolloPerson] = []
        self._failures: dict[str, str] = {}
        self._clients: dict[str, tuple[str, ...]] = {}
        self._codes: dict[str, _Code] = {}
        self._tokens: dict[str, _Access] = {}
        self._refresh_tokens: dict[str, _Grant] = {}
        self._dead: set[str] = set()
        self._refused_refreshes: set[_Grant] = set()
        self._sessions: set[str] = set()
        self._ids = itertools.count(1)
        self._client_ids = itertools.count(1)
        self._token_ids = itertools.count(1)
        self._sign_ins = itertools.count(1)
        self._lock = threading.Lock()

    def provider(self) -> Provider:
        """The engine's Apollo provider, on this transport."""
        return Provider(apollo_app(), httpx.AsyncClient(transport=self))

    def sign_in(self, consent_url: str, user: ApolloUser) -> str:
        """`user` presses Allow on the page `consent_url` opens: the code Apollo sends the rep's
        browser back with. Fails the test when Apollo's page wouldn't take the link."""
        parts = urlsplit(consent_url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == ISSUER + AUTHORIZE_PATH
        query = dict(parse_qsl(parts.query))
        client_id, redirect_uri = query["client_id"], query["redirect_uri"]
        assert redirect_uri in self._clients[client_id], "Apollo knows no such return address"
        assert query["response_type"] == "code"
        assert query["code_challenge_method"] == "S256"
        assert query["resource"] == MCP_URL
        code = f"apollo-code-{next(self._ids)}"
        scopes = tuple(query.get("scope", " ".join(_SCOPES)).split())
        with self._lock:
            self._codes[code] = _Code(
                user, client_id, redirect_uri, query["code_challenge"], scopes
            )
        return code

    def answer(self, tool: str, result: Json) -> None:
        """Apollo answers every call of `tool` with `result`."""
        self._answers[tool] = result

    def add_people(self, *people: ApolloPerson) -> None:
        """People Apollo's people search can find, in the order it lists them."""
        self._people.extend(people)

    def cut_off_bulk_match(self, *, after: int) -> None:
        """Bulk match answers `after` calls, then the connection drops once the next is received
        and spent: Atlas can't tell what that one did."""
        self._cut_off_after = after

    def fail_on_its_side(self, *, after: int) -> None:
        """Bulk match answers `after` calls, then fails on Apollo's side (502) once the next is
        received and spent."""
        self._fails_after = after

    @property
    def bulk_matches(self) -> list[Json]:
        """The arguments of each bulk match Atlas asked for, in order."""
        return [arguments for tool, arguments in self.tool_calls if tool == BULK_MATCH]

    def fail(self, tool: str, words: str) -> None:
        """Apollo answers every call of `tool` as a tool that failed (`isError`), in `words`."""
        self._failures[tool] = words

    def expire_access(self, email: str) -> None:
        """Apollo refuses every access token it gave `email` so far."""
        with self._lock:
            self._dead |= {t for t, a in self._tokens.items() if a.grant.user.email == email}

    def refuse_refreshes(self, email: str) -> None:
        """Apollo answers `invalid_grant` to refreshing any of `email`'s tokens so far: the rep
        took Atlas's access away in Apollo."""
        with self._lock:
            grants = {a.grant for a in self._tokens.values() if a.grant.user.email == email}
            self._refused_refreshes |= grants

    @property
    def registrations(self) -> list[Recorded]:
        return [r for r in self.requests if r.url.path == REGISTER_PATH]

    @property
    def refreshes(self) -> list[Recorded]:
        return [
            r
            for r in self.requests
            if r.url.path == TOKEN_PATH and r.form.get("grant_type") == "refresh_token"
        ]

    @property
    def revoked(self) -> list[str]:
        return [r.form.get("token", "") for r in self.requests if r.url.path == REVOKE_PATH]

    @property
    def mcp_requests(self) -> list[Recorded]:
        return [r for r in self.requests if r.url.path == "/mcp"]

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
            raise httpx.ConnectError("The pretend Apollo can't be reached.", request=request)
        if request.url.host != "mcp.apollo.io":
            return httpx.Response(404, text="Not found")
        match request.method, request.url.path:
            case "GET", "/.well-known/oauth-protected-resource" | (
                "/.well-known/oauth-protected-resource/mcp"
            ):
                return httpx.Response(200, json=_resource_metadata())
            case "GET", "/.well-known/oauth-authorization-server":
                return httpx.Response(200, json=_server_metadata())
            case "POST", "/api/v1/oauth/applications/register_oauth_client":
                return self._register(body)
            case "POST", "/api/v1/oauth/token":
                return self._token(form)
            case "POST", "/api/v1/oauth/revoke":
                with self._lock:
                    self._dead.add(form.get("token", ""))
                return httpx.Response(200, json={})
            case "POST", "/mcp":
                if self.bulk_match_hold is not None and _calls(body, BULK_MATCH):
                    await self.bulk_match_hold.reach()
                answered = self._mcp(request.headers, body)
                if self._cut_off(body):
                    raise httpx.ReadError("The pretend Apollo dropped the connection.")
                if self._failing_on_its_side(body):
                    return httpx.Response(502, text="Bad gateway")
                return answered
            case _:
                return httpx.Response(404, text="Not found")

    def _register(self, body: Json) -> httpx.Response:
        given: list[object] = body.get("redirect_uris") or []
        redirect_uris = tuple(str(uri) for uri in given)
        if not redirect_uris or body.get("token_endpoint_auth_method") != "none":
            return httpx.Response(400, json={"error": "invalid_client_metadata"})
        client_id = f"apollo-client-{next(self._client_ids)}"
        with self._lock:
            self._clients[client_id] = redirect_uris
        return httpx.Response(
            201,
            json={
                "client_id": client_id,
                "client_id_issued_at": int(self._clock().timestamp()),
                "redirect_uris": list(redirect_uris),
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
            },
        )

    def _token(self, form: dict[str, str]) -> httpx.Response:
        if form.get("client_id") not in self._clients:
            return _refused("invalid_client", 401)
        if form.get("resource") != MCP_URL:
            return _refused("invalid_target")
        if form.get("grant_type") == "refresh_token":
            return self._refresh(form)
        with self._lock:
            code = self._codes.pop(form.get("code", ""), None)
        verifier = form.get("code_verifier", "")
        if (
            code is None
            or code.client_id != form["client_id"]
            or code.redirect_uri != form.get("redirect_uri")
            or _challenge(verifier) != code.challenge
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
        """New tokens for `grant`, as Apollo's answer names them. Called under the lock."""
        serial = next(self._token_ids)
        access, refresh = f"apollo-access-{serial}", f"apollo-refresh-{serial}"
        self._tokens[access] = _Access(grant, self._clock() + TOKEN_LIFE)
        self._refresh_tokens[refresh] = grant
        return {
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": int(TOKEN_LIFE.total_seconds()),
            "refresh_token": refresh,
            "scope": " ".join(grant.scopes),
            "created_at": int(self._clock().timestamp()),
        }

    def _mcp(self, headers: httpx.Headers, body: Json) -> httpx.Response:
        token = headers.get("authorization", "").removeprefix("Bearer ")
        with self._lock:
            access = self._tokens.get(token)
            dead = token in self._dead
        if access is None or dead or self._clock() >= access.expires_at:
            return httpx.Response(
                401,
                json={"error": "Unauthorized: Missing or invalid Authorization header"},
                headers={
                    "WWW-Authenticate": 'Bearer realm="Apollo.io", resource_metadata='
                    f'"{ISSUER}/.well-known/oauth-protected-resource"'
                },
            )
        method = body.get("method")
        if method == "initialize":
            session = f"session-{next(self._ids)}"
            self._sessions.add(session)
            result = {
                "protocolVersion": body["params"]["protocolVersion"],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "apollo-mcp", "version": "1.0.0"},
            }
            return self._rpc(body["id"], result, {"Mcp-Session-Id": session})
        if headers.get("mcp-session-id") not in self._sessions:
            return httpx.Response(400, json={"error": "No valid session"})
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            tools = [{"name": name, "inputSchema": {"type": "object"}} for name in self._tools()]
            return self._rpc(body["id"], {"tools": tools})
        if method == "tools/call":
            name = str(body["params"]["name"])
            if name not in self._tools():
                error = {"code": -32602, "message": f"Unknown tool: {name}"}
                return self._rpc_error(body["id"], error)
            if name in self._failures:
                failed = {"content": [{"type": "text", "text": self._failures[name]}]}
                return self._rpc(body["id"], {**failed, "isError": True})
            answer = self._profile(access.grant.user) if name == ALLOWED[-1] else None
            arguments = dict(body["params"].get("arguments") or {})
            if name == PEOPLE_SEARCH and name not in self._answers:
                answer = self._people_search(arguments)
            if name == BULK_MATCH and name not in self._answers:
                answer = self._bulk_match(arguments)
                if answer is None:
                    failed = {"content": [{"type": "text", "text": OUT_OF_CREDITS}]}
                    return self._rpc(body["id"], {**failed, "isError": True})
            if name == CREDIT_USAGE and name not in self._answers:
                answer = self._credit_usage()
            answer = answer or self._answers.get(name, {})
            return self._rpc(
                body["id"], {"content": [{"type": "text", "text": json.dumps(answer)}]}
            )
        return self._rpc_error(body.get("id"), {"code": -32601, "message": "Method not found"})

    def _tools(self) -> tuple[str, ...]:
        return ALLOWED + NEVER_CALLED

    def _people_search(self, arguments: Json) -> Json:
        matching = [p for p in self._people if _matches(p, arguments)]
        per_page = min(int(arguments.get("per_page") or 10), 100)
        page = int(arguments.get("page") or 1)
        shown = matching[(page - 1) * per_page : page * per_page] if page <= 500 else []
        return {"total_entries": len(matching), "people": [person.found() for person in shown]}

    def _cut_off(self, body: Json) -> bool:
        if not _calls(body, BULK_MATCH) or self._cut_off_after is None:
            return False
        if len(self.bulk_matches) <= self._cut_off_after:
            return False
        self._cut_off_after = None
        return True

    def _failing_on_its_side(self, body: Json) -> bool:
        if not _calls(body, BULK_MATCH) or self._fails_after is None:
            return False
        if len(self.bulk_matches) <= self._fails_after:
            return False
        self._fails_after = None
        return True

    def _bulk_match(self, arguments: Json) -> Json | None:
        """Bulk match's answer, spending credits; None when the credits left don't cover it."""
        details: list[Json] = list(arguments.get("details") or [])[:10]
        found = [self._person(detail) for detail in details]
        cost = float(sum(1 for person in found if person is not None and person.email))
        if cost > self.credits:
            return None
        self.credits -= cost
        answer: Json = {
            "status": "success",
            "total_requested_enrichments": len(details),
            "unique_enriched_records": sum(1 for person in found if person is not None),
            "missing_records": sum(1 for person in found if person is None),
            "matches": [None if person is None else person.matched() for person in found],
        }
        if self.reports_credits:
            answer["credits_consumed"] = cost
        return answer

    def _person(self, detail: Json) -> ApolloPerson | None:
        for person in self._people:
            if detail.get("id"):
                if detail["id"] == person.person_id:
                    return person
            elif (detail.get("first_name"), detail.get("last_name")) == (
                person.first_name,
                person.last_name,
            ) and person.domain in (detail.get("domain"), detail.get("organization_name")):
                return person
        return None

    def _credit_usage(self) -> Json:
        def credit(limit: float, left: float) -> Json:
            return {"limit": limit, "consumed": limit - left, "left_over": left}

        return {
            "credit_usage_stats": {
                "lead_credit": credit(self.credits_limit, self.credits),
                "direct_dial_credit": credit(1000, 880),
                "export_credit": credit(5000, 4750),
            },
            "current_credit_cycle": {
                "start_date": "2026-10-01T00:00:00.000Z",
                "end_date": "2026-11-01T00:00:00.000Z",
            },
        }

    def _profile(self, user: ApolloUser) -> Json:
        first, _, last = user.name.partition(" ")
        return {
            "is_logged_in": True,
            "user": {
                "id": user.user_id,
                "team_id": user.team_id,
                "email": user.email,
                "name": user.name,
                "first_name": first,
                "last_name": last,
            },
            "team": {"id": user.team_id, "name": user.team_name},
        }

    def _rpc(
        self, id_: object, result: Json, headers: dict[str, str] | None = None
    ) -> httpx.Response:
        return self._answer({"jsonrpc": "2.0", "id": id_, "result": result}, headers or {})

    def _rpc_error(self, id_: object, error: Json) -> httpx.Response:
        return self._answer({"jsonrpc": "2.0", "id": id_, "error": error}, {})

    def _answer(self, message: Json, headers: dict[str, str]) -> httpx.Response:
        if not self.streams:
            return httpx.Response(200, json=message, headers=headers)
        # A server may say other things on the stream first: a notification the client skips.
        progress: Json = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {}}
        stream = f"event: message\ndata: {json.dumps(progress)}\n\n"
        stream += f"event: message\nid: 1\ndata: {json.dumps(message)}\n\n"
        return httpx.Response(
            200,
            content=stream.encode(),
            headers={**headers, "content-type": "text/event-stream"},
        )


def _calls(body: Json, tool: str) -> bool:
    return body.get("method") == "tools/call" and body["params"].get("name") == tool


def _matches(person: ApolloPerson, filters: Json) -> bool:
    def any_in(name: str, value: str) -> bool:
        given: list[object] = list(filters.get(name) or [])
        wanted = [str(want).lower().split() for want in given]
        return not wanted or any(all(w in value.lower() for w in want) for want in wanted)

    place = f"{person.city}, {person.state}, {person.country}"
    # Apollo wants both ends of a range ("each range ... the upper and lower numbers ...
    # separated only by a comma") and ignores what it can't read, so "200," filters nothing.
    given: list[str] = list(filters.get("organization_num_employees_ranges") or [])
    sizes = [size for size in given if re.fullmatch(r"\d+,\d+", size)]
    keywords = str(filters.get("q_keywords") or "").lower()
    seniorities: list[str] = list(filters.get("person_seniorities") or [])
    domains: list[str] = list(filters.get("q_organization_domains_list") or [])
    return (
        any_in("person_titles", person.title)
        and (not seniorities or person.seniority in seniorities)
        and any_in("person_locations", place)
        and any_in("organization_locations", place)
        and (not sizes or any(_in_range(person.employees, size) for size in sizes))
        and (not domains or person.domain in domains)
        and keywords in f"{person.title} {person.company} {person.industry}".lower()
    )


def _in_range(employees: int, size: str) -> bool:
    low, _, high = size.partition(",")
    return int(low) <= employees <= int(high)


def _resource_metadata() -> Json:
    return {
        "resource": MCP_URL,
        "authorization_servers": [ISSUER],
        "scopes_supported": list(_SCOPES),
        "bearer_methods_supported": ["header"],
    }


def _server_metadata() -> Json:
    return {
        "issuer": ISSUER,
        "authorization_endpoint": ISSUER + AUTHORIZE_PATH,
        "token_endpoint": ISSUER + TOKEN_PATH,
        "revocation_endpoint": ISSUER + REVOKE_PATH,
        "registration_endpoint": ISSUER + REGISTER_PATH,
        "scopes_supported": list(_SCOPES),
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token", "client_credentials"],
        "token_endpoint_auth_methods_supported": [
            "client_secret_basic",
            "client_secret_post",
            "none",
        ],
        "code_challenge_methods_supported": ["S256"],
    }


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _refused(error: str, status: int = 400) -> httpx.Response:
    return httpx.Response(status, json={"error": error, "error_description": error})
