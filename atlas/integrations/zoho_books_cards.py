"""Zoho Books cards show exact customer edits and constrained sales document draft inputs."""

from typing import Any, cast

from atlas.integrations import money
from atlas.integrations.errors import ProviderError
from atlas.integrations.finance_catalogue import Shown

type Json = dict[str, Any]


def customer(arguments: Json, current: Json) -> Shown:
    """Show only the customer fields this change will submit."""
    fields = tuple(
        (key.replace("_", " ").capitalize(), str(value))
        for key, value in arguments.items()
        if key != "customer_id"
    )
    record = str(arguments.get("name") or current.get("contact_name") or "customer")
    return Shown(record, fields)


def document(arguments: Json, current: Json) -> Shown:
    """Show draft lines and subtotal; Books supplies the verified final taxes and total."""
    customer_name = str(
        current.get("contact_name")
        or current.get("customer_name")
        or current.get("customer_id")
        or arguments.get("customer_id")
    )
    lines: list[tuple[str, str]] = [("Customer", customer_name)]
    currencies = {str(row["unit_price"]["currency"]) for row in arguments["lines"]}
    if currencies != {str(current.get("currency_code") or "")}:
        raise ProviderError(
            "not_allowed", "Use the customer's verified currency on every draft line."
        )
    total = 0
    currency = ""
    for index, row in enumerate(cast(list[Json], arguments["lines"]), 1):
        price = cast(Json, row["unit_price"])
        currency = str(price["currency"]).upper()
        quantity = int(row.get("quantity", 1))
        total += int(price["amount_minor"]) * quantity
        each = money.money(int(price["amount_minor"]), currency)
        title = str(row.get("description") or f"Item {row['item_id']}")
        tax = f"; tax {row['tax_id']}" if row.get("tax_id") else ""
        lines.append((f"Line {index}", f"{title}: {quantity} × {each['display']}{tax}"))
    lines.extend(
        (key.replace("_", " ").capitalize(), str(arguments[key]))
        for key in ("date", "due_date", "expiry_date", "reference_number", "notes", "terms")
        if key in arguments
    )
    lines.append(("Delivery", "Save as draft; not sent"))
    return Shown(
        customer_name,
        tuple(lines),
        money.money(total, currency),
        ("Shown amount is the line subtotal before provider-computed taxes.",),
    )


def made(arguments: Json, answer: Json) -> str:
    """Describe the verified saved record without suggesting it was sent or paid."""
    if "contact_id" in answer:
        return (
            f"Zoho Books saved customer {answer.get('contact_name')} (id {answer['contact_id']})."
        )
    family = "invoice" if "invoice_id" in answer else "estimate"
    identifier = answer.get(f"{family}_number") or answer.get(f"{family}_id")
    return f"Zoho Books saved draft {family} {identifier}. It was not sent."
