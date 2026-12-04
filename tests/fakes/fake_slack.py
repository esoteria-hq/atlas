"""Scripted fake of Slack's sign-in and Web API, served to the engine's HTTP client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Slack provider
is built on it (`fake.provider()`), and `fake.requests` records every request in order, whatever
host it went to.

    fake = FakeSlack(clock)                                           # the engine's clock
    acme = SlackWorkspace("T1", "Acme", "acme")                       # acme.slack.com
    priya = SlackMember("U1", "priya@acme.com", real_name="Priya Rao", display_name="Priya")
    fake.accept_code("code-1", acme, priya)                           # Slack's page's code

Slack answers as it does: every Web API answer is HTTP 200 with `ok` true or false and an `error`
code (`invalid_code`, `invalid_auth`, `token_expired`, …). `oauth.v2.access` takes the client's
ID and secret by HTTP Basic. Its code exchange nests the rep's token under `authed_user` with
token rotation on, and refuses a code it wasn't given, given twice, or sent without a return
address. Rotation: an access token lasts 12 hours on the fake clock (`token_expired` after), and
`grant_type=refresh_token` answers a new access token and a new refresh token, flat (under
`authed_user` with `fake.refreshes_nested`); each refresh token works once, and one used already
answers `invalid_refresh_token` (`fake.refreshes`).

Esoteria's desktop app (`DESKTOP_CLIENT_ID`) is a public client with PKCE on: its code
(`fake.accept_desktop_code(code, workspace, member, challenge=)`, the page's `code_challenge`) is
exchanged with the client ID in the form, no secret and no HTTP Basic, and a `code_verifier`
whose S256 is that challenge (any verifier at all with `challenge=None`, for a code scripted
before the page opens); a secret sent is refused (`invalid_client`). With token rotation
off, as Esoteria's app has it, its token never expires and has no refresh token; `rotates=True`
answers as an app with rotation on, whose refresh tokens refresh by the client ID alone.

`fake.install(workspace, member)` installs the user's own app, made from Atlas's manifest with
token rotation off, and gives the User OAuth Token Slack shows on its OAuth & Permissions page
(`xoxp-`): it never expires and has no refresh token.

A token opens `auth.test`, `auth.revoke` (which kills it: `fake.revoked`), and the reading
methods over its workspace's people, channels, messages and files (`fake.content(workspace)`; see
`tests/fakes/slack_content.py`), as its member sees them; files.slack.com serves the workspace's
files to it (with no token, or an expired one, Slack's files host redirects to its sign-in).
`fake.expire_access(...)` makes Slack refuse a member's access tokens so far (`token_expired`).
`fake.refuse(member_id, error)` makes every call with the tokens of the member's sign-ins so far,
refreshed ones too, answer `error` (`token_revoked`, `account_inactive`, `invalid_auth`, …),
while signing in again works; `fake.refuse_refreshes(member_id, error)` refuses refreshing them.

`chat.postMessage` posts as the token's member (`slack_content.SlackContent.post`), keeping its
text as Slack does (escaped, bare addresses linked), the message's ts made from the fake clock's
second and a serial (`1791558000.000001`); with `fake.post_hold` set, a post waits there until
the test releases it. Files are shared through the three-step
upload, `fake.uploads` (`tests/fakes/slack_uploads.py`), whose completion posts the same way.

For one Web API method: `fake.fail(method, error, **fields)` answers `ok: false` with `error` (and
`fields`, such as `needed=` for `missing_scope`); `fake.busy(method, times, retry_after=)` answers
the next `times` calls HTTP 429 with `ratelimited` (and `Retry-After` when given);
`fake.time_out(method)` never answers; `fake.drop(method)` does what the call asks and then drops
the connection before answering; `fake.answer_again(method)` ends each of those;
`fake.warn(method, warning)` adds a `warning` to each `ok` answer. `fake.searches(workspace)`
gives the search queries the engine sent there.

A sign-in without the scope a method needs (`reactions:write` for `reactions.add` and
`reactions.remove`, `users.profile:write` for `users.profile.set`; `accept_code(..., scopes=)`)
is answered `missing_scope` with `needed`, as Slack does.

`fake.throttle()` answers as Slack answers an app it hasn't listed: `conversations.history` and
`conversations.replies` give at most 15 messages a page, and each takes one call a minute per
workspace on the fake clock; another within the minute is HTTP 429 with `Retry-After` saying how
many seconds are left.
"""

import asyncio
import base64
import hashlib
import itertools
import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl

import httpx

