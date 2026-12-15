"""Which connected apps tell Atlas of a change, and how each is doing: set up and telling Atlas,
waiting on setup, interrupted, or an app that tells Atlas nothing."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import asdict
from typing import TYPE_CHECKING, cast

from atlas import config
from atlas.api import (
    device_source_health,
    github_source_health,
    google_source_health,
    graph_source_health,
    slack_source_health,
)
from atlas.api.contracts.sources import (
    SourceCapability,
    SourceHealth,
    SourceListParams,
    SourceListResult,
    SourceProduct,
    SourceProvider,
    SourceState,
)
from atlas.api.linear_events import accepted
from atlas.api.method_answers import rpc
from atlas.api.source_health import Health
from atlas.integrations.linear_events import for_connection
from atlas.integrations.providers import products
from atlas.integrations.sign_out_reasons import SignOutReason
from atlas.proactive.capabilities import catalogue
from atlas.proactive.capability_details import products as product_details
from atlas.store import device_watches, devices, linear_events, routines, source_positions
from atlas.store.connections import Connection, list_connections
from atlas.tools.services import DeviceLine

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_ACCOUNT_HEALTH: tuple[Callable[[sqlite3.Connection, Connection, float], Health | None], ...] = (
    slack_source_health.describe,
    github_source_health.describe,
)


async def listing(connection: RpcConnection, params: SourceListParams) -> SourceListResult:
    return describe(
        connection.database, connection.devices, connection.accounts.clock().timestamp()
    )


def describe(
    database: sqlite3.Connection, device_lines: DeviceLine | None, now: float
) -> SourceListResult:
    """The current Profile's declarations and installed health; neither grants read permission."""
    capabilities = catalogue()
    by_provider = {entry.provider: entry for entry in capabilities}
    health: list[SourceHealth] = []
    for account in list_connections(database):
        capability = by_provider[account.provider]
        state: SourceState = (
            "none"
            if capability.transport == "none"
            else "unavailable"
            if capability.transport == "unavailable"
            else "needs_setup"
        )
        observed, pending = None, 0
        reason = account.problem or capability.reason
        if account.provider == "linear":
            state, reason, observed, pending = _linear_account_state(database, account)
        for account_health in _ACCOUNT_HEALTH:
            if result := account_health(database, account, now):
                state, reason, observed, pending = result
        account_products = _account_products(account)
        blocked_products = (
            products(account.provider, account.blocked_scopes, account.settings)
            if account.blocked_scopes
            else []
        )
        sign_out_reason = (
            cast(SignOutReason | None, account.sign_out_reason)
            if account.state == "needs_reconnect"
            else None
        )
        for product in account_products:
            product_state, product_reason, product_observed = state, reason, observed
            for result in (
                google_source_health.describe(database, account, product, now),
                graph_source_health.describe(database, account, product, now),
            ):
                if result:
                    product_state, product_reason, product_observed, pending = result
            setting_up = _setup_problem(database, account.id, account.provider, product)
            if setting_up and setting_up.problem:
                product_state, product_reason = "needs_setup", setting_up.problem
            if not config.proactivity_settings().enabled:
                product_state, product_reason = "paused", "Proactive observation is paused."
            if not config.finance_switched_on(account.provider):
                product_state, product_reason = "unavailable", "This app is disabled."
            health.append(
                SourceHealth(
                    connection_id=account.id,
                    provider=cast(SourceProvider, account.provider),
                    product=product,
                    state="interrupted" if account.state == "needs_reconnect" else product_state,
                    reason=product_reason,
                    pending=pending,
                    last_observed_at=product_observed,
                    sign_out_reason=sign_out_reason,
                    blocked_products=blocked_products,
                )
            )
    return SourceListResult(
        catalogue=[
            SourceCapability(
                provider=cast(SourceProvider, entry.provider),
                transport=entry.transport,
                reason=entry.reason,
                products=list(entry.products),
                details=[
                    SourceProduct.model_validate(asdict(product))
                    for product in product_details(entry.provider, entry.transport, entry.products)
                ],
            )
            for entry in capabilities
        ],
        connections=health + _devices(database, device_lines),
    )


