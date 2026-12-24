"""Links between surfaced ambient execution cards / briefs and the Primary teammate message that
delivered them."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

from atlas.store import asked_calls, sessions
from atlas.store.display_metadata import display_of
from atlas.store.lifecycles import TASKS
from atlas.tool_names import current_name

_SEND_TO_USER = "SendToUser"
_CALL_DYNAMIC_TOOL = "CallDynamicTool"
_PRIVATE_CARD_TOOLS = frozenset({"ShowInfoCards", "BrowserAskUser"})

_SELECT_JOINED = (
    "SELECT pd.task_id, pd.teammate_id, pd.session_id, pd.message_id, pd.delivered_at, "
    "m.role, m.content, m.display_metadata, m.chat_display_metadata "
    "FROM primary_deliveries pd "
    "JOIN messages m ON m.id = pd.message_id AND m.session_id = pd.session_id "
)


@dataclass(frozen=True)
class PrimaryDelivery:
    """One recorded delivery of a surfaced card or brief into Primary's persistent chat."""

    task_id: str
    teammate_id: str
    session_id: str
    message_id: int
    delivered_at: float


def record(database: sqlite3.Connection, delivery: PrimaryDelivery) -> bool:
    """Record a card's delivery into Primary's chat once. Returns True if inserted, False if
    already recorded."""
    cursor = database.execute(
        "INSERT OR IGNORE INTO primary_deliveries"
        "(task_id, teammate_id, session_id, message_id, delivered_at) "
        "VALUES(?, ?, ?, ?, ?)",
        (
            delivery.task_id,
            delivery.teammate_id,
            delivery.session_id,
            delivery.message_id,
            delivery.delivered_at,
        ),
    )
    return cursor.rowcount > 0


def upsert(database: sqlite3.Connection, delivery: PrimaryDelivery) -> bool:
    """Record a card's delivery or heal an existing row whose target message is not rendered in
    Primary's chat. Returns False without modifying an already visible delivery."""
    if find(database, delivery.task_id) is not None:
        return False
    replaced = database.execute(
        "SELECT session_id, message_id FROM primary_deliveries WHERE task_id = ?",
        (delivery.task_id,),
    ).fetchone()
    database.execute(
        "INSERT INTO primary_deliveries"
        "(task_id, teammate_id, session_id, message_id, delivered_at) "
        "VALUES(?, ?, ?, ?, ?) "
        "ON CONFLICT(task_id) DO UPDATE SET "
        "teammate_id = excluded.teammate_id, "
        "session_id = excluded.session_id, "
        "message_id = excluded.message_id, "
        "delivered_at = excluded.delivered_at",
        (
            delivery.task_id,
            delivery.teammate_id,
            delivery.session_id,
            delivery.message_id,
            delivery.delivered_at,
        ),
    )
    if replaced is not None:
        database.execute(
            "UPDATE tasks SET superseded = 1 "
            f"WHERE session_id = ? AND message_id = ? AND status IN {TASKS.sql('finished')}",
            (str(replaced[0]), int(replaced[1])),
        )
    return True


def has_live_wake(database: sqlite3.Connection, task_id: str) -> bool:
    """Return True when `task_id` already has a hidden-wake row in `primary_deliveries`
    whose wake task is still queued or running."""
    row = database.execute(
        "SELECT 1 FROM primary_deliveries pd "
        "JOIN tasks t ON t.session_id = pd.session_id AND t.message_id = pd.message_id "
        f"WHERE pd.task_id = ? AND t.status IN {TASKS.sql('going')} LIMIT 1",
        (task_id,),
    ).fetchone()
    return row is not None


