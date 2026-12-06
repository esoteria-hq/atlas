"""Scripted fake of Link's sign-in (login.link.com) and API (api.link.com), served to the engine's
HTTP client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Link provider is
built on it (`fake.provider()`, with Esoteria's Link client and publishable key in the key file,
or without them when made `FakeLink(clock, app=False)`), and `fake.requests` records every request
in order (method, host, path, query, JSON or form body, the token it carried).

    fake = FakeLink(clock)
    fake.add_user(MAYA)                                     # a Link user, their limits and cards
    returned = fake.returned(consent_url, MAYA)             # code and state
    fake.allow(spend_request_id)                            # the user taps Allow on their phone
    fake.deny(spend_request_id)

Sign-in: the page at `AUTHORIZE_URL` takes Esoteria's publishable key as `key`, its `client_id`,
`response_type=code`, both scopes, a return address, a state and an S256 PKCE challenge, and sends
the browser back with a code good once (the user may grant fewer scopes:
`returned(..., scopes=...)`). The token endpoint, asked with the publishable key as its bearer
and Esoteria's client id and secret in the form, exchanges the code (with the PKCE verifier) for
an hour's `liwltoken_` access token and a refresh token; each refresh token works once.

The API answers only with a live token: `GET /userinfo` (the user, their limits in cents, null
for none), `GET /payment-details` (their cards), `POST /spend_requests` (the fields Link takes;
`context` must be at least 100 characters; the same `idempotency_key` answers the same request
again; it starts `pending_approval`), `GET /spend_requests/{id}` (with `include=card` once allowed:
the one-time card, `TEST_CARD`), `POST /spend_requests/{id}/cancel`. A request still waiting 30
minutes after it was made, on the fake's clock, is `expired`. `fake.refuse_next(path, status,
message)` answers the next request to a path so, in Link's error shape."""

import base64
import hashlib
import itertools
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

import httpx

from atlas.integrations.link import link_app
from atlas.integrations.providers import Provider
from atlas.integrations.tokens import Tokens

type Json = dict[str, Any]

AUTHORIZE_URL = "https://login.link.com/auth"
LOGIN_HOST = "login.link.com"
API_HOST = "api.link.com"
CLIENT_ID = "esoteria-link-client"
CLIENT_SECRET = "link-secret"
PUBLISHABLE_KEY = "pk_test_fakeeria"
SCOPES = "payment_methods.agentic userinfo:read"
TOKEN_LIFE = timedelta(hours=1)
APPROVAL_WINDOW = timedelta(minutes=30)
# Link's test card, as its docs give it, and a security code nothing else in a test holds.
TEST_CARD_NUMBER = "4000009990001984"
TEST_CARD_CVC = "8613"


def holds_test_card(words: str) -> bool:
    """Whether `words` show the test card: its number, spaces and dashes aside, or its security
    code as a token of its own. Four digits in a row turn up inside ids and times (`…a8613f…`,
    `17986136…`), so a bare substring check fails a test by chance."""
    digits = re.sub(r"[\s-]", "", words)
    security_code = re.compile(rf"(?<![0-9A-Za-z]){TEST_CARD_CVC}(?![0-9A-Za-z])")
    return TEST_CARD_NUMBER in digits or bool(security_code.search(words))


@dataclass(frozen=True)
class LinkCard:
    id: str
    brand: str
    last4: str
    nickname: str = ""
    is_default: bool = False


@dataclass(frozen=True)
class LinkUser:
    id: str
    email: str
    name: str
    cards: tuple[LinkCard, ...]
    # In US cents; None: no limit.
    per_transaction: int | None = 50_000
    daily: int | None = 50_000
    daily_used: int = 0
    thirty_day: int | None = 2_000_000
    thirty_day_used: int = 0


@dataclass(frozen=True)
class Recorded:
    method: str
    host: str
    path: str
    query: dict[str, str]
    body: Json | None
    token: str


@dataclass
class SpendRequest:
    id: str
    user: str
    asked: Json
    made_at: datetime
    status: str = "pending_approval"
    details: Json | None = None
    paid: list[str] = field(default_factory=list[str])


