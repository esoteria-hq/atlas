"""`ListIMessageConversations` and `ReadIMessageActivity`: the user's conversations in Messages on
their Mac, as
Grok Bot's FindIMessageChats and IMessageActivity give them. Chats are listed newest first, or
found by words of a group's name or by a person in them; activity counts each conversation's
texts over a window (tapbacks and group events left out), the busiest-lately first. Asked of the
Mac as they run; times come in UTC and go to the model on the user's clock."""

import json
from datetime import UTC, datetime, tzinfo
from typing import Any

from atlas import config
from atlas.tools.arguments import BadMoment, count, moment, text
from atlas.tools.on_the_mac import ask_mac
from atlas.tools.registry import JsonObject, OnTheMac, ToolContext, register, tool_error

_WITHIN_S = 20


async def imessage_chats(args: JsonObject, context: ToolContext) -> str:
    zone = config.rep_timezone() or UTC
    params = {
        "name": text(args, "name"),
        "person": text(args, "person"),
        "limit": count(args, "max_results", 20, at_most=100),
    }
    answered = await ask_mac(
        context, "imessage", "imessage.chats", params, within_s=_WITHIN_S, changes=False
    )
    if isinstance(answered, str):
        return answered
    chats = [
        {**chat, "last": _shown(chat["last"], zone) if chat.get("last") else None}
        for chat in answered.result["chats"]
    ]
    message = f"Found {_count(len(chats), 'conversation')}; read one with imessage_read's chat_id."
    if answered.result["more"]:
        message += " More matched: narrow it with name or person."
    result: dict[str, Any] = {"mac": answered.device_name, "chats": chats, "message": message}
    return json.dumps(result, ensure_ascii=False)


async def imessage_activity(args: JsonObject, context: ToolContext) -> str:
    zone = config.rep_timezone() or UTC
    try:
        after, before = moment(args, "after", zone), moment(args, "before", zone)
    except BadMoment as error:
        return tool_error(str(error))
    if after is None:
        return tool_error("Give after: from when to count, YYYY-MM-DD[THH:MM] on the user's clock.")
    params = {
        "after": after.astimezone(UTC).isoformat(),
        "before": before.astimezone(UTC).isoformat() if before else None,
        "limit": count(args, "max_results", 30, at_most=100),
    }
    answered = await ask_mac(
        context, "imessage", "imessage.activity", params, within_s=_WITHIN_S, changes=False
    )
    if isinstance(answered, str):
        return answered
    chats = [{**chat, "last": _shown(chat["last"], zone)} for chat in answered.result["chats"]]
    message = f"{_count(len(chats), 'conversation')} had texts in that time, the latest first."
    if answered.result["more"]:
        message += " There are more: ask for more with max_results."
    result: dict[str, Any] = {"mac": answered.device_name, "chats": chats, "message": message}
    return json.dumps(result, ensure_ascii=False)


def _shown(utc: str, zone: tzinfo) -> str:
    return datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone(zone).isoformat()


def _count(n: int, word: str) -> str:
    return f"1 {word}" if n == 1 else f"{n} {word}s"


_CHATS: JsonObject = {
    "description": (
        "List the user's conversations in Messages on their Mac (iMessage and SMS), newest first:"
        " find a group by words of the name it was given (name), every conversation someone is in"
        " (person: a phone number or email), or leave both out for the latest. Each has its"
        " chat_id for ReadIMessageConversation, its people, whether it's a group, and when its "
        "last text"
        " came, on the user's clock. Returns conversations; not for searching text content."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Words of a group's name."},
            "person": {"type": "string", "description": "A phone number or email."},
            "max_results": {"type": "integer", "description": "Default 20, at most 100."},
        },
    },
}

_ACTIVITY: JsonObject = {
    "description": (
        "Who the user has been texting: how many texts each conversation in Messages on their Mac"
        " had between after and before (the user's time; before defaults to now), how many the"
        " user sent, and when the latest came, the most recent first. Tapbacks and group events"
        " aren't counted. Returns counts by conversation. For full texts, use "
        "ReadIMessageConversation instead."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "after": {"type": "string", "description": "YYYY-MM-DD[THH:MM], the user's time."},
            "before": {"type": "string", "description": "YYYY-MM-DD[THH:MM], the user's time."},
            "max_results": {"type": "integer", "description": "Default 30, at most 100."},
        },
        "required": ["after"],
    },
}

register(
    "ListIMessageConversations",
    _CHATS,
    imessage_chats,
    needs=OnTheMac("imessage"),
    namespace="mac",
    step=("list", "text conversations"),
)
register(
    "ReadIMessageActivity",
    _ACTIVITY,
    imessage_activity,
    needs=OnTheMac("imessage"),
    namespace="mac",
    step=("read", "Messages activity"),
)
