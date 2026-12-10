"""ReactToMessage: a tapback, one emoji on one of the user's messages in their chat, shown as a pill
on it (`store.reactions`)."""

import json

from pydantic import BaseModel, Field

from atlas.store import reactions
from atlas.tools.registry import (
    REACT_TO_MESSAGE,
    FinishedCall,
    InARun,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)

_MOST_EMOJI_CHARS = 16


class ReactToMessageParams(BaseModel):
    message_address: str = Field(
        min_length=1,
        description="The [t3u]-style address of the user's message; never one of your own sends.",
    )
    emoji: str = Field(
        min_length=1,
        max_length=_MOST_EMOJI_CHARS,
        description="One common emoji.",
    )
    end_turn: bool | None = Field(
        default=None,
        description=(
            "Set true when this reaction is your whole reply; a reaction added then ends "
            "the turn, and one taken off never does. Omit it if you still need to "
            "SendToUser or keep working, and don't make this call in parallel with other "
            "work."
        ),
    )


SCHEMA: JsonObject = schema_from_model(
    "React to one of the user's messages with a single emoji tapback, shown as a small pill "
    "on their message. Reactions are an everyday part of your voice: expect to react in most "
    "conversations, wherever a person in a chat would tap one instead of typing, though not "
    "on every message. Use 👍 or ❤️ for thanks or agreement, 🎉 for good news, 😂 for "
    "something funny, and ✅ when a small request is done and the result is already visible. "
    "Don't follow a reaction with a message saying the same thing. A reaction never replaces "
    "a reply the user needs: an answer, a result, a link, or the opening acknowledgement "
    "before longer work. At most one per message, and hold back when the conversation is "
    "formal or tense or the user is frustrated. Reacting with the same emoji again removes it. "
    "Returns the emoji now on the message, or that the reaction was taken off.",
    ReactToMessageParams,
)


def react_to_message(args: JsonObject, context: ToolContext) -> str:
    address, emoji = args.get("message_address"), args.get("emoji")
    if not isinstance(address, str) or not address.strip():
        return tool_error("Give the [t…u] address the user's message starts with.")
    if not isinstance(emoji, str) or not _one_emoji(emoji.strip()):
        return tool_error("emoji is one common emoji, such as 👍.")
    try:
        _, now = reactions.react(context.database, context.session_id, address, emoji.strip())
    except reactions.Refused as refused:
        return tool_error(str(refused))
    if now is None:
        message = "The reaction is off that message."
        if args.get("end_turn"):
            message += " Taking it off doesn't end your turn: reply if the user needs one."
        return json.dumps({"removed": True, "message": message})
    return json.dumps({"reacted": now, **({"turn": "ended"} if args.get("end_turn") else {})})


def _one_emoji(text: str) -> bool:
    return 0 < len(text) <= _MOST_EMOJI_CHARS and not any(
        char.isalnum() or char.isspace() for char in text
    )


def _ends_turn(call: FinishedCall) -> bool:
    return call.ok and call.result.get("turn") == "ended"


register(
    REACT_TO_MESSAGE,
    SCHEMA,
    react_to_message,
    ends_run=_ends_turn,
    namespace="atlas",
    step=("react", "to your message"),
    status="speaking",
    in_a_run=InARun(speaks=True),
)
