"""The `StartWakeUp` tool."""

from atlas.store import heartbeat_file
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

NO_AREA = "none"

SCHEMA: JsonObject = {
    "description": (
        "Start a Wake-up for an Open item that needs work now: a full run that takes a fresh "
        "look at what you read, does the work it may and brings its card to the user. Name the "
        "item by its id, say why now in one sentence, and name what you read for it as your "
        "tools gave it. From the tidy-up, for an item whose card on Home is out of date, why says "
        "what changed: the Wake-up redoes the card, and its card replaces the old one; never for "
        "a card holding a draft that waits for the user's yes, which is withdrawn first when its "
        "source changed what the draft says. Not for an "
        "item whose work waits on the user: its card is in front of them. Returns started, "
        "saying it waits when other work on the item or the same record is running (it starts "
        "once that ends and sees what it did); or refused with the reason, such as the item's "
        "work waiting on the user, a start for it already this run, or the item closed, paused "
        "or stopped."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "open_item": {
                "type": "string",
                "minLength": 1,
                "description": "Required. The Open item's id, as UpdateOpenItems read lists it.",
            },
            "why": {
                "type": "string",
                "minLength": 1,
                "description": "Required. Why it needs work now, in one sentence.",
            },
            "sources": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "connection_id": {
                            "type": "string",
                            "description": "The connection you read it through.",
                        },
                        "product": {
                            "type": "string",
                            "description": "The product you read, as your first message named it.",
                        },
                        "record": {
                            "type": "string",
                            "minLength": 1,
                            "description": "The record's id or link, as your tool gave it.",
                        },
                    },
                    "required": ["record"],
                    "additionalProperties": False,
                },
                "description": (
                    "What you read for it, by connection_id, product and record; empty when "
                    "nothing you read names it."
                ),
            },
            "area": {
                "type": "string",
                "enum": [*heartbeat_file.NAMES, NO_AREA],
                "description": (
                    "Required. The work area whose check found this (a standing check your first "
                    'message lists as "their Marketing area\'s check" is "marketing"), so what '
                    "the Wake-up brings shows on that area's page; none for any other finding."
                ),
            },
        },
        "required": ["open_item", "why", "area"],
        "additionalProperties": False,
    },
}


async def start_wake_up(args: JsonObject, context: ToolContext) -> str:
    if context.routine_control is None:
        return tool_error("Starting a Wake-up is unavailable on this surface.")
    return await context.routine_control("StartWakeUp", args, context)


register(
    "StartWakeUp",
    SCHEMA,
    start_wake_up,
    namespace="atlas",
    step=("start", "looking into something you have going on"),
)
