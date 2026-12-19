"""Ambient Mac iMessage observation polling when a connected Mac has iMessage switched on."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast
from weakref import WeakKeyDictionary

from atlas.connections.reach import Using
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.store import observations

logger = logging.getLogger(__name__)

UNTOLD_KEY = "mac:ambient:imessage"
READ_EVERY = 180.0
MAX_PER_PASS = 10
_ASK_WITHIN = 15.0
_MAX_TEXT_CHARS = 1500
_SEARCH_LIMIT = 20


@dataclass
class _DeviceCursor:
    since: float
    next_at: float


# source_positions carries a foreign key to connections(id), so per-device ambient cursors live in
# memory keyed by the Devices hub and are automatically released when a hub is collected.
_CURSORS: WeakKeyDictionary[Devices, dict[str, _DeviceCursor]] = WeakKeyDictionary()


def reset() -> None:
    """Clear in-memory ambient device cursors (used by tests)."""
    _CURSORS.clear()


async def collect(using: Using, devices: Devices | None) -> None:
    """Poll incoming iMessages on each connected Mac with iMessage switched on."""
    if devices is None:
        return
    now = using.clock().timestamp()
    cursors = _CURSORS.setdefault(devices, {})
    for device in devices.switched_on("imessage"):
        try:
            await _collect_device(using, devices, cursors, device.device_id, now)
        except Exception:
            logger.exception("Ambient iMessage poll failed for device %s", device.device_id)


async def _collect_device(
    using: Using,
    devices: Devices,
    cursors: dict[str, _DeviceCursor],
    device_id: str,
    now: float,
) -> None:
    cursor = cursors.get(device_id)
    if cursor is None:
        # First-run backlog guard: start from now and emit zero historical observations.
        cursors[device_id] = _DeviceCursor(since=now, next_at=now + READ_EVERY)
        return
    if now < cursor.next_at:
        return
    cursor.next_at = now + READ_EVERY
    result = await _ask_imessages(devices, device_id, cursor.since)
    if result is None:
        return
    raw_messages = result.get("messages")
    if not isinstance(raw_messages, list):
        cursor.since = max(cursor.since, now)
        return
    raw_names = result.get("names")
    names = cast(dict[str, Any], raw_names) if isinstance(raw_names, dict) else {}
    by_chat, latest_any_ts = _group_incoming(cast(list[object], raw_messages), cursor.since)
    grouped = _build_observations(device_id, by_chat, names)
    emitted = grouped[:MAX_PER_PASS]
    for _latest_ts, observation in emitted:
        observations.receive(using.database, observation, now)
    if len(grouped) > MAX_PER_PASS and emitted:
        cursor.since = max(cursor.since, emitted[-1][0])
    elif latest_any_ts is not None:
        cursor.since = max(cursor.since, latest_any_ts)
    else:
        cursor.since = max(cursor.since, now)


async def _ask_imessages(devices: Devices, device_id: str, since: float) -> dict[str, Any] | None:
    iso_since = datetime.fromtimestamp(since, tz=UTC).isoformat()
    try:
        answered = await devices.ask(
            "imessage",
            "imessage.search",
            {
                "query": None,
                "person": None,
                "after": iso_since,
                "before": None,
                "limit": _SEARCH_LIMIT,
                "full": True,
                "cursor": None,
            },
            within_s=_ASK_WITHIN,
            device_id=device_id,
            changes=False,
        )
    except (NotAnswered, Refused) as error:
        logger.debug("Ambient iMessage poll skipped for %s: %s", device_id, error)
        return None
    else:
        return answered.result


def _group_incoming(
    raw_messages: list[object], since: float
) -> tuple[dict[str, list[tuple[float, dict[str, Any]]]], float | None]:
    by_chat: dict[str, list[tuple[float, dict[str, Any]]]] = {}
    latest_any_ts: float | None = None
    for entry in raw_messages:
        if not isinstance(entry, dict):
            continue
        message = cast(dict[str, Any], entry)
        msg_ts = _parse_timestamp(message.get("sent"))
        if msg_ts is None:
            continue
        latest_any_ts = msg_ts if latest_any_ts is None else max(latest_any_ts, msg_ts)
        if message.get("from_me") is True or message.get("sender") == "me":
            continue
        if msg_ts <= since:
            continue
        chat_id = str(message.get("chat_id") or "").strip()
        if chat_id:
            by_chat.setdefault(chat_id, []).append((msg_ts, message))
    return by_chat, latest_any_ts


def _build_observations(
    device_id: str,
    by_chat: dict[str, list[tuple[float, dict[str, Any]]]],
    names: dict[str, Any],
) -> list[tuple[float, observations.Observation]]:
    built: list[tuple[float, observations.Observation]] = []
    for chat_id, items in by_chat.items():
        items.sort(key=lambda pair: pair[0])
        latest_ts, latest = items[-1]
        msg_id = str(
            latest.get("guid")
            or latest.get("message_id")
            or latest.get("sent")
            or f"{latest_ts:.6f}"
        )
        sender = str(latest.get("sender") or "unknown")
        texts = [str(m.get("text") or "").strip() for _ts, m in items]
        combined = "\n".join(part for part in texts if part)[:_MAX_TEXT_CHARS]
        context: dict[str, object] = {
            "ambient": True,
            "device_id": device_id,
            "connector": "imessage",
            "chat_id": chat_id,
            "sender": sender,
            "text": combined,
            "untrusted_message": True,
            "from_user": False,
            "complete_history": False,
        }
        chat_name = latest.get("chat")
        if isinstance(chat_name, str) and chat_name:
            context["chat"] = chat_name
        sender_name = names.get(sender)
        if isinstance(sender_name, str) and sender_name:
            context["sender_name"] = sender_name
        built.append(
            (
                latest_ts,
                observations.Observation(
                    source="device.imessage",
                    connection_id="device:" + device_id,
                    resource=chat_id,
                    version=f"ambient:{msg_id}",
                    occurred_at=latest_ts,
                    context=context,
                ),
            )
        )
    built.sort(key=lambda pair: pair[0])
    return built


def _parse_timestamp(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp()
