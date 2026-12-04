"""Engine start wakes each installed source once. Google and Microsoft resume their cursors;
Slack compares retained channel and thread pages, and Linear resumes an updated-at window.
Durable continuations and failed reads finish that pass; successful reads repeat on no timer but
a quiet Gmail's or Google Calendar's, and mail nothing tells Atlas about (`quiet_sources`).
"""

import sqlite3

from atlas.api import linear_startup, slack_startup
from atlas.api.google_observers import position_key
from atlas.api.graph_observers import position_key as graph_position_key
from atlas.integrations import (
    google_event_bindings,
    graph_event_bindings,
    linear_events,
    slack_events,
)
from atlas.store import connections, source_wakes


def wake_all(database: sqlite3.Connection, *, now: float) -> None:
    for account in connections.list_connections(database):
        if account.provider == "google":
            for route, bound in google_event_bindings.for_connection(account.id):
                if bound.product == "gmail":
                    source_wakes.wake(database, account.id, "mail", now)
                    continue
                for resource in bound.resources:
                    source_wakes.wake(database, account.id, position_key(route, resource), now)
        elif account.provider == "microsoft":
            for route, bound in graph_event_bindings.for_connection(account.id):
                key = graph_position_key(route, bound)
                source_wakes.wake(database, account.id, key, now)
        elif account.provider == "slack":
            for route, bound in slack_events.for_connection(account.id):
                for channel in bound.channel_ids:
                    source_wakes.wake(database, account.id, slack_startup.key(route, channel), now)
        elif account.provider == "linear":
            for route, bound in linear_events.routes_for_connection(account.id):
                if bound.ambient and bound.member_id:
                    source_wakes.wake(database, account.id, linear_startup.key(route), now)
