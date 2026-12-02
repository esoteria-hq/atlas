"""SetStatus: the Status line beside the orb in the user's chat, in Atlas's own words. The harness
shows what a call set (`harness.speaking`); it lasts until the next call or the turn's end
(.scratch/atlas-harness-v2/spec.md, Talking)."""

import json

from atlas.tools.registry import SET_STATUS, InARun, JsonObject, ToolContext, register, tool_error
from atlas.tools.status_line import MOST_CHARS, read_status

SCHEMA: JsonObject = {
    "description": (
        "Set the status line beside your orb in the user's chat: one short phrase in the third "
        'person saying what you are doing now ("is checking your calendar", "is drafting the '
        'Acme reply"). The next call replaces it, and it is cleared when your turn ends. Use it '
        "while you work. Not for a result, a question or anything the user must read: send that "
        "with SendToUser. Never name a tool, a subagent or an id in it. Returns that "
        "the line was set."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "status": {
                "type": "string",
                "minLength": 1,
                "maxLength": MOST_CHARS,
                "description": (
                    "Required. The phrase, starting with a verb in the third person, such as "
                    f'"is checking your calendar". One line, at most {MOST_CHARS} characters.'
                ),
            },
        },
        "required": ["status"],
    },
}


def set_status(args: JsonObject, context: ToolContext) -> str:
    del context
    if read_status(args) is None:
        return tool_error(
            f"status is one short phrase, at most {MOST_CHARS} characters, such as "
            '"is checking your calendar".'
        )
    return json.dumps({"status": "set"})


register(
    SET_STATUS,
    SCHEMA,
    set_status,
    namespace="atlas",
    step=("update", "the status line"),
    status="speaking",
    in_a_run=InARun(keeps_records=True),
)
