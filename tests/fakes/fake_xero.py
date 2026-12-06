"""Scripted fake of Xero's accounting API and Xero Identity's sign-in, served to the engine's HTTP
client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's Xero provider is
built on it (`fake.provider()`, with Esoteria's Xero app in the key file, or without it when the
fake was made `FakeXero(clock, app=False)`), and `fake.requests` records every request in order
(method, host, path, query, JSON body, the token it carried, its `xero-tenant-id` and its
`Idempotency-Key`).

    fake = FakeXero(clock)
    fake.add_organisation(ACME)                             # an organisation, its tenant id
    fake.add_user(MAYA, ACME.tenant_id)                     # a Xero user with access to it
    fake.add(ACME.tenant_id, "Contacts", {"Name": "Northwind", ...})
    returned = fake.returned(consent_url, MAYA, ACME)       # code and state
    fake.change(ACME.tenant_id, "Invoices", invoice_id, Status="PAID")  # someone in Xero

Sign-in: the page at `AUTHORIZE_URL` takes Esoteria's `client_id`, `response_type=code`, the
scopes (which must hold `offline_access`), a return address, a state and an S256 PKCE challenge,
and sends the browser back with a code good once. The user picks the organisations Atlas may use
there (`fake.returned(url, user, *organisations)`): each becomes one of the user's connections,
made by that sign-in (its `authEventId`, also the access token's `authentication_event_id` claim);
an organisation already connected moves to the new sign-in. The token endpoint, with Esoteria's
client by HTTP Basic and the PKCE verifier, exchanges the code for a 30-minute access token (a
JWT) and a refresh token; each refresh token works once and a refresh answers new ones. The
revocation endpoint forgets a refresh token, its access tokens and the connections its sign-in
made; so does `fake.disconnect(tenant_id)` (the user disconnecting Atlas in Xero) for one.
`GET /connections` lists the user's connections; `DELETE /connections/{id}` removes one.

The API (`/api.xro/2.0`) answers only with a live token and a `xero-tenant-id` that token's
sign-in connected (403 `AuthorizationUnsuccessful` otherwise): `Organisation`, `Contacts`
(`searchTerm` over name and email), one contact or invoice by id (404 otherwise), `Invoices`
(`ContactIDs`, `Statuses`, `SearchTerm`, `where=Type=="ACCREC"`), `Payments`
(`where=Invoice.InvoiceID=guid("…")`), and `Reports/<name>` (`fake.set_report`;
`AgedReceivablesByContact` needs `contactID`). Changes do what Xero does, roughly: `PUT Contacts`
(a name no active contact has, else 400), `PUT Invoices` (an active contact; each line's
LineAmount its quantity times unit amount; AUTHORISED needs an AccountCode on every line), `POST
Invoices/{id}/Email` (an empty body; only SUBMITTED, AUTHORISED or PAID, to a contact with an
email; answers 204 and sets `SentToContact`). Every record has an `UpdatedDateUTC`, moved on by a
change and by `fake.change`.

A POST's or PUT's `Idempotency-Key` seen before for the organisation answers the first answer again
without doing anything. `fake.busy(method, path, times, problem=, retry_after=)` answers that many
matching requests 429 first (with `X-Rate-Limit-Problem` and `Retry-After`), having done nothing;
`fake.fail_on_its_side(method, path)` answers 500 after doing the change. Paths match as regexes
against the part after `/api.xro/2.0`. `fake.most_at_once` is the most API requests it had in
flight at once."""

import asyncio
import base64
import hashlib
import itertools
import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast
from urllib.parse import parse_qsl, urlsplit

import httpx

from atlas.integrations.providers import Provider
from atlas.integrations.xero import xero_app

type Json = dict[str, Any]