from atlas.integrations.providers import Provider
from atlas.integrations.slack import SLACK_SCOPES, slack_app
from tests.fakes.fake_openai import Hold
from tests.fakes.slack_content import SlackContent as SlackContent
from tests.fakes.slack_content import SlackMember as SlackMember
from tests.fakes.slack_content import SlackWorkspace as SlackWorkspace
from tests.fakes.slack_uploads import UPLOAD_PATH, SlackUploads

type Json = dict[str, Any]

CLIENT_ID = "1111.2222"
CLIENT_SECRET = "slack-client-secret"
# Esoteria's desktop app's client ID, which the Mac download carries; it has no secret.
DESKTOP_CLIENT_ID = "1111.desktop"
_API = "/api/"
_TOKEN_LIFE = timedelta(hours=12)
# What Slack allows an app it hasn't listed (since 2025-05-29), per workspace.
_THROTTLED = ("conversations.history", "conversations.replies")
_THROTTLED_PAGE = 15
_THROTTLED_EVERY = timedelta(minutes=1)
# The user scope a method Slack refuses without (`missing_scope`, naming it as `needed`).
_NEEDS_SCOPE = {
    "reactions.add": "reactions:write",
    "reactions.remove": "reactions:write",
    "users.profile.set": "users.profile:write",
}


@dataclass(frozen=True)
class Recorded:
    method: str
    url: httpx.URL
    headers: httpx.Headers
    form: dict[str, str] = field(default_factory=dict[str, str])
    # The workspace the request's token is for; empty when it is for none.
    team_id: str = ""


@dataclass(frozen=True)
class _Grant:
    """One sign-in: what every token it gives, refreshed ones too, stands for."""

    workspace: SlackWorkspace
    member: SlackMember
    scopes: tuple[str, ...]
    sign_in: int


@dataclass(frozen=True)
class _DesktopCode:
    """A code Slack's page gave Esoteria's desktop app: its sign-in, the PKCE challenge the page
    was opened with (None: any verifier will do), and whether the app rotates tokens."""

    grant: _Grant
    challenge: str | None
    rotates: bool


@dataclass(frozen=True)
class _Access:
    grant: _Grant
    # None for a token that never expires (an app with token rotation off).
    expires_at: datetime | None


