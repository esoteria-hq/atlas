"""Scripted fake of QuickBooks Online's accounting API and Intuit's sign-in, served to the engine's
HTTP client in-process.

The fake is an httpx transport, so there is no network and no port: the engine's QuickBooks provider
is built on it (`fake.provider()`, with Esoteria's Intuit app in the key file, or without it when
the fake was made `FakeQuickBooks(clock, app=False)`), and `fake.requests` records every request in
order (method, host, path, its query, its JSON body, the token it carried, its Content-Type).

    fake = FakeQuickBooks(clock)
    fake.add_company(ACME)                                  # a Company, its realm id
    fake.add_user(MAYA, admin_of=ACME.realm)                # an Intuit user, a company admin
    fake.add(ACME.realm, "Customer", {"Id": "1", "DisplayName": "Northwind", ...})
    returned = fake.returned(consent_url, MAYA, ACME)       # code, state and realmId
    fake.change(ACME.realm, "Invoice", "130", Balance=0)    # as someone in QuickBooks, meanwhile

Sign-in: the page at `AUTHORIZE_URL` takes Esoteria's `client_id`, `response_type=code`, the scopes,
a return address and a state (no PKCE), and sends the browser back with a code good once and the
company's `realmId`; only a company admin gets one (`fake.returned` of anyone else is Intuit's
`access_denied`). The token endpoint, with Esoteria's client by HTTP Basic, exchanges the code
(`grant_type=authorization_code`) for an hour's access token and a refresh token; each refresh token
works once and a refresh answers new ones. The revoke endpoint forgets a refresh token and its
access tokens; so does `fake.disconnect(realm)` (an admin disconnecting the app). OpenID's userinfo
answers who signed in, on the production and the sandbox accounts hosts alike.

The API answers on the production host for a company made `sandbox=False` and on the sandbox host
for one made `sandbox=True` (403 on the other), only with a token for that company (401 otherwise):
`GET companyinfo/{realm}`, `preferences`, `query` (`SELECT * FROM <Entity> [WHERE a = 'x' AND b LIKE
'%y%' AND c > '0'] [ORDERBY f [DESC]] [MAXRESULTS n]`), one `customer`, `invoice`, `payment` or
`item` by id (400 "Object Not Found" otherwise, as QuickBooks answers), and `reports/<name>`
(`fake.set_report`). Changes do what QuickBooks does, roughly: `POST customer` (DisplayName unique
across customers whatever its case, else 6240), `POST invoice` (an active customer, items that
exist, each line's Amount its quantity times unit price; a new invoice's Balance is its total and
its EmailStatus `NotSet`), `POST invoice/{id}/send` (an empty `application/octet-stream` body,
`sendTo` in the query or else its BillEmail; sets `EmailStatus` to `EmailSent`). Every record has a
`SyncToken`, bumped by `fake.change`.

A POST's `requestid` query is QuickBooks' idempotency: one seen before for the company answers the
first answer again without doing anything. `fake.busy(method, path, times)` answers that many
matching requests 429 first, having done nothing; `fake.fail_on_its_side(method, path)` answers 500
after doing the change. Paths match as regexes against the part after `/v3/company/<realm>`."""

import base64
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
from atlas.integrations.quickbooks import quickbooks_app

type Json = dict[str, Any]

AUTHORIZE_URL = "https://appcenter.intuit.com/connect/oauth2"
TOKEN_HOST = "oauth.platform.intuit.com"
REVOKE_HOST = "developer.api.intuit.com"
API_HOST = "quickbooks.api.intuit.com"
SANDBOX_API_HOST = "sandbox-quickbooks.api.intuit.com"
ACCOUNTS_HOSTS = frozenset({"accounts.platform.intuit.com", "sandbox-accounts.platform.intuit.com"})
# Esoteria's Intuit app as the key file holds it.
CLIENT_ID = "ABesoteria-intuit-client"
CLIENT_SECRET = "intuit-secret"
TOKEN_LIFE = timedelta(hours=1)
KINDS = ("Customer", "Invoice", "Payment", "Item")


@dataclass(frozen=True)
class Company:
    realm: str
    name: str
    currency: str = "USD"
    sandbox: bool = False


@dataclass(frozen=True)
class IntuitUser:
    sub: str
    email: str
    given_name: str
    family_name: str


@dataclass(frozen=True)
class Recorded:
    method: str
    host: str
    # After `/v3/company/<realm>` for the API ("/invoice/130/send"); the whole path otherwise.
    path: str
    query: dict[str, str]
    body: Json | None
    token: str
    content_type: str | None