def find(database: sqlite3.Connection, task_id: str) -> PrimaryDelivery | None:
    """Return the Primary delivery link for `task_id` when its message renders in Primary's chat,
    or None if never delivered or pointing at an unrendered hidden wake."""
    row = database.execute(
        f"{_SELECT_JOINED}WHERE pd.task_id = ? AND {sessions.shown('m')}",
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    return _visible_delivery(database, row, {})


def for_tasks(database: sqlite3.Connection, task_ids: Sequence[str]) -> dict[str, PrimaryDelivery]:
    """Batch-load visible Primary delivery links keyed by `task_id`."""
    unique = sorted({tid for tid in task_ids if tid})
    found: dict[str, PrimaryDelivery] = {}
    asked_cache: dict[str, frozenset[str]] = {}
    for start in range(0, len(unique), 500):
        chunk = unique[start : start + 500]
        marks = ",".join("?" for _ in chunk)
        rows = database.execute(
            f"{_SELECT_JOINED}WHERE pd.task_id IN ({marks}) AND {sessions.shown('m')}",
            chunk,
        ).fetchall()
        for row in rows:
            delivery = _visible_delivery(database, row, asked_cache)
            if delivery is not None:
                found[delivery.task_id] = delivery
    return found


def delivered_to_session(
    database: sqlite3.Connection,
    session_id: str,
    *,
    up_to: float | None = None,
) -> list[PrimaryDelivery]:
    """Return visible Primary deliveries routed to `session_id`, optionally capped at
    `delivered_at <= up_to`."""
    if up_to is None:
        rows = database.execute(
            f"{_SELECT_JOINED}WHERE pd.session_id = ? AND {sessions.shown('m')} "
            "ORDER BY pd.delivered_at ASC, pd.task_id ASC",
            (session_id,),
        ).fetchall()
    else:
        rows = database.execute(
            f"{_SELECT_JOINED}WHERE pd.session_id = ? AND pd.delivered_at <= ? "
            f"AND {sessions.shown('m')} "
            "ORDER BY pd.delivered_at ASC, pd.task_id ASC",
            (session_id, up_to),
        ).fetchall()
    asked_cache: dict[str, frozenset[str]] = {}
    visible: list[PrimaryDelivery] = []
    for row in rows:
        delivery = _visible_delivery(database, row, asked_cache)
        if delivery is not None:
            visible.append(delivery)
    return visible


def _visible_delivery(
    database: sqlite3.Connection,
    row: tuple[Any, ...],
    asked_cache: dict[str, frozenset[str]],
) -> PrimaryDelivery | None:
    delivery = PrimaryDelivery(
        task_id=str(row[0]),
        teammate_id=str(row[1]),
        session_id=str(row[2]),
        message_id=int(row[3]),
        delivered_at=float(row[4]),
    )
    role = str(row[5])
    content = str(row[6] or "")
    meta = display_of(row[7], row[8])
    if role == "assistant":
        if meta.posted or not meta.private or meta.interrupted or (meta.sent and content.strip()):
            return delivery
        return None
    if role == "user":
        if not meta.hidden or _hidden_wake_shows_something(
            database, delivery.session_id, delivery.message_id, asked_cache
        ):
            return delivery
        return None
    return None


@dataclass
class _WakeScan:
    sends: dict[str, dict[str, Any]]
    private_cards: set[str]
    call_ids: list[str]
    shown: bool = False
    stop: bool = False


def _scan_assistant(scan: _WakeScan, message: sessions.DisplayMessage) -> None:
    meta = message.display_metadata
    if meta.posted:
        # A posted assistant message starts its own HistoryMessage entry in history.py and
        # cannot attach content to the preceding hidden wake.
        scan.stop = True
        return
    if meta.interrupted or (not meta.private and (message.content or message.tool_calls)):
        scan.shown = True
        return
    if not meta.private:
        return
    if meta.sent and message.content.strip():
        scan.shown = True
        return
    for call in message.tool_calls:
        name, parsed = _concrete_tool_call(call.name, call.arguments)
        if name == _SEND_TO_USER:
            scan.sends[call.call_id] = parsed
        else:
            scan.call_ids.append(call.call_id)
            if name in _PRIVATE_CARD_TOOLS:
                scan.private_cards.add(call.call_id)


def _scan_tool(scan: _WakeScan, message: sessions.DisplayMessage) -> None:
    call_id = message.tool_call_id or ""
    send_args = scan.sends.pop(call_id, None)
    was_private_card = call_id in scan.private_cards
    scan.private_cards.discard(call_id)
    if not message.display_metadata.ok:
        return
    if send_args is not None:
        if send_args.get("type") == "widget":
            scan.call_ids.append(call_id)
        elif send_args.get("channel") is None:
            scan.shown = True
    if was_private_card:
        scan.shown = True


def _hidden_wake_shows_something(
    database: sqlite3.Connection,
    session_id: str,
    wake_message_id: int,
    asked_cache: dict[str, frozenset[str]],
) -> bool:
    """Mirror `history.history_messages` visibility for a hidden user wake turn."""
    turn = sessions.display_turn(database, session_id, wake_message_id)
    if not turn or turn[0].id != wake_message_id:
        return False
    scan = _WakeScan(sends={}, private_cards=set(), call_ids=[])
    for message in turn[1:]:
        if message.role == "user" and message.display_metadata.out_of_band:
            return True
        if message.role == "assistant":
            _scan_assistant(scan, message)
        elif message.role == "tool":
            _scan_tool(scan, message)
        if scan.shown or scan.stop:
            break
    if scan.shown:
        return True
    if not scan.call_ids:
        return False
    asked = asked_cache.get(session_id)
    if asked is None:
        asked = asked_calls.in_session(database, session_id)
        asked_cache[session_id] = asked
    return any(call_id in asked for call_id in scan.call_ids)


def _parse_json_object(raw: str) -> dict[str, Any]:
    try:
        parsed: object = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}


def _concrete_tool_call(name: str, arguments: str) -> tuple[str, dict[str, Any]]:
    parsed = _parse_json_object(arguments)
    resolved_name = current_name(name)
    if resolved_name == _CALL_DYNAMIC_TOOL and isinstance(parsed.get("name"), str):
        nested: object = parsed.get("arguments")
        nested_args: dict[str, Any] = (
            cast(dict[str, Any], nested)
            if isinstance(nested, dict)
            else _parse_json_object(nested)
            if isinstance(nested, str)
            else {}
        )
        return current_name(str(parsed["name"])), nested_args
    return resolved_name, parsed
