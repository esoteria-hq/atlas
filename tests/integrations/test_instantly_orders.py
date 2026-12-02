"""Mailbox inventory never treats partial or malformed provider listings as proof of absence."""

import httpx
import pytest

from atlas.integrations import instantly_orders
from atlas.integrations.errors import ProviderError


@pytest.mark.parametrize("fault", ["empty", "repeated", "cycle", "limit", "missing", "malformed"])
@pytest.mark.anyio
async def test_incomplete_inventory_refuses_absence(fault: str) -> None:
    requests = 0

    def answer(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        item = {"email": f"rep{requests}@acme.com", "domain": "acme.com"}
        cursor = (
            "same"
            if fault == "repeated"
            else str(requests % 2)
            if fault == "cycle"
            else str(requests)
        )
        body: dict[str, object] = {"items": [item], "next_starting_after": cursor}
        if fault == "empty":
            body["items"] = []
        elif fault == "missing":
            body = {}
        elif fault == "malformed":
            body["items"] = [None]
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        with pytest.raises(ProviderError):
            await instantly_orders.ordered_mailboxes(http, f"test-inventory-{fault}")
    assert requests <= 50


@pytest.mark.anyio
async def test_complete_paginated_inventory_keeps_every_mailbox() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        second = request.url.params.get("starting_after") == "next"
        item = {"email": "second@acme.com" if second else "first@acme.com", "domain": "acme.com"}
        return httpx.Response(
            200, json={"items": [item], "next_starting_after": None if second else "next"}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        found = await instantly_orders.ordered_mailboxes(http, "test-complete-inventory")
    assert [mailbox.address for mailbox in found] == ["first@acme.com", "second@acme.com"]


_PRICES = {
    "price_per_account_per_month": 4.5,
    "price_per_domain_per_year": 12,
    "total_accounts_price_per_month": 13.5,
    "total_domains_price_per_year": 12,
    "total_price": 25.5,
}


def _order_answer(**body: object) -> httpx.MockTransport:
    item = {"domain": "acme.com", "accounts": [{"email_address_prefix": "maya"}]}
    return httpx.MockTransport(lambda _: httpx.Response(200, json={"order_items": [item], **body}))


@pytest.mark.parametrize("missing", list(_PRICES))
@pytest.mark.anyio
async def test_a_valid_order_missing_a_price_is_refused_not_priced_at_nothing(
    missing: str,
) -> None:
    prices = {name: value for name, value in _PRICES.items() if name != missing}
    transport = _order_answer(order_is_valid=True, **prices)

    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(ProviderError):
            await instantly_orders.price_check(http, "test-missing-price", ["acme.com"])


@pytest.mark.anyio
async def test_an_invalid_order_needs_no_prices() -> None:
    transport = _order_answer(order_is_valid=False, order_error="Domain taken")

    async with httpx.AsyncClient(transport=transport) as http:
        order = await instantly_orders.price_check(http, "test-invalid", ["acme.com"])

    assert not order.valid and order.problem == "Domain taken"


@pytest.mark.anyio
async def test_a_placed_order_missing_a_price_says_so_never_priced_at_nothing() -> None:
    # Priced at 0, the order would be charged its markup alone (`mailbox_orders._cost`); None
    # charges it at its quote's price.
    prices = {
        name: value for name, value in _PRICES.items() if name != "price_per_account_per_month"
    }
    transport = _order_answer(order_is_valid=True, order_placed=True, **prices)

    async with httpx.AsyncClient(transport=transport) as http:
        order = await instantly_orders.place(http, "test-placed-missing-price", ["acme.com"])

    assert order.placed and order.mailbox_month is None