@dataclass
class _Company:
    company: Company
    records: dict[str, dict[str, Json]] = field(default_factory=dict[str, dict[str, Json]])
    reports: dict[str, Json] = field(default_factory=dict[str, Json])
    # Each requestid QuickBooks saw, with the status and answer it gave.
    seen: dict[str, tuple[int, Json]] = field(default_factory=dict[str, tuple[int, Json]])


class _Fault(Exception):
    def __init__(self, status: int, code: str, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.detail = status, code, message, detail

    def body(self) -> Json:
        error = {"Message": self.message, "Detail": self.detail or self.message, "code": self.code}
        return {"Fault": {"Error": [error], "type": "ValidationFault"}, "time": "2026-10-12"}


class FakeQuickBooks(httpx.AsyncBaseTransport):
    def __init__(self, clock: Callable[[], datetime], *, app: bool = True) -> None:
        self.requests: list[Recorded] = []
        self.down = False
        self._app = app
        self._clock = clock
        self._companies: dict[str, _Company] = {}
        self._users: dict[str, IntuitUser] = {}
        self._admins: set[tuple[str, str]] = set()
        self._codes: dict[str, tuple[str, str]] = {}
        self._tokens: dict[str, tuple[str, str, datetime]] = {}
        self._refresh_tokens: dict[str, tuple[str, str]] = {}
        self._busy: list[tuple[str, str, int]] = []
        self._on_its_side: set[tuple[str, str]] = set()
        self._ids = itertools.count(1)
        self._numbers = itertools.count(1001)
        self._lock = threading.Lock()

    def provider(self) -> Provider:
        """The engine's QuickBooks provider, on this transport: with Esoteria's Intuit app's
        client, unless the fake was made without it."""
        app = quickbooks_app(CLIENT_ID, CLIENT_SECRET) if self._app else quickbooks_app("", "")
        return Provider(app, httpx.AsyncClient(transport=self))

    def add_company(self, company: Company) -> None:
        self._companies[company.realm] = _Company(company, {kind: {} for kind in KINDS})

    def add_user(self, user: IntuitUser, *, admin_of: str | None = None) -> None:
        self._users[user.sub] = user
        if admin_of is not None:
            self._admins.add((user.sub, admin_of))

    def add(self, realm: str, kind: str, record: Json) -> Json:
        """`record` (QuickBooks' JSON) among the company's `kind` ("Invoice"), with an Id, a
        SyncToken and the company's currency unless it has them."""
        company = self._companies[realm]
        stored = {"Id": str(next(self._ids)), "SyncToken": "0", **record}
        if kind != "Item":
            stored.setdefault("CurrencyRef", {"value": company.company.currency})
        company.records[kind][str(stored["Id"])] = stored
        return stored

    def change(self, realm: str, kind: str, record_id: str, **fields: Any) -> None:
        """The record changed in QuickBooks, by someone else: its SyncToken moves on."""
        record = self._companies[realm].records[kind][record_id]
        record.update(fields)
        record["SyncToken"] = str(int(record["SyncToken"]) + 1)

    def record(self, realm: str, kind: str, record_id: str) -> Json:
        return self._companies[realm].records[kind][record_id]

    def records(self, realm: str, kind: str) -> list[Json]:
        return list(self._companies[realm].records[kind].values())

    def set_report(self, realm: str, name: str, report: Json) -> None:
        self._companies[realm].reports[name] = report

    def sign_in(self, consent_url: str, user: IntuitUser, company: Company) -> str:
        """`user` signs in on Intuit's page `consent_url` opens and picks `company`: the code
        Intuit sends the browser back with."""
        query = self._consent(consent_url)
        assert query["response_type"] == "code"
        code = f"intuit-code-{next(self._ids)}"
        with self._lock:
            self._codes[code] = (company.realm, user.sub)
        return code

    def returned(self, consent_url: str, user: IntuitUser, company: Company) -> dict[str, str]:
        """What the browser comes back to Atlas with: a code, the state and the company's
        realmId for an admin of `company`; Intuit's `access_denied` for anyone else."""
        state = self._consent(consent_url)["state"]
        if (user.sub, company.realm) not in self._admins:
            return {"error": "access_denied", "state": state}
        code = self.sign_in(consent_url, user, company)
        return {"code": code, "state": state, "realmId": company.realm}

    def disconnect(self, realm: str) -> None:
        """An admin disconnects Esoteria's app from the company: its tokens stop working."""
        with self._lock:
            self._tokens = {t: v for t, v in self._tokens.items() if v[0] != realm}
            self._refresh_tokens = {t: v for t, v in self._refresh_tokens.items() if v[0] != realm}

    def busy(self, method: str, path: str, times: int = 1) -> None:
        self._busy.append((method, path, times))

    def fail_on_its_side(self, method: str, path: str) -> None:
        self._on_its_side.add((method, path))

    @property
    def writes(self) -> list[Recorded]:
        """Every change the API was asked for (not a sign-in's)."""
        return [r for r in self.requests if r.method == "POST" and r.host.endswith(API_HOST)]

    @property
    def reads(self) -> list[Recorded]:
        return [r for r in self.requests if r.method == "GET" and r.host.endswith(API_HOST)]

    @property
    def refreshes(self) -> list[Recorded]:
        return [
            r
            for r in self.requests
            if r.body is not None and r.body.get("grant_type") == "refresh_token"
        ]

    def _consent(self, consent_url: str) -> dict[str, str]:
        parts = urlsplit(consent_url)
        assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
        query = dict(parse_qsl(parts.query))
        assert query["client_id"] == CLIENT_ID
        assert query["redirect_uri"] and query["state"]
        return query

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = (await request.aread()).decode()
        host, path = request.url.host, request.url.path
        query = dict(parse_qsl(request.url.query.decode()))
        body = _body(request, content)
        realm, rest = _api_path(path) if host.endswith(API_HOST) else ("", path)
        auth = request.headers.get("authorization", "")
        self.requests.append(
            Recorded(
                request.method,
                host,
                rest,
                query,
                body,
                auth.removeprefix("Bearer "),
                request.headers.get("content-type"),
            )
        )
        if self.down:
            raise httpx.ConnectError("The pretend QuickBooks can't be reached.", request=request)
        if host == TOKEN_HOST:
            return self._oauth(auth, body or {})
        if host == REVOKE_HOST:
            return self._revoke(auth, body or {})
        if host in ACCOUNTS_HOSTS:
            return self._userinfo(auth)
        try:
            return self._api(request.method, host, realm, rest, query, body, auth)
        except _Fault as fault:
            return httpx.Response(fault.status, json=fault.body())

    def _api(
        self,
        method: str,
        host: str,
        realm: str,
        path: str,
        query: dict[str, str],
        body: Json | None,
        auth: str,
    ) -> httpx.Response:
        with self._lock:
            found = self._tokens.get(auth.removeprefix("Bearer "))
        if found is None or found[2] <= self._clock() or found[0] != realm:
            raise _Fault(401, "3200", "AuthenticationFailed", "Token expired or invalid.")
        company = self._companies[realm]
        if (host == SANDBOX_API_HOST) != company.company.sandbox:
            raise _Fault(403, "3100", "ApplicationAuthorizationFailed", "Wrong environment.")
        if self._held(method, path):
            raise _Fault(429, "003001", "ThrottleExceeded", "Too many requests.")
        once = query.get("requestid") if method == "POST" else None
        if once is not None and once in company.seen:
            status, answer = company.seen[once]
            return httpx.Response(status, json=answer)
        answer = self._route(company, method, path, query, body or {})
        failing = any(m == method and re.fullmatch(p, path) for m, p in self._on_its_side)
        status = 500 if failing else 200
        if failing:
            answer = _Fault(500, "10000", "An application error has occurred.").body()
        if once is not None:
            company.seen[once] = (status, answer)
        return httpx.Response(status, json=answer)

    def _held(self, method: str, path: str) -> bool:
        with self._lock:
            for index, (m, p, times) in enumerate(self._busy):
                if m == method and re.fullmatch(p, path) and times > 0:
                    self._busy[index] = (m, p, times - 1)
                    return True
        return False

    def _oauth(self, auth: str, form: Json) -> httpx.Response:
        given = base64.b64decode(auth.removeprefix("Basic ")).decode()
        if not self._app or given != f"{CLIENT_ID}:{CLIENT_SECRET}":
            return httpx.Response(401, json={"error": "invalid_client"})
        with self._lock:
            if form.get("grant_type") == "authorization_code":
                whose = self._codes.pop(str(form.get("code")), None)
                if not form.get("redirect_uri"):
                    whose = None
            elif form.get("grant_type") == "refresh_token":
                whose = self._refresh_tokens.pop(str(form.get("refresh_token")), None)
            else:
                whose = None
            if whose is None:
                return httpx.Response(400, json={"error": "invalid_grant"})
            number = next(self._ids)
            access, refresh = f"intuit-access-{number}", f"intuit-refresh-{number}"
            self._tokens[access] = (*whose, self._clock() + TOKEN_LIFE)
            self._refresh_tokens[refresh] = whose
        return httpx.Response(
            200,
            json={
                "access_token": access,
                "refresh_token": refresh,
                "token_type": "bearer",
                "expires_in": 3600,
                "x_refresh_token_expires_in": 8726400,
                "id_token": "header.payload.signature",
            },
        )

    def _revoke(self, auth: str, body: Json) -> httpx.Response:
        given = base64.b64decode(auth.removeprefix("Basic ")).decode()
        if given != f"{CLIENT_ID}:{CLIENT_SECRET}":
            return httpx.Response(401, json={"error": "invalid_client"})
        with self._lock:
            whose = self._refresh_tokens.pop(str(body.get("token")), None)
            if whose is not None:
                self._tokens = {t: v for t, v in self._tokens.items() if v[:2] != whose}
        return httpx.Response(200)

    def _userinfo(self, auth: str) -> httpx.Response:
        with self._lock:
            found = self._tokens.get(auth.removeprefix("Bearer "))
        if found is None or found[2] <= self._clock():
            return httpx.Response(401, json={"error": "invalid_token"})
        user = self._users[found[1]]
        return httpx.Response(
            200,
            json={
                "sub": user.sub,
                "email": user.email,
                "emailVerified": True,
                "givenName": user.given_name,
                "familyName": user.family_name,
            },
        )

    def _route(
        self, company: _Company, method: str, path: str, query: dict[str, str], body: Json
    ) -> Json:
        parts = path.strip("/").split("/")
        match method, parts:
            case "GET", ["companyinfo", realm] if realm == company.company.realm:
                return {"CompanyInfo": _company_info(company.company), "time": "2026-10-12"}
            case "GET", ["preferences"]:
                currency = {"HomeCurrency": {"value": company.company.currency}}
                prefs = {"CurrencyPrefs": {**currency, "MultiCurrencyEnabled": False}}
                return {"Preferences": prefs}
            case "GET", ["query"]:
                return {"QueryResponse": _queried(company, query["query"]), "time": "2026-10-12"}
            case "GET", [kind, record_id] if kind.capitalize() in KINDS:
                return {kind.capitalize(): _one(company, kind.capitalize(), record_id)}
            case "GET", ["reports", name]:
                return company.reports.get(name) or {"Header": {"ReportName": name}, "Rows": {}}
            case "POST", ["customer"]:
                return {"Customer": self._customer(company, body)}
            case "POST", ["invoice"]:
                return {"Invoice": self._invoice(company, body)}
            case "POST", ["invoice", invoice_id, "send"]:
                return {"Invoice": _sent(company, invoice_id, query)}
            case _:
                raise _Fault(400, "2010", "Unsupported Operation", f"Not supported: {path}")

    def _customer(self, company: _Company, body: Json) -> Json:
        name = str(body.get("DisplayName") or "")
        if not name:
            raise _Fault(400, "2020", "Required param missing", "DisplayName is required.")
        taken = [
            c
            for c in company.records["Customer"].values()
            if c["DisplayName"].casefold() == name.casefold()
        ]
        if taken:
            raise _Fault(
                400,
                "6240",
                "Duplicate Name Exists Error",
                f"The name supplied already exists. : Id={taken[0]['Id']}",
            )
        made = {**body, "Active": True, "Balance": 0}
        return self.add(company.company.realm, "Customer", made)

    def _invoice(self, company: _Company, body: Json) -> Json:
        customer_id = str(cast(Json, body.get("CustomerRef") or {}).get("value"))
        customer = company.records["Customer"].get(customer_id)
        if customer is None or not customer.get("Active", True):
            raise _Fault(400, "6000", "A business validation error has occurred", "Customer")
        total = 0.0
        for line in cast(list[Json], body.get("Line") or []):
            detail = cast(Json, line.get("SalesItemLineDetail") or {})
            item = str(cast(Json, detail.get("ItemRef") or {}).get("value"))
            if item not in company.records["Item"]:
                raise _Fault(400, "6000", "A business validation error has occurred", "Item")
            amount = float(line["Amount"])
            if round(float(detail.get("Qty", 1)) * float(detail["UnitPrice"]), 2) != amount:
                raise _Fault(400, "6070", "Amount calculation incorrect", "Amount != Qty*Price")
            total += amount
        number = str(next(self._numbers))
        made = {
            **body,
            "DocNumber": number,
            "TxnDate": self._clock().date().isoformat(),
            "TotalAmt": round(total, 2),
            "Balance": round(total, 2),
            "EmailStatus": "NotSet",
            "CustomerRef": {"value": customer_id, "name": customer["DisplayName"]},
            "CurrencyRef": customer["CurrencyRef"],
        }
        return self.add(company.company.realm, "Invoice", made)


def _api_path(path: str) -> tuple[str, str]:
    match = re.fullmatch(r"/v3/company/([^/]+)(/.*)", path)
    if not match:
        return "", path
    return match[1], match[2]


def _body(request: httpx.Request, content: str) -> Json | None:
    kind = request.headers.get("content-type", "")
    if kind.startswith("application/json") and content:
        return cast(Json, json.loads(content))
    if kind.startswith("application/x-www-form-urlencoded"):
        return dict(parse_qsl(content))
    return None


def _company_info(company: Company) -> Json:
    return {
        "Id": "1",
        "CompanyName": company.name,
        "LegalName": f"{company.name} LLC",
        "Country": "US",
        "SyncToken": "0",
    }


def _one(company: _Company, kind: str, record_id: str) -> Json:
    found = company.records[kind].get(record_id)
    if found is None:
        said = f"Something you're trying to use has been made inactive or deleted: {kind}"
        raise _Fault(400, "610", "Object Not Found", f"{said} {record_id}")
    return found


def _sent(company: _Company, invoice_id: str, query: dict[str, str]) -> Json:
    invoice = _one(company, "Invoice", invoice_id)
    to = query.get("sendTo") or str(cast(Json, invoice.get("BillEmail") or {}).get("Address", ""))
    if not to:
        raise _Fault(400, "6000", "A business validation error has occurred", "No email address")
    invoice["EmailStatus"] = "EmailSent"
    invoice["BillEmail"] = {"Address": to}
    invoice["DeliveryInfo"] = {"DeliveryType": "Email", "DeliveryTime": "2026-10-12T09:30:00Z"}
    invoice["SyncToken"] = str(int(invoice["SyncToken"]) + 1)
    return invoice


_QUERY = re.compile(
    r"SELECT \* FROM (\w+)(?: WHERE (.+?))?(?: ORDERBY ([\w.]+)(?: (ASC|DESC))?)?"
    r"(?: STARTPOSITION (\d+))?(?: MAXRESULTS (\d+))?",
    re.IGNORECASE,
)
_CONDITION = re.compile(r"([\w.]+) (=|<|>|LIKE) ('(?:[^'\\]|\\.)*'|\w+)", re.IGNORECASE)


def _queried(company: _Company, statement: str) -> Json:
    match = _QUERY.fullmatch(statement.strip())
    if not match:
        raise _Fault(400, "4000", "Error parsing query", statement)
    kind, where, order, direction, start, most = match.groups()
    if kind == "CompanyInfo":
        return {"CompanyInfo": [_company_info(company.company)]}
    found = list(company.records[kind].values())
    for condition in re.split(r" AND ", where or "", flags=re.IGNORECASE) if where else []:
        parsed = _CONDITION.fullmatch(condition.strip())
        if not parsed:
            raise _Fault(400, "4000", "Error parsing query", condition)
        name, operator, value = parsed.groups()
        found = [r for r in found if _holds(_field(r, name), operator.upper(), _value(value))]
    if order:
        found.sort(key=lambda r: str(_field(r, order)), reverse=(direction or "").upper() == "DESC")
    first = int(start or 1)
    found = found[first - 1 :]
    found = found[: int(most)] if most else found
    return {kind: found, "startPosition": first, "maxResults": len(found)} if found else {}


def _field(record: Json, name: str) -> object:
    value: object = record.get(name)
    if isinstance(value, dict):
        return cast(Json, value).get("value")
    return value


def _value(written: str) -> object:
    if written.startswith("'"):
        return re.sub(r"\\(.)", r"\1", written[1:-1])
    return {"true": True, "false": False}.get(written.lower(), written)


def _holds(actual: object, operator: str, wanted: object) -> bool:
    if operator == "LIKE":
        pattern = ".*".join(re.escape(part) for part in str(wanted).split("%"))
        return re.fullmatch(pattern, str(actual or ""), re.IGNORECASE) is not None
    if operator == "=":
        if isinstance(wanted, bool):
            return bool(actual if actual is not None else True) == wanted
        return str(actual) == str(wanted)
    number, limit = float(cast(Any, actual) or 0), float(cast(Any, wanted))
    return number > limit if operator == ">" else number < limit
