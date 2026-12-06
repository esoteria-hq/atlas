"""Scripted fake of Stripe's REST API and its Stripe Apps sign-in, served to the engine's HTTP
client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Stripe provider is
built on it (`fake.provider()`, with Esoteria's Stripe App's client in the key file, or without it
when the fake was made `FakeStripe(clock, app=False)`), and `fake.requests` records every request
in order (method, path, its form or query as sent, the token or key it carried, its
`Idempotency-Key` and `Stripe-Version`).

    fake = FakeStripe(clock)
    fake.add_account(ACME)                                   # a StripeAccount
    fake.add_key("rk_test_atlas", ACME.id)                   # a restricted, agent-tagged key
    code = fake.sign_in(consent_url, ACME)                   # an admin installs Esoteria's app
    fake.add(ACME.id, "customers", {"id": "cus_1", "name": "Acme", "email": "ap@acme.com"})
    fake.add(ACME.id, "invoices", {"id": "in_1", "customer": "cus_1", "status": "open", ...})
    fake.change(ACME.id, "invoices", "in_1", status="paid")  # as the customer paying meanwhile

Sign-in: the page at `AUTHORIZE_URL` takes Esoteria's `client_id`, a return address and a state
(no PKCE, no scope), and gives a code good once. `POST /v1/oauth/token`, with Esoteria's secret key
by HTTP Basic, exchanges it (`grant_type=authorization_code`) for an access token good for an hour
on the fake clock and a refresh token, with `stripe_user_id` the account's id; a refresh
(`grant_type=refresh_token`) answers new tokens and each refresh token works once; once the app is
uninstalled (`fake.uninstall(account_id)`) none works, and a refresh is `invalid_grant`.

The API answers each request with a token or key it gave (else 401) for that one account:
`GET /v1/account`; for each of `customers`, `invoices`, `charges`, `payment_intents`,
`subscriptions`, `payment_links`, `refunds`, `products`, `prices` and `disputes`, a list (`GET
/v1/<kind>`, narrowed by the query's fields, `{"object": "list", "data": [...]}`) and one by id
(404 `resource_missing` otherwise); `GET /v1/customers/search` (`name~"…"`, `email~"…"`);
`GET /v1/balance` (`fake.set_balance`). Changes do what Stripe does, roughly: `POST /v1/customers`;
`POST /v1/invoices` (a draft) and `/add_lines`, `/finalize`, `/send` (open only), `/void` (open
or uncollectible only); `POST /v1/payment_links` (each price active); `POST /v1/refunds` (no more
than is left of the charge, which moves its `amount_refunded`); `POST /v1/subscriptions/{id}`
(`cancel_at_period_end`, or an item's price and quantity) and `DELETE /v1/subscriptions/{id}`.

Every POST may carry an `Idempotency-Key`: one Stripe saw before with the same form answers the
first answer again without doing anything; with another form it is a 400 `idempotency_error`.
`fake.busy(method, path, times)` answers that many matching requests 429 (`lock_timeout`) first,
having done nothing; `fake.fail_on_its_side(method, path)` answers 500 after doing the change.
`fake.needs_approval(method, path)` answers an agent-tagged key's matching request
`approval_required` and files an approval request instead (`fake.approval_requests`), as Stripe's
approval rules do for refunds and cancellations. With `fake.down` set, nothing can be reached.
"""

import base64
import itertools
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

import httpx

from atlas.integrations.providers import Provider
from atlas.integrations.stripe import stripe_app

type Json = dict[str, Any]

