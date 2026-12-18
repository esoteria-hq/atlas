"""Auto-close active browser takeovers when the user connects the matching native connector."""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import TYPE_CHECKING

from atlas import app_sites
from atlas.api import screen_control
from atlas.api.contracts.computer import ScreenHandBackParams
from atlas.api.task_views import TAKE_OVER_NAMES, take_over_details
from atlas.store import connections, reviewed_calls, screen_hand_overs, task_directions, tasks

if TYPE_CHECKING:
    from atlas.api.screen_control import HandBackUsing

logger = logging.getLogger(__name__)


def _matching_waiting_tasks(
    database: sqlite3.Connection, provider: str
) -> list[tuple[tasks.Task, str | None]]:
    """Return waiting sign-in tasks (and their ask call_id) whose pending TakeOver matches
    `provider` via site URL, domain, or last reviewed browser URL."""
    rows = database.execute(
        "SELECT id FROM tasks WHERE status = 'waiting' AND wait_reason = 'sign-in' "
        "AND stop_requested = 0 ORDER BY updated_at DESC"
    ).fetchall()
    matched: list[tuple[tasks.Task, str | None]] = []
    for (task_id,) in rows:
        task = tasks.find(database, str(task_id))
        if task is None:
            continue
        call = screen_hand_overs.asked(database, task.id, TAKE_OVER_NAMES)
        ask_id: str | None = call.call_id if call is not None else None
        connector: str | None = None
        if call is not None:
            try:
                details = take_over_details(json.loads(call.arguments))
                connector = next(
                    (offer.connector for offer in details.offers if offer.kind == "connector"),
                    None,
                )
            except (ValueError, TypeError):
                connector = None
        if connector is None:
            root = tasks.root(database, task)
            last = reviewed_calls.last_url(database, [root.id])
            if last:
                connector = app_sites.app_of(last)
        if connector == provider:
            matched.append((task, ask_id))
    return matched


def close_take_overs_for_provider(
    using: HandBackUsing,
    provider: str,
    *,
    now: float,
) -> list[str]:
    """Settle waiting browser takeovers matching `provider` and resume their tasks over the newly
    connected app. Returns the resumed task IDs."""
    resumed: list[str] = []
    for task, ask_id in _matching_waiting_tasks(using.database, provider):
        root = tasks.root(using.database, task)
        params = ScreenHandBackParams(
            request_key=f"auto-connect-{provider}-{task.id}",
            session_id=root.session_id,
            task_id=task.id,
            continue_session=True,
            ending="done",
            ask=ask_id,
        )
        result = screen_control._handed_back(  # pyright: ignore[reportPrivateUsage] - settles hand-over via screen_control's single writer
            using,
            params,
            task,
            root.session_id,
            took_it=False,
            now=now,
        )
        if result.continuation == "queued":
            task_directions.add_authority(
                using.database,
                root.id,
                f"The user connected {provider} directly instead of signing in on the browser. "
                "The browser takeover has closed automatically; continue using the connected app.",
                now=now,
            )
            resumed.append(task.id)
    return resumed


def close_take_overs_for_connection(
    using: HandBackUsing,
    connection_id: str,
    *,
    now: float,
) -> list[str]:
    """Resolve `connection_id` to its provider and auto-close any matching waiting takeovers."""
    row = connections.find_connection(using.database, connection_id)
    if row is None:
        return []
    return close_take_overs_for_provider(using, row.provider, now=now)
