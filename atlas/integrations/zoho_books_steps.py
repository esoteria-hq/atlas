"""Books mutations verify customer and currency; failed readback never repeats an accepted write."""

from typing import Any, cast

import httpx

from atlas.integrations import money
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_api import Request, Send, Steps

type Json = dict[str, Any]


def _record(result: Json, family: str) -> Json:
    record = result.get(family)
    if not isinstance(record, dict):
        raise ProviderError("failed", "Zoho Books did not return a record.")
    return cast(Json, record)


async def _customers(send: Send, arguments: Json) -> Json:
    return await send(
        Request(
            "GET",
            "/contacts",
            {"per_page": 100, **arguments, "contact_type": "customer"},
            "GET /contacts",
        )
    )


def _customer_change(update: bool) -> Steps:
    async def change(send: Send, arguments: Json) -> Json:
        identifier = str(arguments.get("customer_id") or "")
        path = f"/contacts/{identifier}" if update else "/contacts"
        body = {"contact_name": arguments["name"], "contact_type": "customer"}
        if "company_name" in arguments:
            body["company_name"] = arguments["company_name"]
        person = {key: arguments[key] for key in ("email", "phone") if key in arguments}
        if person:
            body["contact_persons"] = [{**person, "is_primary_contact": True}]
        return await _write_and_verify(
            send,
            Request("PUT" if update else "POST", path, body),
            "contact",
            "/contacts",
            identifier,
        )

    return change


def _document_change(family: str, update: bool) -> Steps:
    async def change(send: Send, arguments: Json) -> Json:
        plural, id_name = family + "s", family + "_id"
        identifier = str(arguments.get(id_name) or "")
        before: Json = {}
        if update:
            before = _record(await send(Request("GET", f"/{plural}/{identifier}")), family)
            if before.get("status") != "draft":
                raise ProviderError("not_allowed", "Only existing Books drafts can be edited.")
            customer_id = str(before.get("customer_id") or "")
        else:
            customer_id = str(arguments["customer_id"])
        customer = _record(await send(Request("GET", f"/contacts/{customer_id}")), "contact")
        if customer.get("contact_type") != "customer" or customer.get("status") != "active":
            raise ProviderError("not_allowed", "Use an active Zoho Books customer for drafts.")
        currency = str(customer.get("currency_code") or "")
        rows = cast(list[Json], arguments["lines"])
        if not currency or {row["unit_price"]["currency"] for row in rows} != {currency}:
            raise ProviderError(
                "not_allowed", "Every draft line must use the customer's verified currency."
            )
        if update and (
            before.get("currency_code") != currency or before.get("customer_id") != customer_id
        ):
            raise ProviderError("not_allowed", "The draft's customer or currency is inconsistent.")
        line_items: list[Json] = []
        for row in rows:
            price = cast(Json, row["unit_price"])
            line_items.append(
                {
                    "item_id": row["item_id"],
                    "quantity": row.get("quantity", 1),
                    "rate": float(money.as_major(int(price["amount_minor"]), currency)),
                    **{key: row[key] for key in ("description", "tax_id") if key in row},
                }
            )
        body: Json = {"customer_id": customer_id, "line_items": line_items}
        body.update(
            {
                key: arguments[key]
                for key in ("date", "due_date", "expiry_date", "reference_number", "notes", "terms")
                if key in arguments
            }
        )
        path = f"/{plural}/{identifier}" if update else f"/{plural}"
        return await _write_and_verify(
            send,
            Request("PUT" if update else "POST", path, body),
            family,
            f"/{plural}",
            identifier,
            currency=currency,
        )

    return change


async def _write_and_verify(
    send: Send, request: Request, family: str, root: str, identifier: str, *, currency: str = ""
) -> Json:
    result = await send(request)
    accepted_id = ""
    try:
        accepted = _record(result, family)
        returned_id = str(accepted.get(f"{family}_id") or "")
        if (
            not returned_id.isascii()
            or not returned_id.isdecimal()
            or (identifier and returned_id != identifier)
        ):
            raise ProviderError("failed", "Zoho Books did not confirm the saved record ID.")
        accepted_id = returned_id
        verified = _record(await send(Request("GET", f"{root}/{returned_id}")), family)
        if str(verified.get(f"{family}_id") or "") != returned_id:
            raise ProviderError(
                "failed", "Zoho Books returned another record while verifying the change."
            )
        if family in {"invoice", "estimate"} and (
            verified.get("status") != "draft" or verified.get("is_emailed")
        ):
            raise ProviderError("failed", "Zoho Books did not confirm an unsent draft.")
        if not _matches(verified, request.params) or (
            currency and verified.get("currency_code") != currency
        ):
            raise ProviderError("failed", "Zoho Books did not confirm the requested saved fields.")
        return verified
    except (ProviderError, httpx.HTTPError) as error:
        receipt = f" ({family} {accepted_id})" if accepted_id else ""
        raise ProviderError(
            "failed",
            f"Zoho Books accepted the change{receipt}, but Atlas could not verify it. "
            "Check Books before trying again.",
            uncertain=True,
        ) from error


def _matches(actual: object, expected: object) -> bool:
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        found = cast(Json, actual)
        return all(_matches(found.get(key), value) for key, value in cast(Json, expected).items())
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(cast(list[object], actual)) != len(
            cast(list[object], expected)
        ):
            return False
        return all(
            _matches(found, wanted)
            for found, wanted in zip(
                cast(list[object], actual), cast(list[object], expected), strict=True
            )
        )
    if isinstance(expected, str) and expected.isdecimal() and type(actual) is int:
        return str(actual) == expected
    return actual == expected


def steps() -> dict[str, Steps]:
    """Named multi-request actions; post-submit failures never replay a mutation."""
    result: dict[str, Steps] = {
        "customers_list": _customers,
        "customer_create": _customer_change(False),
        "customer_update": _customer_change(True),
    }
    for family in ("invoice", "estimate"):
        result[f"{family}_create"] = _document_change(family, False)
        result[f"{family}_update_draft"] = _document_change(family, True)
    return result
