"""Engine start, and the computer waking from sleep (`wake_catch_up`), wakes each installed source
once, and the mailbox reader of each connected account Atlas may read mail in, notice or not.
Google and Microsoft resume their cursors; Slack compares retained channel and thread pages, and
Linear resumes an updated-at window.
Durable continuations and failed reads finish that pass; successful reads repeat on no timer but
a quiet Gmail's or Google Calendar's (`quiet_sources`).
"""

import sqlite3

from atlas.api import linear_startup, slack_startup
from atlas.api.google_observers import position_key
from atlas.api.graph_observers import position_key as graph_position_key
from atlas.connections import mail_reading
from atlas.integrations import (
    google_event_bindings,
    graph_event_bindings,
    linear_events,
    slack_events,
)
from atlas.store import connections, source_wakes


def wake_all(
    database: sqlite3.Connection, *, now: float, after_sleep: bool = False
) -> list[tuple[str, str]]:
    """Wake each installed source's reader to read on from its cursor; the readers woken, as
    (connection id, reader key)."""
    woken = [
        (account.id, key)
        for account in connections.list_connections(database)
        for key in _readers(account, after_sleep=after_sleep)
    ]
    for connection_id, key in woken:
        source_wakes.wake(database, connection_id, key, now)
    return woken


def _readers(account: connections.Connection, *, after_sleep: bool) -> list[str]:
    """The keys of the account's readers its app tells Atlas of changes for, and its mailbox
    reader (`source_observers`), which reads a connected account's mail without a notice too."""
    reads_mail = after_sleep and account.state == "connected" and mail_reading.permitted(account)
    if account.provider == "google":
        keys: list[str] = []
        for route, bound in google_event_bindings.for_connection(account.id):
            if bound.product == "gmail":
                reads_mail = True
                continue
            keys += [position_key(route, resource) for resource in bound.resources]
        return (["mail"] if reads_mail else []) + keys
    if account.provider == "microsoft":
        bound = graph_event_bindings.for_connection(account.id)
        # Outlook mail with its own notice is read by that notice's reader instead.
        mailbox = reads_mail and not any(each.product == "mail" for _route, each in bound)
        return (["mail"] if mailbox else []) + [
            graph_position_key(route, each) for route, each in bound
        ]
    if account.provider == "slack":
        return [
            slack_startup.key(route, channel)
            for route, bound in slack_events.for_connection(account.id)
            for channel in bound.channel_ids
        ]
    if account.provider == "linear":
        return [
            linear_startup.key(route)
            for route, bound in linear_events.routes_for_connection(account.id)
            if bound.ambient and bound.member_id
        ]
    return []
