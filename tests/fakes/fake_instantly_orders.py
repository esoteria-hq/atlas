"""The done-for-you orders of the scripted fake Instantly (`FakeInstantly.orders`): Instantly's
pre-warmed domains for sale, its free price check (a simulated order), the order itself, the
orders and ordered accounts a workspace lists, and a sending account's names changed.

    fake.orders.pre_warmed("reachacme.com", ["sam", "alex"])   # a domain with two mailboxes
    fake.orders.prices(account_month=10, domain_year=15)        # Instantly's prices, in dollars
    fake.orders.sold_out()                                     # no pre-warmed domain for sale
    fake.orders.getting_ready()                                # what it places isn't ready yet
    fake.orders.ready("sam@reachacme.com")                     # until it is (every one: no args)
    fake.orders.lagging(3)                                     # its next 3 orders lists lag
    fake.orders.keeps("sam@reachacme.com")                     # a cancel leaves it ordered
    fake.orders.placed                                         # every order placed, in order
    fake.orders.cancelled                                      # every mailbox cancelled

As Instantly's API v2 answers them (read 2026-10-16 from api.instantly.ai/openapi/api_v2.json):
`POST /api/v2/dfy-email-account-orders/domains/pre-warmed-up-list` answers the pre-warmed domains
still for sale (`domains`, `domains_with_type` with each one's `account_type`), every extension
unless `extensions` narrows them. `POST /api/v2/dfy-email-account-orders` with `order_type`
`pre_warmed_up` and `items` (each a `domain`; `accounts` is ignored, as the domain's mailboxes are
made already) prices the order: `order_is_valid`, `order_error` (`unavailable_domains`, listed
in `unavailable_domains`, for a domain not for sale), `number_of_accounts_ordered`,
`number_of_domains_ordered`, `price_per_account_per_month`, `price_per_domain_per_year`,
`total_accounts_price_per_month`, `total_domains_price_per_year`, `total_price` (the two added)
and `order_items`, each domain with its mailboxes. With `simulation` true nothing is placed
(`order_placed` false); otherwise a valid order is placed: its domains are sold, the workspace
lists the order (`GET /api/v2/dfy-email-account-orders`: `workspace_id`, `domain`,
`is_pre_warmed_up`, `timestamp_created`, `timestamp_cancelled`) and each mailbox
(`GET /api/v2/dfy-email-account-orders/accounts`: `id`, `email`, `domain`, `first_name`,
`last_name`, ...), and each mailbox is one of its sending accounts at once (`GET
/api/v2/accounts`), active, its warm-up active and its setup done (`status` 1, `warmup_status` 1,
`setup_pending` false), unless `getting_ready()` was asked: then its warm-up is paused and its
setup pending until `ready(...)`. `PATCH /api/v2/accounts/{email}` changes a sending account's
names (404 for an address the workspace has no account for). Both lists page by `limit` and
`starting_after`. `POST /api/v2/dfy-email-account-orders/accounts/cancel` with `accounts` (their
addresses) cancels the workspace's ordered mailboxes among them, for good: each is listed
cancelled (`timestamp_cancelled`) and is no longer a sending account; it answers those it
cancelled (`items`), 404 when it cancelled none.
`FakeInstantly.cut_off`, `fail` and `hold` act on these routes as on any other: an order cut off
is placed, then its connection drops. `lagging(reads)` makes the next `reads` lists of the
workspace's orders leave out every order placed, as a list read before Instantly has caught up.
`keeps(*addresses)` makes a cancel leave those mailboxes ordered, answering without them (`keeps()`
with none: it cancels every one again).
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, cast

import httpx

type Json = dict[str, Any]

ORDERS = "/api/v2/dfy-email-account-orders"
PRE_WARMED = ORDERS + "/domains/pre-warmed-up-list"
ACCOUNTS = ORDERS + "/accounts"
CANCEL = ACCOUNTS + "/cancel"
# When the fake says an order was made, or a mailbox cancelled, as Instantly's timestamps read.
PLACED_AT = "2026-10-09T15:00:00.000Z"
CANCELLED_AT = "2026-11-09T15:00:00.000Z"


@dataclass
class _Domain:
    domain: str
    # Each mailbox's address before the @, with the names Instantly gave it.
    accounts: list[tuple[str, str, str]]
    account_type: int = 1


@dataclass
class DoneForYou:
    """Instantly's done-for-you orders: its domains for sale and what each workspace ordered."""

    _for_sale: list[_Domain] = field(default_factory=list[_Domain])
    _account_month: Decimal = Decimal(10)
    _domain_year: Decimal = Decimal(15)
    # Every order placed, by workspace: its domains, in the order placed.
    placed: list[tuple[str, list[str]]] = field(default_factory=list[tuple[str, list[str]]])
    _orders: list[Json] = field(default_factory=list[Json])
    _accounts: list[Json] = field(default_factory=list[Json])
    # Whether what it places is still getting ready, and each sending account it placed.
    _readying: bool = False
    _sending: list[Json] = field(default_factory=list[Json])
    # Every mailbox cancelled, by workspace: its address, in the order cancelled.
    cancelled: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    # How many more lists of the orders leave out every order placed.
    _lag: int = 0
    # The mailboxes a cancel leaves ordered.
    _kept: set[str] = field(default_factory=set[str])

    def pre_warmed(self, domain: str, prefixes: list[str], *, account_type: int = 1) -> None:
        """A pre-warmed domain for sale with a mailbox for each of `prefixes`, named by Instantly
        (first name the prefix, capitalised; last name "Ready")."""
        accounts = [(prefix, prefix.capitalize(), "Ready") for prefix in prefixes]
        self._for_sale.append(_Domain(domain, accounts, account_type))

    def sold_out(self) -> None:
        """No pre-warmed domain is for sale: Instantly's list is empty, which is no fault."""
        self._for_sale.clear()

    def getting_ready(self) -> None:
        """Each mailbox it places from now is a sending account still getting ready: its warm-up
        paused and its setup pending, until `ready`."""
        self._readying = True

    def ready(self, *addresses: str) -> None:
        """These sending accounts it placed (every one, given none) are active, warm and set up."""
        for account in self._sending:
            if not addresses or account["email"] in addresses:
                account.update(status=1, warmup_status=1, setup_pending=False)

    def keeps(self, *addresses: str) -> None:
        """A cancel leaves these mailboxes ordered (none given: it cancels every one again)."""
        self._kept = set(addresses)

    def lagging(self, reads: int) -> None:
        """The next `reads` lists of the workspace's orders leave out every order placed."""
        self._lag = reads

    def prices(self, *, account_month: float | str, domain_year: float | str) -> None:
        """Instantly's prices, in dollars: a mailbox a month and a domain a year."""
        self._account_month = Decimal(str(account_month))
        self._domain_year = Decimal(str(domain_year))

    def answer(
        self,
        workspace: Any,
        method: str,
        path: str,
        sent: Any,
        params: httpx.QueryParams,
    ) -> httpx.Response | None:
        """Instantly's answer to a request about its done-for-you orders or a sending account's
        names; None for any other request."""
        body = cast(Json, sent) if isinstance(sent, dict) else {}
        if method == "POST" and path == PRE_WARMED:
            return _ok(self._listed(body))
        if method == "POST" and path == ORDERS:
            return self._order(workspace, body)
        if method == "GET" and path == ORDERS:
            mine = [o for o in self._orders if o["workspace_id"] == workspace.id]
            if self._lag:
                self._lag -= 1
                mine = []
            return _ok(_page(mine, params, key="domain"))
        if method == "GET" and path == ACCOUNTS:
            mine = [a for a in self._accounts if a["workspace_id"] == workspace.id]
            shown = [{k: v for k, v in a.items() if k != "workspace_id"} for a in mine]
            return _ok(_page(shown, params, key="id"))
        if method == "POST" and path == CANCEL:
            return self._cancel(workspace, body)
        named = re.fullmatch(r"/api/v2/accounts/([^/]+)", path)
        if method == "PATCH" and named:
            return self._rename(workspace, named[1], body)
        return None

    def _listed(self, body: Json) -> Json:
        extensions = cast(list[str], body.get("extensions") or ["com", "org", "co"])
        listed = [d for d in self._for_sale if d.domain.rsplit(".", 1)[-1] in extensions]
        return {
            "domains": [d.domain for d in listed],
            "domains_with_type": [
                {"domain": d.domain, "account_type": d.account_type} for d in listed
            ],
        }

    def _order(self, workspace: Any, body: Json) -> httpx.Response:
        if body.get("order_type") != "pre_warmed_up":
            return _refused(400, "The fake orders pre-warmed domains only")
        items = cast(list[Json], body.get("items") or [])
        asked = [str(item.get("domain")) for item in items]
        for_sale = {d.domain: d for d in self._for_sale}
        unavailable = [domain for domain in asked if domain not in for_sale]
        ordered = [for_sale[domain] for domain in asked if domain in for_sale]
        valid = bool(asked) and not unavailable
        simulation = bool(body.get("simulation"))
        accounts = sum(len(d.accounts) for d in ordered)
        answer = {
            "order_placed": valid and not simulation,
            "order_is_valid": valid,
            **({} if valid else {"order_error": "unavailable_domains"}),
            "simulation": simulation,
            "unavailable_domains": unavailable,
            **{name: [] for name in _EMPTY},
            "number_of_domains_ordered": len(ordered),
            "number_of_accounts_ordered": accounts,
            "price_per_account_per_month": float(self._account_month),
            "price_per_domain_per_year": float(self._domain_year),
            "total_accounts_price_per_month": float(self._account_month * accounts),
            "total_domains_price_per_year": float(self._domain_year * len(ordered)),
            "total_price": float(self._account_month * accounts + self._domain_year * len(ordered)),
            "total_price_per_month": float(self._account_month * accounts),
            "total_price_per_year": float(self._domain_year * len(ordered)),
            "total_discount": 0,
            "payment_method_last_4_digits": "4242",
            "payment_method_brand": "Visa",
            "payment_method_name_on_card": "Esoteria",
            "order_items": [self._item(d) for d in ordered],
        }
        if valid and not simulation:
            self._place(workspace, ordered)
        return _ok(answer)

    def _item(self, domain: _Domain) -> Json:
        return {
            "domain": domain.domain,
            "accounts": [
                {"email_address_prefix": p, "first_name": f, "last_name": last}
                for p, f, last in domain.accounts
            ],
            "email_provider": domain.account_type,
            "domain_price": float(self._domain_year),
            "accounts_price": float(self._account_month * len(domain.accounts)),
            "total_price": float(self._domain_year + self._account_month * len(domain.accounts)),
            "total_discount": 0,
        }

    def _place(self, workspace: Any, ordered: list[_Domain]) -> None:
        self.placed.append((workspace.id, [d.domain for d in ordered]))
        for domain in ordered:
            self._for_sale.remove(domain)
            self._orders.append(
                {
                    "workspace_id": workspace.id,
                    "domain": domain.domain,
                    "forwarding_domain": None,
                    "forwarding_mode": None,
                    "is_pre_warmed_up": True,
                    "timestamp_cancelled": None,
                    "timestamp_created": PLACED_AT,
                }
            )
            for prefix, first, last in domain.accounts:
                email = f"{prefix}@{domain.domain}"
                self._accounts.append(
                    {
                        "workspace_id": workspace.id,
                        "id": f"dfy-{len(self._accounts) + 1}",
                        "domain": domain.domain,
                        "email": email,
                        "email_provider": domain.account_type,
                        "first_name": first,
                        "last_name": last,
                        "is_pre_warmed_up": True,
                        "timestamp_cancelled": None,
                        "timestamp_created": PLACED_AT,
                    }
                )
                sending = {
                    "email": email,
                    "first_name": first,
                    "last_name": last,
                    "status": 1,
                    "warmup_status": 0 if self._readying else 1,
                    "setup_pending": self._readying,
                }
                self._sending.append(sending)
                workspace.accounts.append(sending)

    def _cancel(self, workspace: Any, body: Json) -> httpx.Response:
        asked = {str(address).lower() for address in cast(list[object], body.get("accounts") or [])}
        mine = [
            a
            for a in self._accounts
            if a["workspace_id"] == workspace.id
            and a["email"] in asked
            and a["email"] not in self._kept
            and not a["timestamp_cancelled"]
        ]
        if not mine:
            return _refused(404, "Resource not found")
        for account in mine:
            account["timestamp_cancelled"] = CANCELLED_AT
            self.cancelled.append((workspace.id, account["email"]))
        gone = {account["email"] for account in mine}
        workspace.accounts[:] = [a for a in workspace.accounts if a["email"] not in gone]
        shown = [{k: v for k, v in a.items() if k != "workspace_id"} for a in mine]
        return _ok({"items": shown})

    def _rename(self, workspace: Any, email: str, body: Json) -> httpx.Response:
        account = next((a for a in workspace.accounts if a["email"] == email), None)
        if account is None:
            return _refused(404, "Account not found")
        for name in ("first_name", "last_name"):
            if name in body:
                account[name] = body[name]
        return _ok(account)


# The lists an order's answer always carries, empty unless the order has such a problem.
_EMPTY = (
    "blacklist_domains",
    "invalid_domains",
    "invalid_forwarding_domains",
    "invalid_accounts",
    "missing_domain_orders",
    "provider_mismatch_domains",
    "unsupported_provider_domains",
    "unavailable_email_providers",
    "domains_without_accounts",
    "free_domains",
)


def _page(items: list[Json], params: httpx.QueryParams, *, key: str) -> Json:
    limit = int(params.get("limit", "10"))
    after = params.get("starting_after")
    start = next((n + 1 for n, item in enumerate(items) if item[key] == after), 0)
    page = items[start : start + limit]
    more = start + limit < len(items)
    return {"items": page, **({"next_starting_after": page[-1][key]} if more and page else {})}


def _ok(body: Json) -> httpx.Response:
    return httpx.Response(200, json=body)


def _refused(status: int, message: str) -> httpx.Response:
    return httpx.Response(
        status, json={"statusCode": status, "error": "Refused", "message": message}
    )
