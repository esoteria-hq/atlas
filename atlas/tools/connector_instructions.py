"""SetConnectorInstructions: Grok Bot's SetMcpInstructions, the user's standing note for one
connector (`store.connector_instructions`), said in the chat prompt's Connector custom
instructions from the next turn. Only work the user's own words started saves one, as only it
changes memory (docs/adr/2026-10-30-who-may-change-memory.md)."""

import json

from atlas.store import connector_instructions
from atlas.tools.registry import Effects, InARun, JsonObject, ToolContext, register, tool_error

NAME = "SetConnectorInstructions"

SCHEMA: JsonObject = {
    "description": (
        "Set (or clear) an installed connector's custom instructions, the guidance you follow "
        'whenever you use that connector (e.g. "Reply in threads on Slack"). Use this when the '
        "user tells you how they want a connector used, so the preference persists across "
        "turns. Pass an empty string to clear it and fall back to the connector's default. This "
        "changes a saved preference, not the connection (no OAuth needed); the current value "
        "shows in GetConnectorStatus when it's been customized. Not for how the user wants you "
        "to work in general (UpdateMemory), and only in work the user's own words started. "
        "Returns the connector and the instructions saved for it, which the Connector custom "
        "instructions section lists from your next turn."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "server_id": {
                "type": "string",
                "minLength": 1,
                "description": (
                    "Required. The connector's identifier: a connected app's provider id as "
                    "GetConnectorStatus shows it (hubspot, slack), or a custom connector's "
                    "namespace id as the <dynamic_tool_catalog> and GetDynamicTools address it. "
                    "Never a display name."
                ),
            },
            "instructions": {
                "type": "string",
                "description": (
                    "Required. The custom instructions to follow whenever you use this "
                    'connector. They say how the user wants it used (e.g. "Reply in threads on '
                    'Slack."). Pass an empty string to clear them and fall back to the '
                    "connector's default."
                ),
            },
        },
        "required": ["server_id", "instructions"],
        "additionalProperties": False,
    },
}

_NOT_THEIRS = (
    "Only the user's own words can set a connector's custom instructions; work someone else's "
    "message started can't change them."
)


def set_connector_instructions(args: JsonObject, context: ToolContext) -> str:
    """Save or clear the note of a connector the user has an account with."""
    if context.memory_writes != "full":
        return tool_error(_NOT_THEIRS, category="not_permitted", success=False)
    server_id, instructions = args.get("server_id"), args.get("instructions")
    if not isinstance(server_id, str) or not isinstance(instructions, str):
        return tool_error("server_id and instructions are both required strings.", success=False)
    installed = connector_instructions.connectors(context.database)
    connector = next((each for each in installed if each.id == server_id.strip()), None)
    if connector is None:
        ids = ", ".join(each.id for each in installed) or "none yet"
        return tool_error(
            f"No connector '{server_id}'. The user's connectors: {ids}.", success=False
        )
    note = instructions.strip()
    connector_instructions.save(
        context.database, connector.id, note, now=context.clock().timestamp()
    )
    return json.dumps(
        {"server_id": connector.id, "name": connector.name, "instructions": note or None},
        ensure_ascii=False,
    )


register(
    NAME,
    SCHEMA,
    set_connector_instructions,
    namespace="atlas",
    step=("save", "how you want a connector used"),
    effects=Effects(acts=True),
    in_a_run=InARun(progress=True),
)
