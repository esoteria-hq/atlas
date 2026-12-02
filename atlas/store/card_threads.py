"""The conversation thread a card replies in (an email thread, a Slack thread), as one key within
its account: the one place that says which thread a card belongs to, for keeping one reply card
per thread (`approvals.thread_replies`) and for what already waits about a thread
(`related_work`)."""

from typing import cast

from atlas.card_kinds import CardKind
from atlas.store.approvals import JsonObject


def thread_of(kind: CardKind, payload: JsonObject) -> str | None:
    """The thread a card replies in: an email's thread id, a Slack thread as "<channel>/<ts>";
    None for a card that starts a conversation or isn't a message."""
    if kind == "email.send":
        thread = payload.get("thread_id")
        return str(thread) if thread else None
    if kind == "slack.send":
        thread = payload.get("thread")
        started = cast(JsonObject, thread).get("thread_ts") if isinstance(thread, dict) else None
        if not started:
            return None
        channel = cast(JsonObject, payload["destination"]).get("channel_id") or ""
        return f"{channel}/{started}"
    return None