class FakeLink(httpx.AsyncBaseTransport):
    def __init__(self, clock: Callable[[], datetime], *, app: bool = True) -> None:
        self.requests: list[Recorded] = []
        self.down = False
        self._app = app
        self._clock = clock
        self._users: dict[str, LinkUser] = {}
        self._codes: dict[str, tuple[str, str, str]] = {}
        self._tokens: dict[str, tuple[str, datetime]] = {}
        self._refresh_tokens: dict[str, str] = {}
        self.spend_requests: dict[str, SpendRequest] = {}
        self._by_key: dict[str, str] = {}
        self._refusals: dict[str, tuple[int, str]] = {}
        self._ids = itertools.count(1)

    def provider(self) -> Provider:
        """The engine's Link provider, on this transport: with Esoteria's Link client, unless the
        fake was made without it."""
        app = (
            link_app(CLIENT_ID, CLIENT_SECRET, PUBLISHABLE_KEY)
            if self._app
            else link_app("", "", "")
        )
        return Provider(app, httpx.AsyncClient(transport=self))

    def add_user(self, user: LinkUser) -> None:
        self._users[user.id] = user

    def returned(self, consent_url: str, user: LinkUser, *, scopes: str = SCOPES) -> dict[str, str]:
        """The user signs in on Link's page and allows `scopes`: the code and state the browser
        comes back with."""
        query = dict(parse_qsl(urlsplit(consent_url).query))
        assert consent_url.startswith(AUTHORIZE_URL + "?"), consent_url
        assert query["key"] == PUBLISHABLE_KEY, query
        assert query["client_id"] == CLIENT_ID, query
        assert query["response_type"] == "code", query
        assert query["code_challenge_method"] == "S256", query
        assert query["scope"] == SCOPES, query
        code = f"code-{next(self._ids)}"
        self._codes[code] = (user.id, query["code_challenge"], scopes)
        return {"code": code, "state": query["state"]}

    def signed_in(self, user: LinkUser, tokens: Tokens) -> None:
        """`user` signed in earlier and Atlas stored `tokens` (a verify run's seed, before this
        fake started): Link takes them as its own."""
        expires = datetime.fromtimestamp(tokens.expires_at or 4_102_444_800.0, UTC)
        self._tokens[tokens.access_token] = (user.id, expires)
        self._refresh_tokens[tokens.refresh_token] = user.id

    def holds(self, spend_request_id: str, user: LinkUser, asked: Json) -> None:
        """A spend request Link already holds for `user`, made now and waiting for their Allow
        (one a verify run's seed names, which Link keeps across the engine's restarts)."""
        made = SpendRequest(spend_request_id, user.id, asked, self._clock())
        self.spend_requests[spend_request_id] = made

    def allow(self, spend_request_id: str) -> None:
        """The user taps Allow in Link."""
        self.spend_requests[spend_request_id].status = "approved"

    def deny(self, spend_request_id: str) -> None:
        self.spend_requests[spend_request_id].status = "denied"

    def set_status(self, spend_request_id: str, status: str, details: Json | None = None) -> None:
        request = self.spend_requests[spend_request_id]
        request.status, request.details = status, details

    def only_spend_request(self) -> SpendRequest:
        [request] = self.spend_requests.values()
        return request

    def refuse_next(self, path: str, status: int, message: str) -> None:
        self._refusals[path] = (status, message)

    def asked(self, method: str, path: str) -> list[Recorded]:
        return [r for r in self.requests if r.method == method and r.path == path]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("Connection refused", request=request)
        body = _body(request)
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        path = request.url.path
        self.requests.append(
            Recorded(request.method, request.url.host, path, dict(request.url.params), body, token)
        )
        if (refusal := self._refusals.pop(path, None)) is not None:
            return _answer(refusal[0], {"error": {"message": refusal[1]}})
        if request.url.host == LOGIN_HOST:
            return self._login(path, body or {}, token)
        return self._api(request.method, path, dict(request.url.params), body or {}, token)

    def _login(self, path: str, form: Json, bearer: str) -> httpx.Response:
        if path == "/auth/revoke":
            self._refresh_tokens.pop(str(form.get("token")), None)
            return _answer(200, {})
        assert path == "/auth/token", path
        if not self._app or bearer != PUBLISHABLE_KEY:
            return _answer(401, {"error": "invalid_client"})
        if (form.get("client_id"), form.get("client_secret")) != (CLIENT_ID, CLIENT_SECRET):
            return _answer(401, {"error": "invalid_client"})
        if form.get("grant_type") == "refresh_token":
            user = self._refresh_tokens.pop(str(form.get("refresh_token")), None)
            if user is None:
                return _answer(400, {"error": "invalid_grant"})
            return _answer(200, self._issue(user, SCOPES))
        found = self._codes.pop(str(form.get("code")), None)
        if found is None:
            return _answer(400, {"error": "invalid_grant"})
        user, challenge, scopes = found
        digest = hashlib.sha256(str(form.get("code_verifier")).encode()).digest()
        if base64.urlsafe_b64encode(digest).decode().rstrip("=") != challenge:
            return _answer(400, {"error": "invalid_grant", "error_description": "PKCE"})
        return _answer(200, self._issue(user, scopes))

    def _issue(self, user: str, scopes: str) -> Json:
        access, refresh = f"liwltoken_{next(self._ids)}", f"liwlrefresh_{next(self._ids)}"
        self._tokens[access] = (user, self._clock() + TOKEN_LIFE)
        self._refresh_tokens[refresh] = user
        return {
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": int(TOKEN_LIFE.total_seconds()),
            "scope": scopes,
            "token_type": "Bearer",
        }

    def _api(self, method: str, path: str, query: Json, body: Json, token: str) -> httpx.Response:
        held = self._tokens.get(token)
        if held is None or held[1] <= self._clock():
            return _answer(401, {"error": {"message": "Invalid token."}})
        user = self._users[held[0]]
        if (method, path) == ("GET", "/userinfo"):
            return _answer(200, _userinfo(user))
        if (method, path) == ("GET", "/payment-details"):
            return _answer(200, {"payment_details": [_card(card) for card in user.cards]})
        if (method, path) == ("POST", "/spend_requests"):
            return self._create(user, body)
        parts = path.strip("/").split("/")
        if len(parts) >= 2 and parts[0] == "spend_requests":
            found = self.spend_requests.get(parts[1])
            if found is None or found.user != user.id:
                return _answer(404, {"error": {"message": "No such spend request."}})
            self._expire(found)
            if method == "POST" and parts[2:] == ["cancel"]:
                if found.status in ("created", "pending_approval", "requires_action", "approved"):
                    found.status = "canceled"
                return _answer(200, _spend(found))
            if method == "GET" and len(parts) == 2:
                return _answer(200, _spend(found, card=query.get("include") == "card"))
        return _answer(404, {"error": {"message": f"No route {method} {path}."}})

    def _create(self, user: LinkUser, body: Json) -> httpx.Response:
        key = str(body.get("idempotency_key") or "")
        if key in self._by_key:
            return _answer(200, _spend(self.spend_requests[self._by_key[key]]))
        for name in ("amount", "currency", "merchant_name", "merchant_url", "context"):
            if not body.get(name):
                return _answer(400, {"error": {"message": f"Missing {name}."}})
        if len(str(body["context"])) < 100:
            return _answer(400, {"error": {"message": "context must be at least 100 characters."}})
        if body.get("payment_details") not in [card.id for card in user.cards]:
            return _answer(400, {"error": {"message": "No such payment method."}})
        made = SpendRequest(f"lsrq_{next(self._ids)}", user.id, body, self._clock())
        self.spend_requests[made.id] = made
        if key:
            self._by_key[key] = made.id
        return _answer(200, _spend(made))

    def _expire(self, request: SpendRequest) -> None:
        waiting = request.status in ("created", "pending_approval", "requires_action")
        if waiting and self._clock() >= request.made_at + APPROVAL_WINDOW:
            request.status = "expired"