AUTHORIZE_URL = "https://marketplace.stripe.com/oauth/v2/authorize"
API = "https://api.stripe.com"
# Esoteria's Stripe App as the key file holds it.
CLIENT_ID = "ca_esoteria_atlas"
SECRET_KEY = "sk_test_esoteria"
TOKEN_LIFE = timedelta(hours=1)
KINDS = (
    "customers",
    "invoices",
    "charges",
    "payment_intents",
    "subscriptions",
    "payment_links",
    "refunds",
    "products",
    "prices",
    "disputes",
)
_PREFIXES = {
    "customers": "cus",
    "invoices": "in",
    "payment_links": "plink",
    "refunds": "re",
    "approval_requests": "apprreq",
}
# A list's query fields as Stripe names them, and the object's field each narrows.
_FILTERS = {
    "customer": "customer",
    "status": "status",
    "subscription": "subscription",
    "email": "email",
    "charge": "charge",
    "payment_intent": "payment_intent",
    "product": "product",
    "active": "active",
    "price": "price",
}


@dataclass(frozen=True)
class StripeAccount:
    id: str
    email: str
    name: str


@dataclass(frozen=True)
class Recorded:
    method: str
    path: str
    # The form (a POST) or query (any other) as sent, each bracketed name to its value.
    params: dict[str, str]
    # The token or key it carried; empty when none.
    token: str
    idempotency_key: str | None
    version: str | None


@dataclass
class _Account:
    account: StripeAccount
    objects: dict[str, dict[str, Json]] = field(default_factory=dict[str, dict[str, Json]])
    balance: Json = field(default_factory=lambda: {"object": "balance", "available": []})
    # Each Idempotency-Key Stripe saw, with the form it came with and the answer it gave.
    seen: dict[str, tuple[dict[str, str], int, Json]] = field(
        default_factory=dict[str, tuple[dict[str, str], int, Json]]
    )


@dataclass(frozen=True)
class _Caller:
    account: str
    # Whether it is an agent-tagged key, which Stripe's approval rules hold.
    agent: bool


