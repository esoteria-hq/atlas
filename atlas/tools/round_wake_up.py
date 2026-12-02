"""The `StartWakeUp` tool: the hourly round has an Open item it found needing work now worked, and
the hourly tidy-up has a card it found out of date redone, by the same Wake-up an app's change
starts, naming the item, why now and what it read; the engine admits it
(`atlas.api.round_wake_ups`) and answers started (perhaps waiting at pickup) or refused with why."""

from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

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
        },
        "required": ["open_item", "why"],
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