class FakeSlack(httpx.AsyncBaseTransport):
    """Slack's OAuth v2 exchange and refresh, and the Web API methods a sign-in uses."""

    def __init__(self, clock: Callable[[], datetime]) -> None:
        self.requests: list[Recorded] = []
        # Answer a refresh with the tokens under `authed_user`, as the code exchange does.
        self.refreshes_nested = False
        self._clock = clock
        self._codes: dict[str, _Grant] = {}
        self._desktop_codes: dict[str, _DesktopCode] = {}
        self._tokens: dict[str, _Access] = {}
        self._refresh_tokens: dict[str, _Grant] = {}
        self._dead: set[str] = set()
        self._refused: dict[_Grant, str] = {}
        self._refused_refreshes: dict[_Grant, str] = {}
        self._contents: dict[str, SlackContent] = {}
        self._failures: dict[str, Json] = {}
        self._busy: dict[str, tuple[int, int | None]] = {}
        self._timing_out: set[str] = set()
        self._dropping: set[str] = set()
        self._warnings: dict[str, str] = {}
        self._posts = itertools.count(1)
        self.post_hold: Hold | None = None
        self.uploads = SlackUploads()
        self._throttled = False
        # When each workspace last had each throttled method answered.
        self._answered: dict[tuple[str, str], datetime] = {}
        self._ids = itertools.count(1)
        self._sign_ins = itertools.count(1)
        self._lock = threading.Lock()

    def provider(self) -> Provider:
        """The engine's Slack provider: the fake's OAuth client, on this transport."""
        return Provider(slack_app(CLIENT_ID, CLIENT_SECRET), httpx.AsyncClient(transport=self))

    def accept_code(
        self,
        code: str,
        workspace: SlackWorkspace,
        member: SlackMember,
        *,
        scopes: list[str] | None = None,
    ) -> None:
        """Slack's page hands the rep's browser `code` for `member` signing in to `workspace`."""
        granted = tuple(scopes if scopes is not None else SLACK_SCOPES)
        with self._lock:
            self._codes[code] = _Grant(workspace, member, granted, next(self._sign_ins))

    def accept_desktop_code(
        self,
        code: str,
        workspace: SlackWorkspace,
        member: SlackMember,
        *,
        challenge: str | None,
        rotates: bool = False,
    ) -> None:
        """Slack's page, opened by Esoteria's desktop app with the PKCE `challenge`, hands the
        browser `code` for `member` signing in to `workspace`."""
        with self._lock:
            grant = _Grant(workspace, member, SLACK_SCOPES, next(self._sign_ins))
            self._desktop_codes[code] = _DesktopCode(grant, challenge, rotates)

    def install(
        self, workspace: SlackWorkspace, member: SlackMember, *, scopes: list[str] | None = None
    ) -> str:
        """`member` installs their own app to `workspace`: the User OAuth Token Slack shows."""
        granted = tuple(scopes if scopes is not None else SLACK_SCOPES)
        with self._lock:
            token = f"xoxp-{next(self._ids)}-{member.member_id}-own"
            self._tokens[token] = _Access(
                _Grant(workspace, member, granted, next(self._sign_ins)), None
            )
        return token

    def content(self, workspace: SlackWorkspace) -> SlackContent:
        """What `workspace` holds: its people, channels and messages."""
        return self._contents.setdefault(workspace.team_id, SlackContent(workspace))

    def fail(self, method: str, error: str, **fields: str) -> None:
        """Slack answers every call to `method` from now on with `ok: false` and `error`."""
        self._failures[method] = {"ok": False, "error": error, **fields}

    def busy(self, method: str, times: int, *, retry_after: int | None = None) -> None:
        """Slack answers the next `times` calls to `method` with HTTP 429, `ratelimited`."""
        self._busy[method] = (times, retry_after)

    def time_out(self, method: str) -> None:
        """Slack never answers a call to `method`."""
        self._timing_out.add(method)

    def drop(self, method: str) -> None:
        """Slack does what each call to `method` asks, then the connection drops before its
        answer arrives."""
        self._dropping.add(method)

    def answer_again(self, method: str) -> None:
        """Slack answers `method` as it should again: no failure, time-out or drop."""
        self._failures.pop(method, None)
        self._timing_out.discard(method)
        self._dropping.discard(method)

    def warn(self, method: str, warning: str) -> None:
        """Slack's `ok` answers to `method` carry `warning`."""
        self._warnings[method] = warning

    def throttle(self) -> None:
        """Slack limits history and replies as it does for an app it hasn't listed."""
        self._throttled = True

    def searches(self, workspace: SlackWorkspace) -> list[str]:
        """The search queries the engine sent to `workspace`, in order."""
        return [
            r.form.get("query", "")
            for r in self.calls("search.messages")
            if r.team_id == workspace.team_id
        ]

    def expire_access(self, member_id: str) -> None:
        """Slack refuses every access token it gave `member_id` from now on."""
        with self._lock:
            self._dead |= {
                token for token, a in self._tokens.items() if a.grant.member.member_id == member_id
            }

    def refuse(self, member_id: str, error: str) -> None:
        """Slack answers `error` to every Web API call with the tokens of `member_id`'s sign-ins
        so far, those a refresh gives too: the rep left, was deactivated, or their admin removed
        Atlas. Signing in again gets tokens that work."""
        with self._lock:
            self._refused |= dict.fromkeys(self._sign_ins_of(member_id), error)

    def refuse_refreshes(self, member_id: str, error: str = "invalid_refresh_token") -> None:
        """Slack answers `error` to every refresh of the tokens of `member_id`'s sign-ins so far."""
        with self._lock:
            self._refused_refreshes |= dict.fromkeys(self._sign_ins_of(member_id), error)

    def _sign_ins_of(self, member_id: str) -> set[_Grant]:
        """Every sign-in of `member_id` that gave tokens. Called under the lock."""
        grants = {access.grant for access in self._tokens.values()}
        return {grant for grant in grants if grant.member.member_id == member_id}

    @property
    def refreshes(self) -> list[Recorded]:
        """Every refresh the engine asked for, in order."""
        return [r for r in self.calls("oauth.v2.access") if "grant_type" in r.form]

    @property
    def revoked(self) -> list[str]:
        """The tokens the engine signed out with `auth.revoke`, in order."""
        return [_bearer(r.headers) for r in self.requests if r.url.path == f"{_API}auth.revoke"]

    def calls(self, method: str) -> list[Recorded]:
        """Every request the engine made to the Web API `method` (`auth.test`), in order."""
        return [r for r in self.requests if r.url.path == f"{_API}{method}"]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        kind = request.headers.get("content-type", "")
        form = dict(parse_qsl(content.decode())) if "form-urlencoded" in kind else {}
        token = _bearer(request.headers)
        with self._lock:
            access = self._tokens.get(token)
        team = access.grant.workspace.team_id if access else ""
        self.requests.append(Recorded(request.method, request.url, request.headers, form, team))
        if request.url.path.startswith(UPLOAD_PATH):
            return self.uploads.upload(request, content)
        if request.url.host == "files.slack.com":
            return self._download(request.url.path, access)
        if request.url.host != "slack.com" or not request.url.path.startswith(_API):
            return httpx.Response(404, text="Not found")
        method = request.url.path.removeprefix(_API)
        params = {**dict(request.url.params), **form}
        if method == "oauth.v2.access":
            return await self._oauth(request.headers, params)
        with self._lock:
            dead = token in self._dead
            refusal = self._refused.get(access.grant) if access else None
        if access is None:
            return _not_ok("not_authed" if not token else "invalid_auth")
        if refusal:
            return _not_ok(refusal)
        if dead or _expired(access, self._clock()):
            return _not_ok("token_expired")
        grant = access.grant
        needed = _NEEDS_SCOPE.get(method)
        if needed is not None and needed not in grant.scopes:
            return httpx.Response(
                200, json={"ok": False, "error": "missing_scope", "needed": needed}
            )
        match method:
            case "auth.test":
                return self._auth_test(grant)
            case "auth.revoke":
                with self._lock:
                    self._dead.add(token)
                return _ok({"revoked": True})
            case "chat.postMessage" if self.post_hold is not None:
                await self.post_hold.reach()
                return self._read(request, grant, method, params)
            case _:
                return self._read(request, grant, method, params)

    def _read(
        self, request: httpx.Request, grant: _Grant, method: str, params: dict[str, str]
    ) -> httpx.Response:
        """A Web API method over the grant's workspace, unless the test made it fail."""
        if method in self._timing_out:
            raise httpx.ReadTimeout("The pretend Slack never answered.", request=request)
        times, retry_after = self._busy.get(method, (0, None))
        if times > 0:
            self._busy[method] = (times - 1, retry_after)
            headers = {} if retry_after is None else {"Retry-After": str(retry_after)}
            return httpx.Response(429, json={"ok": False, "error": "ratelimited"}, headers=headers)
        if method in self._failures:
            return httpx.Response(200, json=self._failures[method])
        if self._throttled and method in _THROTTLED:
            wait = self._throttled_wait(grant.workspace, method)
            if wait:
                headers = {"Retry-After": str(wait)}
                return httpx.Response(
                    429, json={"ok": False, "error": "ratelimited"}, headers=headers
                )
            limit = min(int(params.get("limit") or 100), _THROTTLED_PAGE)
            params = {**params, "limit": str(limit)}
        content = self.content(grant.workspace)
        if method == "chat.postMessage":
            body = content.post(grant.member, params, self._next_ts())
        elif method == "files.getUploadURLExternal":
            body = self.uploads.upload_url(params)
        elif method == "files.completeUploadExternal":
            body = self.uploads.complete(content, grant.member, params, self._next_ts())
        else:
            body = content.answer(grant.member, method, params)
        if body is None:
            return _not_ok("unknown_method")
        if method in self._dropping:
            raise httpx.RemoteProtocolError(
                "Server disconnected without sending a response.", request=request
            )
        if body.get("ok") and method in self._warnings:
            body["warning"] = self._warnings[method]
        return httpx.Response(200, json=body)

    def _next_ts(self) -> str:
        """A new message's ts: the fake clock's second and a serial."""
        return f"{int(self._clock().timestamp())}.{next(self._posts):06d}"

    def _download(self, path: str, access: _Access | None) -> httpx.Response:
        """A file's bytes from Slack's files host, to a token for its workspace; anyone else is
        sent to Slack's sign-in page, as Slack does."""
        if access is None or _expired(access, self._clock()):
            return httpx.Response(302, headers={"location": "https://slack.com/signin"})
        file = self.content(access.grant.workspace).download(path)
        if file is None or file.external:
            return httpx.Response(404, text="Not found")
        return httpx.Response(200, content=file.content, headers={"content-type": file.mimetype})

    def _throttled_wait(self, workspace: SlackWorkspace, method: str) -> int:
        """How many seconds the workspace must wait before `method` answers again; 0 when it
        answers now, which starts its next minute."""
        key, now = (workspace.team_id, method), self._clock()
        last = self._answered.get(key)
        if last is not None and now - last < _THROTTLED_EVERY:
            return math.ceil((_THROTTLED_EVERY - (now - last)).total_seconds())
        self._answered[key] = now
        return 0

    async def _oauth(self, headers: httpx.Headers, params: dict[str, str]) -> httpx.Response:
        if "authorization" not in headers and params.get("client_id") == DESKTOP_CLIENT_ID:
            return await self._desktop_oauth(params)
        expected = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
        if headers.get("authorization") != f"Basic {expected}":
            return _not_ok("invalid_client_id")
        if params.get("grant_type") == "refresh_token":
            return await self._refresh(params.get("refresh_token", ""))
        return self._exchange(params)

    def _exchange(self, params: dict[str, str]) -> httpx.Response:
        with self._lock:
            grant = self._codes.pop(params.get("code", ""), None)
            if grant is None:
                return _not_ok("invalid_code")
            if not params.get("redirect_uri"):
                return _not_ok("bad_redirect_uri")
            token = self._issue(grant)
        team = grant.workspace
        return _ok(
            {
                "app_id": "A0ATLAS",
                "authed_user": {"id": grant.member.member_id, **token},
                "team": {"id": team.team_id, "name": team.name},
                "enterprise": None,
                "is_enterprise_install": False,
            }
        )

    async def _desktop_oauth(self, params: dict[str, str]) -> httpx.Response:
        """Esoteria's desktop app, a public client: no secret, and PKCE's verifier for a code."""
        if "client_secret" in params:
            return _not_ok("invalid_client")
        if params.get("grant_type") == "refresh_token":
            return await self._refresh(params.get("refresh_token", ""))
        with self._lock:
            given = self._desktop_codes.pop(params.get("code", ""), None)
            if given is None:
                return _not_ok("invalid_code")
            if not params.get("redirect_uri"):
                return _not_ok("bad_redirect_uri")
            verifier = params.get("code_verifier", "")
            if not verifier or given.challenge not in (None, _s256(verifier)):
                return _not_ok("invalid_code_verifier")
            grant = given.grant
            token = self._issue(grant) if given.rotates else self._lasting(grant)
        return _ok({"app_id": "A0DESKTOP", "authed_user": {"id": grant.member.member_id, **token}})

    def _lasting(self, grant: _Grant) -> Json:
        """A token of an app with rotation off: no refresh token, never expiring. Called under
        the lock."""
        access = f"xoxp-{next(self._ids)}-{grant.member.member_id}-desktop"
        self._tokens[access] = _Access(grant, None)
        return {"scope": ",".join(grant.scopes), "access_token": access, "token_type": "user"}

    async def _refresh(self, refresh_token: str) -> httpx.Response:
        with self._lock:
            grant = self._refresh_tokens.get(refresh_token)
            if grant is None:
                return _not_ok("invalid_refresh_token")
            if refusal := self._refused_refreshes.get(grant):
                return _not_ok(refusal)
            del self._refresh_tokens[refresh_token]
            token = self._issue(grant)
        # Slack takes a moment to answer, so another refresh can arrive meanwhile.
        await asyncio.sleep(0)
        if self.refreshes_nested:
            token = {"authed_user": {"id": grant.member.member_id, **token}}
        return _ok({"app_id": "A0ATLAS", "team": {"id": grant.workspace.team_id}, **token})

    def _issue(self, grant: _Grant) -> Json:
        """New tokens for `grant`, as Slack's answer names them. Called under the lock."""
        serial = next(self._ids)
        access, refresh = f"xoxe.xoxp-1-{serial}", f"xoxe-1-refresh-{serial}"
        self._tokens[access] = _Access(grant, self._clock() + _TOKEN_LIFE)
        self._refresh_tokens[refresh] = grant
        return {
            "scope": ",".join(grant.scopes),
            "access_token": access,
            "token_type": "user",
            "refresh_token": refresh,
            "expires_in": int(_TOKEN_LIFE.total_seconds()),
        }

    def _auth_test(self, grant: _Grant) -> httpx.Response:
        team = grant.workspace
        return _ok(
            {
                "url": f"https://{team.domain}.slack.com/",
                "team": team.name,
                "user": grant.member.handle,
                "team_id": team.team_id,
                "user_id": grant.member.member_id,
            }
        )


def _expired(access: _Access, now: datetime) -> bool:
    return access.expires_at is not None and now >= access.expires_at


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _bearer(headers: httpx.Headers) -> str:
    return headers.get("authorization", "").removeprefix("Bearer ")


def _ok(body: Json) -> httpx.Response:
    return httpx.Response(200, json={"ok": True, **body})


def _not_ok(error: str) -> httpx.Response:
    return httpx.Response(200, json={"ok": False, "error": error})
