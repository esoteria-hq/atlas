"""Google's monitoring health: whether each selected product tells Atlas of a change as it
happens, is read only as Atlas goes, is still on its first read, or has stopped telling Atlas."""

import json
import sqlite3

from atlas.api.source_health import (
    READ_WHILE_WORKING,
    Health,
    couldnt_reach,
    first_read,
    meanwhile,
    not_set_up,
    not_told,
    stopped,
    told,
    unread,
)
from atlas.integrations import google_channel_bindings as channels
from atlas.integrations import google_event_bindings as bindings
from atlas.store import connections, source_positions, unread_sources

PRODUCTS = {
    "Gmail": "gmail",
    "Calendar": "calendar",
    "Drive": "drive",
}
# Grace period (15 minutes) before surfacing a hosted Gmail mail-read error as interrupted.
_MAIL_PROBLEM_GRACE = 900.0


def describe(
    database: sqlite3.Connection, account: connections.Connection, product: str, now: float
) -> Health | None:
    if account.provider != "google":
        return None
    if product in {"Contacts", "Tasks", "Forms", "Meet"}:
        return Health("none", READ_WHILE_WORKING, None, 0)
    all_bindings = bindings.for_connection(account.id)
    selected = [
        (route, binding)
        for route, binding in all_bindings
        if binding.product == PRODUCTS.get(product)
    ]
    if not selected:
        untold_keys = {
            "Gmail": ("mail",),
            "Calendar": ("google:untold:calendar:primary", "google-wakes:untold:calendar"),
            "Drive": ("google:untold:drive:my-drive",),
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
    positions = [
        source_positions.find(database, account.id, "google-watch:" + route)
        if binding.product == "gmail"
        else source_positions.find(database, account.id, "google:" + route + ":" + resource)
        for route, binding in selected
        for resource in binding.resources
    ]
    found = [position for position in positions if position]
    observed = max(
        (position.last_observed_at for position in found if position.last_observed_at is not None),
        default=None,
    )
    problems = [position.problem for position in found if position.problem] + [
        position.problem
        for position in [
            source_positions.find(database, account.id, "google-wakes:" + route)
            for route, binding in selected
            if binding.product == "calendar"
        ]
        + [source_positions.find(database, account.id, source_positions.collector_key("google"))]
        if position and position.problem
    ]
    if product in unread_sources.products(database, account.id):
        mail = source_positions.find(database, account.id, "mail") if product == "Gmail" else None
        why = mail.problem if mail and mail.problem else "; ".join(problems)
        return Health("interrupted", unread(product, why)[:1000], observed, 0)
    if product == "Gmail":
        mail = source_positions.find(database, account.id, "mail")
        if (
            mail
            and mail.problem
            and (
                mail.last_observed_at is None or now - mail.last_observed_at >= _MAIL_PROBLEM_GRACE
            )
        ):
            problems.append(mail.problem)
    if problems:
        return Health(
            "interrupted", couldnt_reach(product, "; ".join(problems))[:1000], observed, 0
        )
    if not found:
        return Health("needs_setup", first_read(product), None, 0)
    if product == "Gmail" and (watch := _gmail_watch(found, observed, now)) is not None:
        return watch
    push = any(binding.callback_url for _, binding in selected)
    if not push:
        return Health("none", not_told(product), observed, 0)
    if _lapsed_channels(selected, now):
        return Health("interrupted", stopped("Google", f"changes to {product}", "it"), observed, 0)
    return Health("monitoring", told(product), observed, 0)


def _lapsed_channels(selected: list[tuple[str, bindings.Binding]], now: float) -> list[str]:
    lapsed: list[str] = []
    for route, binding in selected:
        # Gmail tells Atlas through its watch (`_gmail_watch`), not channels.
        if not binding.callback_url or binding.product == "gmail":
            continue
        live = {
            channel.resource for channel in channels.for_route(route) if channel.expires_at > now
        }
        lapsed += [resource for resource in binding.resources if resource not in live]
    return lapsed


def _gmail_watch(
    found: list[source_positions.Position], observed: float | None, now: float
) -> Health | None:
    expiries = [
        int(json.loads(position.marker).get("expiration") or 0) / 1000
        for position in found
        if position.marker
    ]
    if not any(expiries):
        return Health(
            "needs_setup",
            "Gmail isn't telling Atlas about new mail yet. Atlas is setting that up; meanwhile, "
            + meanwhile("your mail"),
            observed,
            0,
        )
    if max(expiries) <= now:
        return Health("interrupted", stopped("Gmail", "new mail", "your mail"), observed, 0)
    return None