def _linear_account_state(database: sqlite3.Connection, account: Connection) -> Health:
    observed, pending, problem = _linear_health(database, account.id)
    bound = any(
        accepted(routines.find(database, binding.routine_id), binding)
        for binding in for_connection(account.id)
    )
    if not bound:
        return Health(
            "needs_setup",
            "No current accepted Linear event binding is enabled.",
            observed,
            pending,
        )
    if "read" not in account.scopes:
        return Health(
            "needs_setup", "Current Linear read permission is not verified.", observed, pending
        )
    if problem:
        return Health(
            "interrupted",
            "Linear access is interrupted; pending verified changes remain for retry. " + problem,
            observed,
            pending,
        )
    return Health(
        "monitoring",
        "Linear tells Atlas when an issue you're assigned to, created or follow changes.",
        observed,
        pending,
    )


_SETUP_PRODUCT_KEY: dict[tuple[str, str], str] = {
    ("google", "Gmail"): "gmail",
    ("google", "Calendar"): "calendar",
    ("google", "Drive"): "drive",
    ("microsoft", "Mail"): "mail",
    ("microsoft", "Outlook"): "mail",
    ("microsoft", "Calendar"): "calendar",
    ("microsoft", "Files"): "drive",
    ("microsoft", "OneDrive"): "drive",
    ("microsoft", "SharePoint"): "drive",
    ("microsoft", "Teams"): "teams",
}


def _setup_problem(
    database: sqlite3.Connection, connection_id: str, provider: str, product: str
) -> source_positions.Position | None:
    if product_key := _SETUP_PRODUCT_KEY.get((provider, product)):
        found = source_positions.find(database, connection_id, f"instant:{provider}:{product_key}")
        if found and found.problem:
            return found
    return source_positions.find(database, connection_id, "instant:" + provider)


_DEVICE_NAMES = {
    "apple_notes": "Apple Notes",
    "imessage": "iMessage",
    "mac_files": "Files",
    "obsidian": "Obsidian",
}
_ANY_PLATFORM = {"obsidian"}


def _devices(database: sqlite3.Connection, device_lines: DeviceLine | None) -> list[SourceHealth]:
    selected = {(w.device_id, w.connector) for w in device_watches.listed(database) if w.enabled}
    result: list[SourceHealth] = []
    for device in devices.listed(database):
        for connector, product in _DEVICE_NAMES.items():
            if (device.id, connector) not in selected:
                continue
            if device.platform != "macos" and connector not in _ANY_PLATFORM:
                continue
            online = bool(
                device_lines
                and any(d.device_id == device.id for d in device_lines.switched_on(connector))
            )
            state: SourceState
            observed = None
            if connector not in device.connectors:
                state, reason = "unavailable", "This connector is switched off on this Device."
            elif not online:
                state, reason = (
                    "unavailable",
                    "This Device is offline; scoped checks wait for access.",
                )
            elif selection := device_source_health.describe(database, device.id, connector):
                state, reason, observed, _pending = selection
            else:
                continue
            if not config.proactivity_settings().enabled:
                state, reason = "paused", "Proactive observation is paused."
            result.append(
                SourceHealth(
                    connection_id=device.id,
                    provider=cast(SourceProvider, connector),
                    product=product,
                    state=state,
                    reason=reason,
                    last_observed_at=observed,
                )
            )
    return result


def _account_products(account: Connection) -> list[str]:
    result = products(account.provider, account.scopes, account.settings) or [account.provider]
    if account.provider == "microsoft":
        from atlas.integrations.graph_event_bindings import for_connection

        if any(binding.product == "transcripts" for _, binding in for_connection(account.id)):
            result.append("Transcripts")
    return result


def _linear_health(
    database: sqlite3.Connection, connection_id: str
) -> tuple[float | None, int, str | None]:
    observed, pending, problem = linear_events.health(database, connection_id)
    untold = source_positions.find(database, connection_id, "linear:untold")
    if untold and untold.last_observed_at is not None:
        observed = max(observed or 0.0, untold.last_observed_at)
    row = database.execute(
        "SELECT problem FROM source_positions WHERE connection_id=? "
        "AND problem IS NOT NULL AND (product LIKE 'startup:linear:%' "
        "OR product IN ('collector:linear-startup', 'linear:untold')) LIMIT 1",
        (connection_id,),
    ).fetchone()
    return observed, pending, problem or (row[0] if row else None)


SOURCE_ANSWERS = (
    rpc("source.list", listing, "Observation capability and current health for connected sources."),
)
