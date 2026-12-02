"""Instantly's done-for-you orders through its API v2, in the Atlas-supplied workspace in
Esoteria's Instantly account
(docs/adr/2026-10-15-stackless-uses-blitz-for-data-and-instantly-for-mailboxes.md): the pre-warmed
domains for sale, the free price check of an exact order of them (a simulated order: nothing
placed, nothing charged), placing it, the orders and ordered mailboxes the workspace lists (how an
order whose answer was lost is looked for), its sending accounts and whether each can send yet,
a sending account's names, and cancelling ordered mailboxes when the rep's months end unrenewed.

As Instantly's published API reads (api.instantly.ai/openapi/api_v2.json, read 2026-10-16):
`POST /dfy-email-account-orders/domains/pre-warmed-up-list` lists the pre-warmed domains for sale
with each one's mailbox product (`account_type`: 1 Google and 2 AirMail are priced per mailbox a
month, up to 5 a domain; 3 Microsoft carries 50 to 100 a domain, priced by the domain, which Atlas
doesn't buy); an empty list is no fault. `POST /dfy-email-account-orders` with `order_type`
`pre_warmed_up` and `items` of `domain`s orders those domains with the mailboxes Instantly made on
them (their `accounts` can't be chosen), `simulation: true` only pricing it; its answer says
whether it was placed and valid (`order_placed`, `order_is_valid`, `order_error`), how many
mailboxes and domains it holds, the price a mailbox a month and a domain a year, the totals
(`total_price` is a month of the mailboxes and a year of the domains) and each domain's mailboxes
(`order_items`). It gives no order id. `GET /dfy-email-account-orders` lists the workspace's orders
(`domain`, `timestamp_created`, `timestamp_cancelled`) and `GET
/dfy-email-account-orders/accounts` its ordered mailboxes (`email`, `domain`), both paged by
`limit` (at most 100) and `starting_after`. `PATCH /accounts/{email}` sets a sending account's
`first_name` and `last_name`, the name its emails go out under. `GET /accounts` lists the
workspace's sending accounts (paged the same way), each with `status` (1 active; 2 paused, 3
paused for maintenance, negative an error), `warmup_status` (1 active; 0 paused, negative banned
or suspended) and `setup_pending`. Instantly publishes no "warm-up done": a pre-warmed account
comes warm, so one active, warming healthily and set up is as ready to send as Instantly says.
`POST /dfy-email-account-orders/accounts/cancel` with `accounts` (their addresses) cancels ordered
mailboxes, answering the ones it cancelled (`items`, each with its `email` and
`timestamp_cancelled`); cancelling permanently deletes every Unibox email and conversation of
theirs at Instantly (developer.instantly.ai/api-reference/dfyemailaccountorder/
cancel-dfy-email-accounts, read 2026-10-16). Instantly publishes no way to price or renew ordered
mailboxes: it bills them monthly until they are cancelled.
Every request goes as `instantly.request` sends it; amounts come back in exact millionths of a
dollar."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, cast
from urllib.parse import quote

import httpx

from atlas.integrations import instantly
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_objects

type Json = dict[str, Any]

ORDERS = "/dfy-email-account-orders"
# The provider every charge for Atlas mailboxes names in the Atlas balance's ledger, and the
# Atlas-supplied connection's.
PROVIDER = "instantly"
# The price list's units for what an order costs Esoteria: a mailbox a month, a domain a year.
MAILBOX_MONTH = "instantly_mailbox_month"
DOMAIN_YEAR = "instantly_domain_year"
# The mailbox products priced a mailbox a month: Google and AirMail.
PER_MAILBOX = frozenset({1, 2})
# A list's pages Atlas reads at most, a hundred at a time.
_PAGES = 50


@dataclass(frozen=True)
class PreWarmed:
    """A pre-warmed domain for sale, and its mailbox product."""

    domain: str
    account_type: int


@dataclass(frozen=True)
class Mailbox:
    address: str
    domain: str


@dataclass(frozen=True)
class SendingAccount:
    """A sending account the workspace lists: its address, and whether it can send now (active,
    its warm-up running healthily, its setup done)."""

    address: str
    ready: bool


@dataclass(frozen=True)
class Order:
    """Instantly's answer to an order of pre-warmed domains, placed or only priced: its prices in
    millionths of a dollar, a mailbox a month and a domain a year, each one and in all; None for a
    price a placed order's answer left out (a price check never leaves one out)."""

    placed: bool
    valid: bool
    # Why it isn't valid, in Instantly's word for it (`unavailable_domains`); None when it is.
    problem: str | None
    domains: tuple[str, ...]
    mailboxes: tuple[Mailbox, ...]
    mailbox_month: int | None
    domain_year: int | None
    mailboxes_a_month: int | None
    domains_a_year: int | None
    total: int | None


