"""Microsoft's monitoring health: whether each selected product tells Atlas of a change as it
happens, is read only as Atlas goes, is still on its first read, or has stopped telling Atlas."""

import sqlite3

from atlas.api import graph_lifecycle
from atlas.api.graph_observers import position_key as graph_position_key
from atlas.api.source_health import (
    READ_WHILE_WORKING,
    Health,
    couldnt_reach,
    first_read,
    not_set_up,
    not_told,
    stopped,
    told,
)
from atlas.integrations.graph_event_bindings import for_connection
from atlas.store import connections, source_positions

_PRODUCTS = {
    "Outlook": "mail",
    "Calendar": "calendar",
    "OneDrive": "drive",
    "SharePoint": "drive",
    "Teams": "teams",
    "Transcripts": "transcripts",
}


def describe(
    database: sqlite3.Connection, account: connections.Connection, product: str, now: float
) -> Health | None:
    if account.provider != "microsoft":
        return None
    if product not in _PRODUCTS:
        return Health("none", READ_WHILE_WORKING, None, 0)
    all_bindings = for_connection(account.id)
    bindings = [
        (route, bound) for route, bound in all_bindings if bound.product == _PRODUCTS.get(product)
    ]
    positions = [
        source_positions.find(database, account.id, graph_position_key(route, bound))
        for route, bound in bindings
    ]
    latest = (
        max((position.last_observed_at or 0 for position in positions if position), default=0)
        or None
    )
    demands = [
        graph_lifecycle.pending(database, account.id, graph_position_key(route, bound))
        for route, bound in bindings
    ]
    wakes = [
        source_positions.find(database, account.id, "graph-wakes:" + route)
        for route, bound in bindings
        if bound.product == "calendar"
    ]
    failed = next(
        (position.problem for position in positions if position and position.problem), None
    ) or next((wake.problem for wake in wakes if wake and wake.problem), None)
    if failed:
        return Health("interrupted", couldnt_reach(product, failed), latest, 0)
    if any(demands):
        # Microsoft removed what told Atlas of changes, or asked Atlas to sign it in again.
        stopped_here = stopped("Microsoft", f"changes to {product}", "it")
        return Health("interrupted", stopped_here, latest, 0)
    failed = source_positions.collector_problem(database, account.id, "graph") if bindings else None
    if failed:
        return Health("interrupted", couldnt_reach(product, failed), latest, 0)
    if not bindings:
        untold_keys = {
            "Outlook": ("mail",),
            "Calendar": ("graph:untold:calendar:1", "graph-wakes:untold:calendar"),
            "OneDrive": ("graph:untold:drive:1",),
        }.get(product, ())
        untold = [
            pos
            for key in untold_keys
            if (pos := source_positions.find(database, account.id, key)) is not None
        ]
        read = max(
            (pos.last_observed_at for pos in untold if pos.last_observed_at is not None),
            default=None,
        )
        failed = next((pos.problem for pos in untold if pos.problem), None)
        if failed:
            return Health("interrupted", couldnt_reach(product, failed)[:1000], read, 0)
        return Health("none", not_set_up(product, polled=not all_bindings), read, 0)
    if any(bound.subscription_id and bound.expires_at <= now for _route, bound in bindings):
        return Health(
            "interrupted",
            f"Microsoft stopped telling Atlas about changes to {product} when its notices ran "
            "out. Atlas is renewing them, then reads what it missed.",
            latest,
            0,
        )
    if latest is None or any(
        bound.product in {"teams", "transcripts"} and position and position.marker is None
        for (_route, bound), position in zip(bindings, positions, strict=True)
    ):
        return Health("needs_setup", first_read(product), None, 0)
    said = (
        told(product)
        if any(bound.subscription_id for _route, bound in bindings)
        else not_told(product)
    )
    return Health("monitoring", said + _ELSEWHERE.get(product, ""), latest, 0)


_ELSEWHERE = {
    "Teams": " Other chats and channels, Atlas reads while it works.",
    "Transcripts": " Other meetings' transcripts, Atlas reads while it works.",
}
