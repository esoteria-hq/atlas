"""Earlier pending chat drafts replaced by a newer draft for the same target."""

import sqlite3
from typing import cast

from atlas.approvals import new_emails, thread_replies
from atlas.store import approvals, tasks
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_threads import thread_of

_TOOL_TARGET_IDS = ("id", "monitor_id", "incident_id", "conversation_id")


def replaced_by(database: sqlite3.Connection, card: Card, task: tasks.Task | None) -> list[Card]:
    """Earlier pending cards that `card` supersedes: thread replies on the same thread, plus
    same-session, same-kind, same-connection drafts for the same target from an earlier turn."""
    if card.kind == "email.send":
        return _each_once(
            [
                *thread_replies.waiting_on_its_thread(database, card),
                *new_emails.replaced_by(database, card, task),
            ]
        )
    if card.kind == "slack.send" and thread_of(card.kind, card.payload) is not None:
        return thread_replies.waiting_on_its_thread(database, card)
    matcher = _MATCHERS.get(card.kind)
    if matcher is None:
        return []
    return [
        other
        for other in approvals.waiting_cards(database)
        if other.id != card.id
        and other.kind == card.kind
        and other.session_id == card.session_id
        and other.connection_id == card.connection_id
        and matcher(other.payload, card.payload)
        and new_emails.replaces(
            database, other, session=card.session_id, task=task, payload=card.payload
        )
    ]


def _each_once(cards: list[Card]) -> list[Card]:
    return list({card.id: card for card in cards}.values())


def _nonempty_str(value: object) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def _norm(value: object) -> str:
    text = _nonempty_str(value)
    return " ".join(text.casefold().split()) if text else ""


def _slack_dict_destination_key(dest: JsonObject, payload: JsonObject) -> tuple[object, ...] | None:
    if channel_id := _nonempty_str(dest.get("channel_id")):
        return ("channel", channel_id)
    open_with = payload.get("open_with")
    if isinstance(open_with, list) and open_with:
        members = tuple(sorted(str(each) for each in cast(list[object], open_with) if each))
        if members:
            return ("open_with", members)
    if name := _norm(dest.get("name")):
        return ("dest_name", _norm(dest.get("kind")), name)
    return None


def _slack_destination_key(payload: JsonObject) -> tuple[object, ...] | None:
    if thread_of("slack.send", payload) is not None:
        return None
    destination = payload.get("destination")
    if isinstance(destination, dict):
        if key := _slack_dict_destination_key(cast(JsonObject, destination), payload):
            return key
    elif dest_str := _norm(destination):
        return ("destination", dest_str)
    channel = _norm(payload.get("channel"))
    return ("channel", channel) if channel else None


def _same_slack_target(left: JsonObject, right: JsonObject) -> bool:
    left_key = _slack_destination_key(left)
    return left_key is not None and left_key == _slack_destination_key(right)


def _same_imessage_target(left: JsonObject, right: JsonObject) -> bool:
    left_chat, right_chat = _nonempty_str(left.get("chat_id")), _nonempty_str(right.get("chat_id"))
    if left_chat and right_chat:
        return left_chat == right_chat
    left_to, right_to = _norm(left.get("to")), _norm(right.get("to"))
    if left_to and right_to:
        return left_to == right_to
    if left_chat or right_chat:
        return False
    left_people = left.get("people")
    right_people = right.get("people")
    if isinstance(left_people, list) and isinstance(right_people, list):
        left_set = tuple(sorted(_norm(p) for p in cast(list[object], left_people) if _norm(p)))
        right_set = tuple(sorted(_norm(p) for p in cast(list[object], right_people) if _norm(p)))
        return bool(left_set) and left_set == right_set
    return False


def _same_calendar_target(left: JsonObject, right: JsonObject) -> bool:
    left_id = _nonempty_str(left.get("event_id"))
    right_id = _nonempty_str(right.get("event_id"))
    if left_id or right_id:
        if left_id != right_id:
            return False
        left_cal = _nonempty_str(left.get("calendar_id"))
        right_cal = _nonempty_str(right.get("calendar_id"))
        return not (left_cal and right_cal and left_cal != right_cal)
    left_action, right_action = _norm(left.get("action")), _norm(right.get("action"))
    left_title, right_title = _norm(left.get("title")), _norm(right.get("title"))
    return bool(
        left_action and left_title and left_action == right_action and left_title == right_title
    )


def _crm_record_key(payload: JsonObject) -> tuple[str, ...] | None:
    if crm_id := _nonempty_str(payload.get("crm_id")):
        subject = _norm(payload.get("subject") or payload.get("word"))
        return ("crm_id", subject, crm_id)
    if record_id := _nonempty_str(payload.get("record_id")):
        return ("record", record_id.casefold())
    if record := _nonempty_str(payload.get("record")):
        return ("record", record.casefold())
    if subject_id := _nonempty_str(payload.get("subject_id")):
        return ("subject_id", subject_id)
    return None


def _same_crm_target(left: JsonObject, right: JsonObject) -> bool:
    left_key = _crm_record_key(left)
    return left_key is not None and left_key == _crm_record_key(right)


def _tool_action_key(payload: JsonObject) -> tuple[str, str, str, tuple[str, str] | None] | None:
    raw_outer = payload.get("arguments")
    outer: JsonObject = cast(JsonObject, raw_outer) if isinstance(raw_outer, dict) else {}
    raw_inner = outer.get("arguments")
    inner: JsonObject = cast(JsonObject, raw_inner) if isinstance(raw_inner, dict) else outer
    app = _norm(payload.get("app") or outer.get("app"))
    action = _norm(payload.get("action") or outer.get("action"))
    if not app or not action:
        return None
    connection = _nonempty_str(outer.get("connection") or payload.get("connection")) or ""
    target: tuple[str, str] | None = None
    for source in (inner, outer, payload):
        for key in _TOOL_TARGET_IDS:
            if found := _nonempty_str(source.get(key)):
                target = (key, found)
                break
        if target is not None:
            break
    return (app, action, connection, target)


def _same_tool_action_target(left: JsonObject, right: JsonObject) -> bool:
    left_key = _tool_action_key(left)
    return left_key is not None and left_key == _tool_action_key(right)


_MATCHERS = {
    "slack.send": _same_slack_target,
    "imessage.send": _same_imessage_target,
    "calendar.change": _same_calendar_target,
    "crm.change": _same_crm_target,
    "tool.action": _same_tool_action_target,
}