AUTHORIZE_URL = "https://login.xero.com/identity/connect/authorize"
IDENTITY_HOST = "identity.xero.com"
API_HOST = "api.xero.com"
API_ROOT = "/api.xro/2.0"
# Esoteria's Xero app as the key file holds it.
CLIENT_ID = "ESOTERIAXEROCLIENT"
CLIENT_SECRET = "xero-secret"
TOKEN_LIFE = timedelta(minutes=30)
KINDS = ("Contacts", "Invoices", "Payments")
# The most invoices one page of Xero's list holds.
_PAGE = 100
_IDS = {"Contacts": "ContactID", "Invoices": "InvoiceID", "Payments": "PaymentID"}


@dataclass(frozen=True)
class Organisation:
    tenant_id: str
    name: str
    currency: str = "USD"


@dataclass(frozen=True)
class XeroUser:
    sub: str
    email: str
    given_name: str
    family_name: str


@dataclass(frozen=True)
class Recorded:
    method: str
    host: str
    # After `/api.xro/2.0` for the API ("/Invoices/abc/Email"); the whole path otherwise.
    path: str
    query: dict[str, str]
    body: Json | None
    token: str
    tenant: str | None
    idempotency_key: str | None


@dataclass
class _Organisation:
    organisation: Organisation
    records: dict[str, dict[str, Json]] = field(default_factory=dict[str, dict[str, Json]])
    reports: dict[str, Json] = field(default_factory=dict[str, Json])
    # Each Idempotency-Key Xero saw, with the status and answer it gave.
    seen: dict[str, tuple[int, Json | None]] = field(
        default_factory=dict[str, tuple[int, Json | None]]
    )


@dataclass
class _Connection:
    id: str
    user: str
    tenant_id: str
    auth_event: str


class _Refusal(Exception):
    def __init__(self, status: int, body: Json, headers: dict[str, str] | None = None) -> None:
        super().__init__(str(body))
        self.status, self.body, self.headers = status, body, headers or {}


def _invalid(message: str) -> _Refusal:
    """Xero's validation refusal: one record's errors in its own words."""
    return _Refusal(
        400,
        {
            "ErrorNumber": 10,
            "Type": "ValidationException",
            "Message": "A validation exception occurred",
            "Elements": [{"ValidationErrors": [{"Message": message}]}],
        },
    )