class _Answer(Exception):
    def __init__(self, status: int, code: str, message: str, **more: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.more = status, code, message, more


class FakeStripe(httpx.AsyncBaseTransport):
    def __init__(self, clock: Callable[[], datetime], *, app: bool = True) -> None:
        self.requests: list[Recorded] = []
        self.down = False
        self.approval_requests: list[Json] = []
        self._app = app
        self._clock = clock
        self._accounts: dict[str, _Account] = {}
        self._keys: dict[str, _Caller] = {}
        self._codes: dict[str, str] = {}
        self._tokens: dict[str, tuple[str, datetime]] = {}
        self._refresh_tokens: dict[str, str] = {}
        self._busy: list[tuple[str, str, int]] = []
        self._on_its_side: set[tuple[str, str]] = set()
        self._approvals: set[tuple[str, str]] = set()
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def provider(self) -> Provider:
        """The engine's Stripe provider, on this transport: with Esoteria's Stripe App's client,
        unless the fake was made without it."""
        app = stripe_app(CLIENT_ID, SECRET_KEY) if self._app else stripe_app("", "")
        return Provider(app, httpx.AsyncClient(transport=self))

    def add_account(self, account: StripeAccount) -> None:
        self._accounts[account.id] = _Account(account, {kind: {} for kind in KINDS})

    def add_key(self, key: str, account_id: str, *, agent: bool = True) -> None:
        """A restricted key the account's admin made (agent-tagged unless said)."""
        self._keys[key] = _Caller(account_id, agent)

    def add(self, account_id: str, kind: str, record: Json) -> Json:
        """`record` (Stripe's JSON, with its `id`) among the account's `kind`."""
        stored = {"object": kind.rstrip("s"), **record}
        self._accounts[account_id].objects[kind][str(record["id"])] = stored
        return stored

    def change(self, account_id: str, kind: str, record_id: str, **fields: Any) -> None:
        """The record changed in Stripe, by someone else."""
        self._accounts[account_id].objects[kind][record_id].update(fields)

    def record(self, account_id: str, kind: str, record_id: str) -> Json:
        return self._accounts[account_id].objects[kind][record_id]

    def records(self, account_id: str, kind: str) -> list[Json]:
        return list(self._accounts[account_id].objects[kind].values())

    def set_balance(self, account_id: str, balance: Json) -> None:
        self._accounts[account_id].balance = {"object": "balance", **balance}

    def sign_in(self, consent_url: str, account: StripeAccount) -> str:
        """An admin of `account` installs Esoteria's app on the page `consent_url` opens: the code
        Stripe sends the browser back with."""
        parts = urlsplit(consent_url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
        query = dict(parse_qsl(parts.query))
        assert query["client_id"] == CLIENT_ID
        assert query["redirect_uri"] and query["state"]
        code = f"ac_{next(self._ids)}"
        with self._lock:
            self._codes[code] = account.id
        return code

    def returned(self, consent_url: str, account: StripeAccount) -> dict[str, str]:
        state = dict(parse_qsl(urlsplit(consent_url).query))["state"]
        return {"code": self.sign_in(consent_url, account), "state": state}

    def uninstall(self, account_id: str) -> None:
        """An admin uninstalls Esoteria's app: its tokens for the account stop working."""
        with self._lock:
            self._tokens = {t: a for t, a in self._tokens.items() if a[0] != account_id}
            kept = {t: a for t, a in self._refresh_tokens.items() if a != account_id}
            self._refresh_tokens = kept

    def busy(self, method: str, path: str, times: int = 1) -> None:
        """The next `times` requests of `method` to a path matching `path` (a regex) answer 429,
        Stripe's `lock_timeout`, having done nothing."""
        self._busy.append((method, path, times))

    def fail_on_its_side(self, method: str, path: str) -> None:
        """Requests of `method` to a path matching `path` do their change, then answer 500."""
        self._on_its_side.add((method, path))

    def needs_approval(self, method: str, path: str) -> None:
        """An agent-tagged key's requests of `method` to a path matching `path` are held for an
        admin's approval: `approval_required`, and a request filed."""
        self._approvals.add((method, path))

    @property
    def writes(self) -> list[Recorded]:
        """Every change the API was asked for (not a sign-in's)."""
        return [
            r
            for r in self.requests
            if r.method in ("POST", "DELETE") and not r.path.startswith("/v1/oauth")
        ]

    @property
    def refreshes(self) -> list[Recorded]:
        return [r for r in self.requests if r.params.get("grant_type") == "refresh_token"]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = (await request.aread()).decode()
        method, path = request.method, request.url.path
        params = dict(parse_qsl(content if method == "POST" else request.url.query.decode()))
        auth = request.headers.get("authorization", "")
        self.requests.append(
            Recorded(
                method,
                path,
                params,
                auth.removeprefix("Bearer "),
                request.headers.get("idempotency-key"),
                request.headers.get("stripe-version"),
            )
        )
        if self.down:
            raise httpx.ConnectError("The pretend Stripe can't be reached.", request=request)
        try:
            if path == "/v1/oauth/token":
                return self._oauth(auth, params)
            caller = self._caller(auth)
            if self._held(method, path):
                raise _Answer(429, "lock_timeout", "This object is locked by another request.")
            return self._answered(method, path, params, caller, request)
        except _Answer as answer:
            error = {"type": "invalid_request_error", "code": answer.code}
            error |= {"message": answer.message, **answer.more}
            return httpx.Response(answer.status, json={"error": error})

    def _answered(
        self,
        method: str,
        path: str,
        params: dict[str, str],
        caller: _Caller,
        request: httpx.Request,
    ) -> httpx.Response:
        account = self._accounts[caller.account]
        key = request.headers.get("idempotency-key")
        if method == "POST" and key is not None and key in account.seen:
            form, status, answer = account.seen[key]
            if form != params:
                raise _Answer(
                    400,
                    "idempotency_error",
                    "Keys for idempotent requests can only be used with the same parameters"
                    " they were first used with.",
                )
            return httpx.Response(status, json=answer)
        if caller.agent and any(m == method and re.fullmatch(p, path) for m, p in self._approvals):
            filed = {"id": f"apprreq_{next(self._ids)}", "path": path, "params": params}
            self.approval_requests.append(filed)
            raise _Answer(
                400,
                "approval_required",
                "This request needs approval from an account administrator. An approval request"
                " was created.",
                approval_request=filed["id"],
            )
        answer = self._route(account, method, path, _nested(params))
        failing = any(m == method and re.fullmatch(p, path) for m, p in self._on_its_side)
        status = 500 if failing else 200
        if method == "POST" and key is not None:
            account.seen[key] = (params, status, answer)
        if status == 500:
            return httpx.Response(500, json={"error": {"type": "api_error", "message": "Oops"}})
        return httpx.Response(200, json=answer)

    def _held(self, method: str, path: str) -> bool:
        with self._lock:
            for index, (m, p, times) in enumerate(self._busy):
                if m == method and re.fullmatch(p, path) and times > 0:
                    self._busy[index] = (m, p, times - 1)
                    return True
        return False

    def _caller(self, auth: str) -> _Caller:
        token = auth.removeprefix("Bearer ")
        if token in self._keys:
            return self._keys[token]
        with self._lock:
            found = self._tokens.get(token)
        if found is None or found[1] <= self._clock():
            raise _Answer(401, "api_key_expired", "Invalid API Key provided.")
        return _Caller(found[0], agent=False)

    def _oauth(self, auth: str, form: dict[str, str]) -> httpx.Response:
        """The token endpoint's answer; a refusal in OAuth's words, as Stripe's OAuth gives it."""
        try:
            return httpx.Response(200, json=self._token(auth, form))
        except _Answer as refused:
            said = {"error": refused.code, "error_description": refused.message}
            return httpx.Response(refused.status, json=said)

    def _token(self, auth: str, form: dict[str, str]) -> Json:
        secret = base64.b64decode(auth.removeprefix("Basic ")).decode().split(":")[0]
        if not self._app or secret != SECRET_KEY:
            raise _Answer(401, "invalid_client", "Invalid API Key provided.")
        with self._lock:
            if form.get("grant_type") == "authorization_code":
                account = self._codes.pop(form.get("code", ""), None)
            elif form.get("grant_type") == "refresh_token":
                account = self._refresh_tokens.pop(form.get("refresh_token", ""), None)
            else:
                account = None
            if account is None:
                raise _Answer(400, "invalid_grant", "This code or token isn't valid.")
            number = next(self._ids)
            access, refresh = f"stripe-access-{number}", f"stripe-refresh-{number}"
            self._tokens[access] = (account, self._clock() + TOKEN_LIFE)
            self._refresh_tokens[refresh] = account
        return {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
            "livemode": False,
            "scope": "stripe_apps",
            "stripe_user_id": account,
            "stripe_publishable_key": "pk_test_acme",
        }

    def _route(self, account: _Account, method: str, path: str, form: Json) -> Json:
        parts = path.strip("/").split("/")[1:]
        match method, parts:
            case "GET", ["account"]:
                return _account(account.account)
            case "GET", ["balance"]:
                return account.balance
            case "GET", ["customers", "search"]:
                return _found(account, str(form.get("query", "")))
            case "GET", [kind] if kind in KINDS:
                return _listed(account.objects[kind], form, f"/v1/{kind}")
            case "GET", [kind, record_id] if kind in KINDS:
                return _one(account, kind, record_id)
            case "POST", ["customers"]:
                return self._made(account, "customers", {**form, "balance": 0, "deleted": None})
            case "POST", ["invoices"]:
                return self._invoice(account, form)
            case "POST", ["invoices", invoice_id, step]:
                return _invoice_step(account, invoice_id, step, form)
            case "POST", ["payment_links"]:
                return self._payment_link(account, form)
            case "POST", ["refunds"]:
                return self._refund(account, form)
            case "POST", ["subscriptions", subscription_id]:
                return _subscription_changed(account, subscription_id, form)
            case "DELETE", ["subscriptions", subscription_id]:
                subscription = _one(account, "subscriptions", subscription_id)
                if subscription["status"] == "canceled":
                    raise _Answer(400, "resource_missing", "It is already canceled.")
                subscription["status"] = "canceled"
                return subscription
            case _:
                raise _Answer(404, "resource_missing", f"Unrecognized request URL ({path}).")

    def _made(self, account: _Account, kind: str, record: Json) -> Json:
        record_id = f"{_PREFIXES[kind]}_{next(self._ids)}"
        made = {"id": record_id, "object": kind.rstrip("s"), **record}
        account.objects[kind][record_id] = made
        return made

    def _invoice(self, account: _Account, form: Json) -> Json:
        customer = _one(account, "customers", str(form.get("customer")))
        if customer.get("deleted"):
            raise _Answer(400, "resource_missing", "No such customer.")
        return self._made(
            account,
            "invoices",
            {
                **form,
                "status": "draft",
                "auto_advance": form.get("auto_advance") == "true",
                "days_until_due": int(form.get("days_until_due") or 0) or None,
                "currency": form.get("currency", "usd"),
                "customer_email": customer.get("email"),
                "customer_name": customer.get("name"),
                "amount_due": 0,
                "amount_paid": 0,
                "amount_remaining": 0,
                "total": 0,
                "number": None,
                "hosted_invoice_url": None,
                "lines": {"object": "list", "data": []},
            },
        )

    def _payment_link(self, account: _Account, form: Json) -> Json:
        items = _rows(form.get("line_items"))
        for item in items:
            price_id = item.get("price")
            if price_id and not _one(account, "prices", str(price_id)).get("active"):
                raise _Answer(400, "price_inactive", f"The price {price_id} isn't active.")
        made = self._made(account, "payment_links", {"active": True, "line_items": items})
        made["url"] = f"https://buy.stripe.com/test_{made['id']}"
        return made

    def _refund(self, account: _Account, form: Json) -> Json:
        charge = _one(account, "charges", str(form.get("charge")))
        left = int(charge.get("amount_captured", charge["amount"])) - int(
            charge.get("amount_refunded") or 0
        )
        amount = int(form["amount"]) if "amount" in form else left
        if amount > left:
            raise _Answer(400, "charge_exceeds_source_limit", "Refund is greater than unrefunded.")
        charge["amount_refunded"] = int(charge.get("amount_refunded") or 0) + amount
        charge["refunded"] = charge["amount_refunded"] >= int(charge["amount"])
        return self._made(
            account,
            "refunds",
            {
                "amount": amount,
                "currency": charge["currency"],
                "charge": charge["id"],
                "reason": form.get("reason"),
                "status": "succeeded",
            },
        )


def _account(account: StripeAccount) -> Json:
    return {
        "id": account.id,
        "object": "account",
        "email": account.email,
        "business_profile": {"name": account.name},
        "settings": {"dashboard": {"display_name": account.name}},
    }


def _one(account: _Account, kind: str, record_id: str) -> Json:
    found = account.objects[kind].get(record_id)
    if found is None:
        raise _Answer(404, "resource_missing", f"No such {kind.rstrip('s')}: '{record_id}'")
    return found


def _listed(records: dict[str, Json], query: Json, url: str) -> Json:
    found = list(records.values())
    for name, wanted in query.items():
        if name not in _FILTERS:
            continue
        found = [r for r in found if _text(r.get(_FILTERS[name])) == str(wanted)]
    if (created := query.get("created")) and isinstance(created, dict):
        since = int(cast(Json, created).get("gte", 0))
        found = [r for r in found if int(r.get("created") or 0) >= since]
    if after := query.get("starting_after"):
        found = found[[r["id"] for r in found].index(after) + 1 :]
    limit = int(query.get("limit") or 10)
    return {"object": "list", "data": found[:limit], "has_more": len(found) > limit, "url": url}


def _found(account: _Account, query: str) -> Json:
    found = list(account.objects["customers"].values())
    for name, words in re.findall(r'(\w+)~"([^"]*)"', query):
        found = [c for c in found if words.lower() in str(c.get(name) or "").lower()]
    return {"object": "search_result", "data": found, "has_more": False}


def _invoice_step(account: _Account, invoice_id: str, step: str, form: Json) -> Json:
    invoice = _one(account, "invoices", invoice_id)
    status = invoice["status"]
    if step == "add_lines":
        if status != "draft":
            raise _Answer(400, "invoice_not_editable", "Only a draft invoice takes lines.")
        for row in _rows(form.get("lines")):
            quantity = int(row.get("quantity") or 1)
            pricing = cast(Json, row.get("pricing") or {})
            price = _one(account, "prices", str(pricing["price"])) if pricing.get("price") else None
            each = int(price["unit_amount"]) if price else int(row.get("amount") or 0)
            amount = each * quantity if price else each
            line = {"description": row.get("description"), "amount": amount, "quantity": quantity}
            invoice["lines"]["data"].append(
                {**line, "currency": invoice["currency"], "pricing": pricing or None}
            )
        total = sum(int(line["amount"]) for line in invoice["lines"]["data"])
        invoice.update(total=total, amount_due=total, amount_remaining=total)
    elif step == "finalize":
        if status != "draft":
            raise _Answer(400, "invoice_not_editable", "This invoice is already finalized.")
        number = f"ACME-{len(account.objects['invoices']):04d}"
        url = f"https://invoice.stripe.com/i/{invoice_id}"
        invoice.update(status="open", number=number, hosted_invoice_url=url)
    elif step == "send":
        if status != "open":
            raise _Answer(400, "invoice_not_open", "You can only send an invoice that is open.")
        invoice["sent"] = True
    elif step == "void":
        if status not in ("open", "uncollectible"):
            raise _Answer(400, "invoice_not_open", f"You can't void an invoice that is {status}.")
        invoice["status"] = "void"
    else:
        raise _Answer(404, "resource_missing", f"Unrecognized request URL ({step}).")
    return invoice


def _subscription_changed(account: _Account, subscription_id: str, form: Json) -> Json:
    subscription = _one(account, "subscriptions", subscription_id)
    if subscription["status"] == "canceled":
        raise _Answer(400, "resource_missing", "A canceled subscription can't be changed.")
    if "cancel_at_period_end" in form:
        subscription["cancel_at_period_end"] = form["cancel_at_period_end"] == "true"
    for change in _rows(form.get("items")):
        items = subscription["items"]["data"]
        item = next((i for i in items if i["id"] == change.get("id")), None)
        if item is None:
            raise _Answer(400, "resource_missing", f"No such item: {change.get('id')}")
        if change.get("price"):
            item["price"] = _one(account, "prices", str(change["price"]))
        item["quantity"] = int(change.get("quantity") or 1)
    if "proration_behavior" in form:
        subscription["proration_behavior"] = form["proration_behavior"]
    return subscription


def _nested(params: dict[str, str]) -> Json:
    """A form's bracketed names as Stripe reads them: `lines[0][description]` is
    `{"lines": {"0": {"description": ...}}}`."""
    nested: Json = {}
    for name, value in params.items():
        keys = re.findall(r"[^\[\]]+", name)
        place = nested
        for key in keys[:-1]:
            place = place.setdefault(key, {})
        place[keys[-1]] = value
    return nested


def _rows(value: object) -> list[Json]:
    """A form's numbered rows (`{"0": {...}, "1": {...}}`) in order."""
    if not isinstance(value, dict):
        return []
    rows = cast(Json, value)
    return [cast(Json, rows[key]) for key in sorted(rows, key=int)]


def _text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict):
        return str(cast(Json, value).get("id"))
    return str(value)
