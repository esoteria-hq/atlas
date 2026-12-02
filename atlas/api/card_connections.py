"""Exact connection identity and declared provider compatibility for an approval card."""

from collections.abc import Sequence
from typing import cast

from atlas.card_kinds import facts
from atlas.store.approvals import Card, JsonObject
from atlas.store.connections import PROVIDER_NAMES, Connection
from atlas.tools import registry


def connection_of(card: Card, connected: Sequence[Connection]) -> Connection | None:
    """The named connection only when its provider also matches the card's action."""
    own = next((account for account in connected if account.id == card.connection_id), None)
    if own is None:
        return None
    kind = facts(card.kind)
    if card.kind == "crm.change":
        providers = _named(card.payload.get("crm"))
    elif kind.account_providers:
        providers = set(kind.account_providers)
    elif kind.request_provider:
        providers = {kind.request_provider}
    elif kind.mac_app:
        providers = {kind.mac_app}
    elif (namespace := registry.namespace_of(str(card.payload.get("tool") or ""))) == "apps":
        # An app's action names its app in its call: a custom connection's is "custom_mcp".
        arguments = card.payload.get("arguments")
        providers = _named(
            cast(JsonObject, arguments).get("app") if isinstance(arguments, dict) else None
        )
    elif namespace:
        providers = {namespace}
    else:
        providers = _named(card.payload.get("provider")) or _named(card.payload.get("app"))
    return own if own.provider in providers else None


def _named(value: object) -> set[str]:
    named = str(value or "").casefold()
    return {
        provider
        for provider, name in PROVIDER_NAMES.items()
        if named in {provider.casefold(), name.casefold()}
    }
