"""Books requests bind region and organization, classify errors and normalize financial amounts."""

import re
from typing import Any, cast

import httpx

from atlas.apps_books import BOOKS_BASES
from atlas.authority import check_research
from atlas.crm_account import CrmAccount
from atlas.integrations import money
from atlas.integrations.errors import ProviderError, provider_error, retry_after
from atlas.integrations.finance_api import Request

type Json = dict[str, Any]
_PATH = re.compile(
    r"/(organizations(?:/[0-9]+)?|users/me|contacts(?:/[0-9]+)?|"
    r"invoices(?:/[0-9]+)?|estimates(?:/[0-9]+)?|items|settings/currencies|settings/taxes)"
)
_AMOUNTS = frozenset(
    {
        "rate",
        "total",
        "sub_total",
        "tax_total",
        "balance",
        "outstanding_receivable_amount",
        "unused_credits_receivable_amount",
        "discount_amount",
        "shipping_charge",
        "adjustment",
        "item_total",
        "tax_amount",
        "price",
        "purchase_rate",
    }
)


def binding(account: CrmAccount) -> str:
    """Return a fixed-region organization selector from the verified account, never a URL."""
    region = next((key for key, base in BOOKS_BASES.items() if base == account.address), "")
    if not region or not account.id.isascii() or not account.id.isdecimal():
        raise ProviderError("needs_reconnect", "Reconnect Zoho Books to verify its organization.")
    return f"{region}:{account.id}"


async def send(http: httpx.AsyncClient, token: str, request: Request, *, once: str | None) -> Json:
    """Send one bounded Books request; never infer idempotency or accept account overrides."""
    region, _, organization = request.at.partition(":")
    if region not in BOOKS_BASES or not organization.isascii() or not organization.isdecimal():
        raise ProviderError("needs_reconnect", "Reconnect Zoho Books to verify its organization.")
    if not _PATH.fullmatch(request.path) or request.method not in {"GET", "POST", "PUT"}:
        raise ProviderError(
            "not_allowed", "This Zoho Books operation is outside Atlas's catalogue."
        )
    if (
        request.path.startswith("/organizations/")
        and request.path != f"/organizations/{organization}"
    ):
        raise ProviderError("not_allowed", "This is another Zoho Books organization.")
    if "organization_id" in request.params or "send" in request.params:
        raise ProviderError(
            "not_allowed", "Books organization and delivery options are engine controlled."
        )
    query = {"organization_id": organization}
    headers = {"Authorization": f"Zoho-oauthtoken {token}", "Accept": "application/json"}
    path = f"/organizations/{organization}" if request.path == "/organizations" else request.path
    url = BOOKS_BASES[region] + path
    check_research()
    if request.method == "GET":
        response = await http.get(url, params={**request.params, **query}, headers=headers)
    else:
        body = dict(request.params)
        if request.path.startswith(("/invoices", "/estimates")):
            query["send"] = "false"
            body["send"] = False
        response = await http.request(request.method, url, params=query, json=body, headers=headers)
    if not response.is_success:
        if response.status_code == 429:
            raise ProviderError(
                "rate_limited",
                "Zoho Books is asking Atlas to slow down.",
                retry_after=retry_after(response),
                status=429,
            )
        raise provider_error("Zoho Books", response)
    try:
        body: object = response.json()
    except ValueError as error:
        raise ProviderError(
            "failed", "Zoho Books sent an unreadable result.", uncertain=request.method != "GET"
        ) from error
    if not isinstance(body, dict) or type(cast(Json, body).get("code")) is not int:
        raise ProviderError(
            "failed", "Zoho Books did not confirm the result.", uncertain=request.method != "GET"
        )
    answer = cast(Json, body)
    if answer["code"] != 0:
        raise ProviderError(
            "failed",
            f"Zoho Books refused: {answer.get('message') or answer['code']}",
            status=response.status_code,
        )
    return answer


def in_money(answer: Json) -> Json:
    """Normalize documented amount fields in their record currency, inherited by line items."""

    def convert(value: object, inherited: str = "") -> object:
        if isinstance(value, list):
            return [convert(item, inherited) for item in cast(list[object], value)]
        if not isinstance(value, dict):
            return value
        fields = cast(Json, value)
        currency = str(fields.get("currency_code") or inherited)
        return {
            key: money.from_major(str(item), currency)
            if currency
            and key in _AMOUNTS
            and isinstance(item, int | float)
            and not isinstance(item, bool)
            else convert(item, currency)
            for key, item in fields.items()
        }

    return cast(Json, convert(answer))