def _userinfo(user: LinkUser) -> Json:
    def limit(cap: int | None, used: int) -> Json | None:
        if cap is None:
            return None
        return {"limit": cap, "used": used, "remaining": cap - used}

    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "agent_wallet_spend_limits": {
            "per_transaction": None
            if user.per_transaction is None
            else {"limit": user.per_transaction},
            "daily": limit(user.daily, user.daily_used),
            "thirty_day": limit(user.thirty_day, user.thirty_day_used),
        },
        "agent_wallet_step_up": {"status": "not_required", "action_url": None},
    }


def _card(card: LinkCard) -> Json:
    return {
        "id": card.id,
        "type": "card",
        "is_default": card.is_default,
        "name": card.nickname,
        "nickname": card.nickname,
        "card_details": {
            "brand": card.brand,
            "last4": card.last4,
            "exp_month": 12,
            "exp_year": 2029,
        },
    }


def _spend(request: SpendRequest, *, card: bool = False) -> Json:
    answer: Json = {
        "id": request.id,
        "status": request.status,
        "status_details": request.details,
        "payment_status_details": None,
        "approval_url": f"https://app.link.com/approve/{request.id}",
        "amount": request.asked["amount"],
        "currency": request.asked["currency"],
        "test": request.asked.get("test", False),
    }
    if card and request.status == "approved":
        answer["card"] = {
            "id": f"card_{request.id}",
            "brand": "visa",
            "number": TEST_CARD_NUMBER,
            "cvc": TEST_CARD_CVC,
            "exp_month": 11,
            "exp_year": 2027,
            "billing_address": {
                "name": "Maya Patel",
                "line1": "1 Market St",
                "line2": None,
                "city": "San Francisco",
                "state": "CA",
                "postal_code": "94105",
                "country": "US",
            },
            "valid_until": "2026-10-10T03:00:00Z",
        }
    return answer


def _body(request: httpx.Request) -> Json | None:
    if not request.content:
        return None
    if request.headers.get("content-type", "").startswith("application/json"):
        loaded: Any = json.loads(request.content)
        return cast(Json, loaded) if isinstance(loaded, dict) else {"data": loaded}
    return dict(parse_qsl(request.content.decode()))


def _answer(status: int, body: Json) -> httpx.Response:
    return httpx.Response(status, json=body)