@dataclass(frozen=True)
class Placed:
    """An order of the workspace's as Instantly lists it: its domain, and when it was made and
    cancelled (None while it isn't)."""

    domain: str
    created: str
    cancelled: str | None


async def pre_warmed(http: httpx.AsyncClient, key: str) -> list[PreWarmed]:
    """The pre-warmed domains for sale now, every extension, in Instantly's order."""
    answer = await instantly.request(
        http, key, "POST", ORDERS + "/domains/pre-warmed-up-list", body={}
    )
    return [
        PreWarmed(str(each["domain"]).lower(), int(each.get("account_type") or 1))
        for each in json_objects(answer.get("domains_with_type"))
        if each.get("domain")
    ]


async def price_check(http: httpx.AsyncClient, key: str, domains: Sequence[str]) -> Order:
    """Instantly's price for ordering exactly `domains`, with nothing placed or charged. Raises
    ProviderError when it calls the order valid but leaves a price out."""
    return await _ordered(http, key, domains, simulation=True)


async def place(http: httpx.AsyncClient, key: str, domains: Sequence[str]) -> Order:
    """Order `domains` with their mailboxes, once: Instantly charges Esoteria's card. Raises
    ProviderError and httpx errors as `instantly.request` does; one cut off may have been
    placed."""
    return await _ordered(http, key, domains, simulation=False)


async def orders(http: httpx.AsyncClient, key: str) -> list[Placed]:
    """Every order the workspace lists, cancelled ones too."""
    return [
        Placed(
            str(item["domain"]),
            str(item.get("timestamp_created") or ""),
            item.get("timestamp_cancelled"),
        )
        for item in await _every(http, key, ORDERS)
        if item.get("domain")
    ]


async def ordered_mailboxes(http: httpx.AsyncClient, key: str) -> list[Mailbox]:
    """Every mailbox the workspace ordered that isn't cancelled."""
    return [
        Mailbox(str(item["email"]).lower(), str(item["domain"]).lower())
        for item in await _every(http, key, ORDERS + "/accounts")
        if item.get("email") and item.get("domain") and not item.get("timestamp_cancelled")
    ]


async def sending_accounts(http: httpx.AsyncClient, key: str) -> list[SendingAccount]:
    """Every sending account the workspace lists, and whether each can send now."""
    return [
        SendingAccount(
            str(item["email"]).lower(),
            item.get("status") == 1
            and item.get("warmup_status") == 1
            and item.get("setup_pending") is not True,
        )
        for item in await _every(http, key, "/accounts")
        if item.get("email")
    ]


async def name_account(
    http: httpx.AsyncClient, key: str, address: str, first_name: str, last_name: str
) -> None:
    """The sending account's emails go out under this name. Raises ProviderError (`not_found`
    while the workspace has no sending account for it yet)."""
    body = {"first_name": first_name, "last_name": last_name}
    await instantly.request(http, key, "PATCH", f"/accounts/{quote(address, safe='@')}", body=body)