class FakeXero(httpx.AsyncBaseTransport):
    def __init__(self, clock: Callable[[], datetime], *, app: bool = True) -> None:
        self.requests: list[Recorded] = []
        self.granted_scopes = "openid profile email offline_access accounting.contacts"
        self.down = False
        self._app = app
        self._clock = clock
        self._organisations: dict[str, _Organisation] = {}
        self._users: dict[str, XeroUser] = {}
        self._access: dict[str, set[str]] = {}
        self._connections: list[_Connection] = []
        # A code: the user, the sign-in it makes, and the PKCE challenge it was asked with.
        self._codes: dict[str, tuple[str, str, str]] = {}
        # An access token: its user, sign-in and expiry; a refresh token: its user and sign-in.
        self._tokens: dict[str, tuple[str, str, datetime]] = {}
        self._refresh_tokens: dict[str, tuple[str, str]] = {}
        self._busy: list[tuple[str, str, int, str, str | None]] = []
        self._on_its_side: set[tuple[str, str]] = set()
        self._ids = itertools.count(1)
        self._numbers = itertools.count(1)
        self._lock = threading.Lock()
        self._at_once = 0
        self.most_at_once = 0

    def provider(self) -> Provider:
        """The engine's Xero provider, on this transport: with Esoteria's Xero app's client,
        unless the fake was made without it."""
        app = xero_app(CLIENT_ID, CLIENT_SECRET) if self._app else xero_app("", "")
        return Provider(app, httpx.AsyncClient(transport=self))

    def add_organisation(self, organisation: Organisation) -> None:
        self._organisations[organisation.tenant_id] = _Organisation(
            organisation, {kind: {} for kind in KINDS}
        )

    def add_user(self, user: XeroUser, *tenant_ids: str) -> None:
        """A Xero user with access to these organisations."""
        self._users[user.sub] = user
        self._access.setdefault(user.sub, set()).update(tenant_ids)

    def add(self, tenant_id: str, kind: str, record: Json) -> Json:
        """`record` (Xero's JSON) among the organisation's `kind` ("Invoices"), with an id and an
        UpdatedDateUTC unless it has them."""
        organisation = self._organisations[tenant_id]
        key = _IDS[kind]
        stored = {key: f"00000000-0000-4000-8000-{next(self._ids):012d}", **record}
        stored.setdefault("UpdatedDateUTC", self._stamp())
        organisation.records[kind][str(stored[key])] = stored
        return stored

    def change(self, tenant_id: str, kind: str, record_id: str, **fields: Any) -> None:
        """The record changed in Xero, by someone else: its UpdatedDateUTC moves on."""
        record = self._organisations[tenant_id].records[kind][record_id]
        record.update(fields)
        record["UpdatedDateUTC"] = self._stamp()

    def record(self, tenant_id: str, kind: str, record_id: str) -> Json:
        return self._organisations[tenant_id].records[kind][record_id]

    def records(self, tenant_id: str, kind: str) -> list[Json]:
        return list(self._organisations[tenant_id].records[kind].values())

    def set_report(self, tenant_id: str, name: str, report: Json) -> None:
        self._organisations[tenant_id].reports[name] = report

    def connections(self, user: XeroUser) -> list[str]:
        """The tenant ids `user` has Atlas connected to, in Xero."""
        return [c.tenant_id for c in self._connections if c.user == user.sub]

    def returned(
        self, consent_url: str, user: XeroUser, *organisations: Organisation
    ) -> dict[str, str]:
        """`user` signs in on Xero's page `consent_url` opens and allows Atlas into
        `organisations`: what the browser comes back to Atlas with."""
        query = self._consent(consent_url)
        assert {o.tenant_id for o in organisations} <= self._access[user.sub]
        auth_event = f"auth-event-{next(self._ids)}"
        code = f"xero-code-{next(self._ids)}"
        with self._lock:
            for organisation in organisations:
                self._connections = [
                    c
                    for c in self._connections
                    if (c.user, c.tenant_id) != (user.sub, organisation.tenant_id)
                ]
                self._connections.append(
                    _Connection(
                        f"connection-{next(self._ids)}",
                        user.sub,
                        organisation.tenant_id,
                        auth_event,
                    )  # fmt: skip
                )
            self._codes[code] = (user.sub, auth_event, query["code_challenge"])
        return {"code": code, "state": query["state"]}

    def signed_in(self, user: XeroUser, organisation: Organisation) -> tuple[str, str]:
        """`user` connected `organisation` to Atlas earlier: that sign-in's access and refresh
        tokens, as Atlas keeps them."""
        auth_event = f"auth-event-{next(self._ids)}"
        number = next(self._ids)
        access = _jwt({"sub": user.sub, "authentication_event_id": auth_event, "n": number})
        refresh = f"xero-refresh-{number}"
        with self._lock:
            self._connections.append(
                _Connection(f"connection-{number}", user.sub, organisation.tenant_id, auth_event)
            )
            self._tokens[access] = (user.sub, auth_event, self._clock() + TOKEN_LIFE)
            self._refresh_tokens[refresh] = (user.sub, auth_event)
        return access, refresh

    def disconnect(self, tenant_id: str) -> None:
        """The user disconnects Atlas from the organisation in Xero."""
        with self._lock:
            self._connections = [c for c in self._connections if c.tenant_id != tenant_id]

    def busy(
        self,
        method: str,
        path: str,
        times: int = 1,
        *,
        problem: str = "minute",
        retry_after: str | None = "60",
    ) -> None:
        self._busy.append((method, path, times, problem, retry_after))

    def fail_on_its_side(self, method: str, path: str) -> None:
        self._on_its_side.add((method, path))

    @property
    def writes(self) -> list[Recorded]:
        """Every change the API was asked for (not a sign-in's)."""
        return [r for r in self._api_requests if r.method in ("PUT", "POST")]

    @property
    def reads(self) -> list[Recorded]:
        return [r for r in self._api_requests if r.method == "GET"]

    @property
    def refreshes(self) -> list[Recorded]:
        return [
            r
            for r in self.requests
            if r.body is not None and r.body.get("grant_type") == "refresh_token"
        ]

    @property
    def _api_requests(self) -> list[Recorded]:
        return [r for r in self.requests if r.host == API_HOST and r.path.startswith("/")
                and not r.path.startswith("/connections")]  # fmt: skip

    def _consent(self, consent_url: str) -> dict[str, str]:
        parts = urlsplit(consent_url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
        query = dict(parse_qsl(parts.query))
        assert query["client_id"] == CLIENT_ID
        assert query["response_type"] == "code"
        assert "offline_access" in query["scope"].split()
        assert query["code_challenge_method"] == "S256" and query["code_challenge"]
        assert query["redirect_uri"] and query["state"]
        return query

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = (await request.aread()).decode()
        host, path = request.url.host, request.url.path
        query = dict(parse_qsl(request.url.query.decode()))
        body = _body(request, content)
        rest = path.removeprefix(API_ROOT) if path.startswith(API_ROOT) else path
        auth = request.headers.get("authorization", "")
        self.requests.append(
            Recorded(
                request.method,
                host,
                rest,
                query,
                body,
                auth.removeprefix("Bearer "),
                request.headers.get("xero-tenant-id"),
                request.headers.get("idempotency-key"),
            )
        )
        if self.down:
            raise httpx.ConnectError("The pretend Xero can't be reached.", request=request)
        if host == IDENTITY_HOST:
            return self._identity(path, auth, body or {})
        self._at_once += 1
        self.most_at_once = max(self.most_at_once, self._at_once)
        try:
            # Let any other request in flight reach Xero meanwhile.
            for _ in range(3):
                await asyncio.sleep(0)
            if path.startswith("/connections"):
                return self._connections_route(request.method, path, auth)
            return self._api(request, rest, query, body, auth)
        except _Refusal as refusal:
            return httpx.Response(refusal.status, json=refusal.body, headers=refusal.headers)
        finally:
            self._at_once -= 1

    def _whose(self, auth: str) -> tuple[str, str]:
        with self._lock:
            found = self._tokens.get(auth.removeprefix("Bearer "))
        if found is None or found[2] <= self._clock():
            raise _Refusal(401, {"Type": None, "Title": "Unauthorized", "Status": 401,
                                 "Detail": "TokenExpired: token expired"})  # fmt: skip
        return found[0], found[1]

    def _connections_route(self, method: str, path: str, auth: str) -> httpx.Response:
        user, _ = self._whose(auth)
        if method == "DELETE":
            connection_id = path.rsplit("/", 1)[-1]
            with self._lock:
                self._connections = [c for c in self._connections if c.id != connection_id]
            return httpx.Response(204)
        listed = [
            {
                "id": c.id,
                "authEventId": c.auth_event,
                "tenantId": c.tenant_id,
                "tenantType": "ORGANISATION",
                "tenantName": self._organisations[c.tenant_id].organisation.name,
                "createdDateUtc": "2026-10-12T09:00:00.0000000",
                "updatedDateUtc": "2026-10-12T09:00:00.0000000",
            }
            for c in self._connections
            if c.user == user
        ]
        return httpx.Response(200, json=listed)

    def _api(
        self, request: httpx.Request, path: str, query: dict[str, str], body: Json | None, auth: str
    ) -> httpx.Response:
        user, auth_event = self._whose(auth)
        tenant = request.headers.get("xero-tenant-id", "")
        if not any(
            (c.user, c.tenant_id, c.auth_event) == (user, tenant, auth_event)
            for c in self._connections
        ):
            raise _Refusal(403, {"Type": None, "Title": "Forbidden", "Status": 403,
                                 "Detail": "AuthorizationUnsuccessful"})  # fmt: skip
        method = request.method
        self._held(method, path)
        organisation = self._organisations[tenant]
        once = request.headers.get("idempotency-key") if method in ("POST", "PUT") else None
        if once is not None and once in organisation.seen:
            status, answer = organisation.seen[once]
            return httpx.Response(status, json=answer) if answer else httpx.Response(status)
        try:
            answer = self._route(organisation, method, path, query, body or {})
        except _Refusal as refusal:
            if once is not None:
                organisation.seen[once] = (refusal.status, refusal.body)
            raise
        status = 200 if answer is not None else 204
        if any(m == method and re.fullmatch(p, path) for m, p in self._on_its_side):
            status, answer = 500, {"Title": "An error occurred", "Status": 500}
        if once is not None:
            organisation.seen[once] = (status, answer)
        return httpx.Response(status, json=answer) if answer is not None else httpx.Response(204)

    def _held(self, method: str, path: str) -> None:
        with self._lock:
            for index, (m, p, times, problem, wait) in enumerate(self._busy):
                if m == method and re.fullmatch(p, path) and times > 0:
                    self._busy[index] = (m, p, times - 1, problem, wait)
                    headers = {"X-Rate-Limit-Problem": problem}
                    if wait is not None:
                        headers["Retry-After"] = wait
                    raise _Refusal(429, {"Title": "Too Many Requests"}, headers)

    def _identity(self, path: str, auth: str, form: Json) -> httpx.Response:
        if path == "/connect/userinfo":
            try:
                user, _ = self._whose(auth)
            except _Refusal:
                return httpx.Response(401, json={"error": "invalid_token"})
            who = self._users[user]
            return httpx.Response(
                200,
                json={
                    "sub": who.sub,
                    "xero_userid": who.sub,
                    "email": who.email,
                    "given_name": who.given_name,
                    "family_name": who.family_name,
                    "name": f"{who.given_name} {who.family_name}",
                },
            )
        given = base64.b64decode(auth.removeprefix("Basic ")).decode()
        if not self._app or given != f"{CLIENT_ID}:{CLIENT_SECRET}":
            return httpx.Response(401, json={"error": "invalid_client"})
        if path == "/connect/revocation":
            return self._revoke(form)
        assert path == "/connect/token"
        with self._lock:
            whose: tuple[str, str] | None = None
            if form.get("grant_type") == "authorization_code":
                found = self._codes.pop(str(form.get("code")), None)
                verifier = str(form.get("code_verifier") or "")
                if found is not None and form.get("redirect_uri") and _s256(verifier) == found[2]:
                    whose = (found[0], found[1])
            elif form.get("grant_type") == "refresh_token":
                whose = self._refresh_tokens.pop(str(form.get("refresh_token")), None)
            if whose is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            number = next(self._ids)
            access = _jwt({"sub": whose[0], "xero_userid": whose[0],
                           "authentication_event_id": whose[1], "n": number})  # fmt: skip
            refresh = f"xero-refresh-{number}"
            self._tokens[access] = (*whose, self._clock() + TOKEN_LIFE)
            self._refresh_tokens[refresh] = whose
        return httpx.Response(
            200,
            json={
                "id_token": "header.payload.signature",
                "access_token": access,
                "expires_in": 1800,
                "token_type": "Bearer",
                "refresh_token": refresh,
                "scope": self.granted_scopes,
            },
        )

    def _revoke(self, form: Json) -> httpx.Response:
        with self._lock:
            whose = self._refresh_tokens.pop(str(form.get("token")), None)
            if whose is not None:
                self._tokens = {t: v for t, v in self._tokens.items() if v[:2] != whose}
                self._connections = [c for c in self._connections if c.auth_event != whose[1]]
        return httpx.Response(200)

    def _route(
        self, organisation: _Organisation, method: str, path: str, query: dict[str, str], body: Json
    ) -> Json | None:
        parts = path.strip("/").split("/")
        records = organisation.records
        match method, parts:
            case "GET", ["Organisation"]:
                return {"Organisations": [_organisation(organisation.organisation)]}
            case "GET", ["Contacts"]:
                words = query.get("searchTerm", "").casefold()
                found = [
                    c
                    for c in records["Contacts"].values()
                    if words in str(c.get("Name", "")).casefold()
                    or words in str(c.get("EmailAddress", "")).casefold()
                ]
                return {"Contacts": found}
            case "GET", [kind, record_id] if kind in ("Contacts", "Invoices"):
                return {kind: [_one(organisation, kind, record_id)]}
            case "GET", ["Invoices"]:
                return {"Invoices": _invoices(organisation, query)}
            case "GET", ["Payments"]:
                return {"Payments": _payments(organisation, query)}
            case "GET", ["Reports", name]:
                if name == "AgedReceivablesByContact" and not query.get("contactID"):
                    raise _invalid("contactID is required")
                return organisation.reports.get(name) or {
                    "Reports": [{"ReportName": name, "Rows": []}]
                }
            case "PUT", ["Contacts"]:
                return {"Contacts": [self._contact(organisation, c) for c in body["Contacts"]]}
            case "PUT", ["Invoices"]:
                return {"Invoices": [self._invoice(organisation, i) for i in body["Invoices"]]}
            case "POST", ["Invoices", invoice_id, "Email"]:
                self._email(organisation, invoice_id)
                return None
            case _:
                raise _Refusal(404, {"Title": "NotFound", "Detail": f"No route {path}"})

    def _contact(self, organisation: _Organisation, given: Json) -> Json:
        name = str(given.get("Name") or "")
        if not name:
            raise _invalid("The contact name must be specified.")
        taken = [
            c
            for c in organisation.records["Contacts"].values()
            if c.get("ContactStatus") == "ACTIVE" and c["Name"].casefold() == name.casefold()
        ]
        if taken:
            raise _invalid(
                f"The contact name {name} is already assigned to another contact. The contact"
                " name must be unique across all active contacts."
            )
        made = {**given, "ContactStatus": "ACTIVE"}
        return self.add(organisation.organisation.tenant_id, "Contacts", made)

    def _invoice(self, organisation: _Organisation, given: Json) -> Json:
        contact_id = str(cast(Json, given.get("Contact") or {}).get("ContactID"))
        contact = organisation.records["Contacts"].get(contact_id)
        if contact is None or contact.get("ContactStatus") != "ACTIVE":
            raise _invalid("The contact is archived or doesn't exist.")
        status = str(given.get("Status") or "DRAFT")
        lines: list[Json] = []
        for line in cast(list[Json], given.get("LineItems") or []):
            if status == "AUTHORISED" and not line.get("AccountCode"):
                raise _invalid("Account code must be specified")
            amount = round(float(line["Quantity"]) * float(line["UnitAmount"]), 2)
            lines.append({**line, "LineAmount": amount, "TaxAmount": 0.0})
        total = round(sum(float(line["LineAmount"]) for line in lines), 2)
        made = {
            **given,
            "LineItems": lines,
            "InvoiceNumber": f"INV-{next(self._numbers):04d}",
            "Contact": {"ContactID": contact_id, "Name": contact["Name"]},
            "CurrencyCode": given.get("CurrencyCode") or organisation.organisation.currency,
            "Status": status,
            "SubTotal": total,
            "TotalTax": 0.0,
            "Total": total,
            "AmountDue": total,
            "AmountPaid": 0.0,
            "SentToContact": False,
        }
        return self.add(organisation.organisation.tenant_id, "Invoices", made)

    def _email(self, organisation: _Organisation, invoice_id: str) -> None:
        _one(organisation, "Invoices", invoice_id)
        invoice = organisation.records["Invoices"][invoice_id]
        if invoice.get("Status") not in ("SUBMITTED", "AUTHORISED", "PAID"):
            raise _invalid("Invoice must be approved before it can be emailed.")
        contact = cast(Json, invoice.get("Contact") or {})
        stored = organisation.records["Contacts"].get(str(contact.get("ContactID")), contact)
        if not stored.get("EmailAddress"):
            raise _invalid("The contact has no email address.")
        invoice["SentToContact"] = True
        invoice["UpdatedDateUTC"] = self._stamp()

    def _stamp(self) -> str:
        """Xero's way of writing a moment: milliseconds since 1970, made unique."""
        moment = int(self._clock().timestamp() * 1000) + next(self._ids)
        return f"/Date({moment}+0000)/"


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _jwt(claims: Json) -> str:
    def part(value: Json) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    return f"{part({'alg': 'RS256', 'typ': 'JWT'})}.{part(claims)}.signature"


def _body(request: httpx.Request, content: str) -> Json | None:
    kind = request.headers.get("content-type", "")
    if kind.startswith("application/json") and content:
        return cast(Json, json.loads(content))
    if kind.startswith("application/x-www-form-urlencoded"):
        return dict(parse_qsl(content))
    return None


def _organisation(organisation: Organisation) -> Json:
    return {
        "OrganisationID": f"org-{organisation.tenant_id}",
        "Name": organisation.name,
        "LegalName": f"{organisation.name} Limited",
        "BaseCurrency": organisation.currency,
        "CountryCode": "NZ",
        "OrganisationStatus": "ACTIVE",
    }


def _one(organisation: _Organisation, kind: str, record_id: str) -> Json:
    found = organisation.records[kind].get(record_id)
    if found is None:
        missing = "The resource you're looking for cannot be found"
        raise _Refusal(404, {"Title": "NotFound", "Status": 404, "Detail": missing})
    if kind == "Invoices":
        contact = cast(Json, found.get("Contact") or {})
        stored = organisation.records["Contacts"].get(str(contact.get("ContactID")))
        # One invoice comes with its contact's details.
        return {**found, "Contact": {**contact, **(stored or {})}}
    return found


def _invoices(organisation: _Organisation, query: dict[str, str]) -> list[Json]:
    found = list(organisation.records["Invoices"].values())
    if query.get("where") == 'Type=="ACCREC"':
        found = [i for i in found if i.get("Type") == "ACCREC"]
    elif query.get("where"):
        raise _invalid(f"Unsupported where: {query['where']}")
    if contacts := query.get("ContactIDs"):
        wanted = set(contacts.split(","))
        found = [i for i in found if cast(Json, i.get("Contact") or {}).get("ContactID") in wanted]
    if statuses := query.get("Statuses"):
        found = [i for i in found if i.get("Status") in statuses.split(",")]
    if words := query.get("SearchTerm", "").casefold():
        found = [
            i
            for i in found
            if words in str(i.get("InvoiceNumber", "")).casefold()
            or words in str(i.get("Reference", "")).casefold()
        ]
    if page := query.get("page"):
        return found[(int(page) - 1) * _PAGE : int(page) * _PAGE]
    return found


def _payments(organisation: _Organisation, query: dict[str, str]) -> list[Json]:
    found = list(organisation.records["Payments"].values())
    where = query.get("where")
    if where:
        match = re.fullmatch(r'Invoice\.InvoiceID=guid\("([0-9a-f-]+)"\)', where)
        if not match:
            raise _invalid(f"Unsupported where: {where}")
        found = [
            p for p in found if cast(Json, p.get("Invoice") or {}).get("InvoiceID") == match[1]
        ]
    return found
