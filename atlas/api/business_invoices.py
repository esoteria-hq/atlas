"""Bounded read-only invoice and Stripe payment checks retain current account evidence."""

from typing import Any, cast

from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError

PROVIDERS = frozenset({"stripe", "quickbooks", "xero"})


def kinds(reach: Reach) -> tuple[str, ...]:
    return (
        ("invoice", "charge", "refund", "payment_intent")
        if reach.connection.provider == "stripe"
        else ("invoice",)
    )


async def listing(reach: Reach, kind: str) -> list[dict[str, Any]]:
    actions = {
        "invoice": "invoices_list",
        "charge": "charges_list",
        "refund": "refunds_list",
        "payment_intent": "payment_intents_list",
    }
    action = actions[kind]
    definition = reach.finance().catalogue.action(action)
    if definition is None:
        raise ProviderError("not_allowed", "This financial read is unavailable.")
    if reach.connection.provider == "xero" and not set(definition.scopes).issubset(
        reach.connection.scopes
    ):
        raise ProviderError(
            "not_allowed", "The Xero connection lacks this current accounting permission."
        )
    arguments = {"limit": 100} if reach.connection.provider == "stripe" else {}
    answer = await reach.finance().read(reach, action, arguments)
    key = {"stripe": "data", "quickbooks": "Invoice", "xero": "Invoices"}[reach.connection.provider]
    return cast(list[dict[str, Any]], answer.get(key) or [])[:100]


def identifier(reach: Reach, record: dict[str, Any]) -> str:
    key = {"stripe": "id", "quickbooks": "Id", "xero": "InvoiceID"}[reach.connection.provider]
    return str(record.get(key) or "")


async def current(reach: Reach, kind: str, resource: str) -> dict[str, Any]:
    definition = reach.finance().catalogue.action(kind + "_get")
    if (
        reach.connection.provider == "xero"
        and definition
        and not set(definition.scopes).issubset(reach.connection.scopes)
    ):
        raise ProviderError("not_allowed", "This current Xero accounting permission is missing.")
    if kind not in kinds(reach):
        raise ProviderError("not_allowed", "This financial source reference is unsupported.")
    if kind in {"invoice", "charge"}:
        answer = await reach.finance().read(reach, kind + "_get", {kind + "_id": resource})
        if not identifier(reach, answer):
            raise ProviderError(
                "not_found",
                "The current financial record is unavailable; absence is not payment proof.",
            )
        if identifier(reach, answer) != resource:
            raise ProviderError(
                "not_allowed", "The current financial record does not match the requested source."
            )
        return answer
    empty: dict[str, Any] = {}
    return next((r for r in await listing(reach, kind) if identifier(reach, r) == resource), empty)