async def cancel(http: httpx.AsyncClient, key: str, addresses: Sequence[str]) -> list[str]:
    """Cancel these ordered mailboxes, for good: Instantly deletes their Unibox mail with them.
    The addresses it cancelled. Raises ProviderError and httpx errors as `instantly.request`
    does."""
    body = {"accounts": list(addresses)}
    answer = await instantly.request(http, key, "POST", ORDERS + "/accounts/cancel", body=body)
    return [
        str(item["email"]).lower()
        for item in json_objects(answer.get("items"))
        if item.get("email")
    ]


async def _ordered(
    http: httpx.AsyncClient, key: str, domains: Sequence[str], *, simulation: bool
) -> Order:
    body: Json = {
        "order_type": "pre_warmed_up",
        "items": [{"domain": domain} for domain in domains],
        "simulation": simulation,
    }
    answer = await instantly.request(http, key, "POST", ORDERS, body=body)
    items = json_objects(answer.get("order_items"))
    mailboxes = tuple(
        Mailbox(
            f"{account['email_address_prefix']}@{item['domain']}".lower(),
            str(item["domain"]).lower(),
        )
        for item in items
        for account in json_objects(item.get("accounts"))
        if account.get("email_address_prefix")
    )
    valid = bool(answer.get("order_is_valid"))
    if simulation and valid and any(answer.get(name) is None for name in _PRICES):
        # Priced at nothing, the quote would undercharge for what Instantly bills; a placed
        # order is kept as placed whatever its answer left out, charged at its quote's price.
        raise ProviderError("failed", "Instantly left a price out of the order; try again later.")
    return Order(
        placed=bool(answer.get("order_placed")),
        valid=valid,
        problem=answer.get("order_error") or (None if answer.get("order_is_valid") else "invalid"),
        domains=tuple(str(item["domain"]).lower() for item in items if item.get("domain")),
        mailboxes=mailboxes,
        mailbox_month=_micro(answer.get("price_per_account_per_month")),
        domain_year=_micro(answer.get("price_per_domain_per_year")),
        mailboxes_a_month=_micro(answer.get("total_accounts_price_per_month")),
        domains_a_year=_micro(answer.get("total_domains_price_per_year")),
        total=_micro(answer.get("total_price")),
    )


_PRICES = (
    "price_per_account_per_month",
    "price_per_domain_per_year",
    "total_accounts_price_per_month",
    "total_domains_price_per_year",
    "total_price",
)


async def _every(http: httpx.AsyncClient, key: str, path: str) -> list[Json]:
    """Every item of a list Instantly pages by `starting_after`."""
    items: list[Json] = []
    after: str | None = None
    seen: set[str] = set()
    for _ in range(_PAGES):
        params: dict[str, Any] = {"limit": 100, **({"starting_after": after} if after else {})}
        page = await instantly.request(http, key, "GET", path, params=params)
        raw: object = page.get("items")
        if not isinstance(raw, list) or any(
            not isinstance(item, dict) for item in cast(list[object], raw)
        ):
            raise ProviderError("failed", "The mailbox inventory is incomplete; try again later.")
        found = json_objects(cast(list[object], raw))
        items.extend(found)
        following: object = page.get("next_starting_after")
        if not following:
            return items
        if not found or not isinstance(following, str) or following in seen:
            raise ProviderError("failed", "The mailbox inventory is incomplete; try again later.")
        after = following
        seen.add(after)
    raise ProviderError("failed", "The mailbox inventory is incomplete; try again later.")


def _micro(dollars: object) -> int | None:
    """Dollars as Instantly writes them (a number), in exact millionths; None when it gave none.
    Raises ProviderError for one that isn't a number."""
    if dollars is None:
        return None
    try:
        amount = Decimal(str(dollars))
    except InvalidOperation as error:
        raise ProviderError(
            "failed", f"Instantly gave a price that isn't one: {dollars!r}."
        ) from error
    return int((amount * 1_000_000).quantize(Decimal(1), rounding=ROUND_HALF_UP))
