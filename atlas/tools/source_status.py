"""Read Profile source capability and monitoring health through the shared engine tool port."""

from atlas.tools.registry import JsonObject, ToolContext, register, tool_error


async def source_status(args: JsonObject, context: ToolContext) -> str:
    if context.routine_control is None:
        return tool_error("Source monitoring information is unavailable on this surface.")
    return await context.routine_control("GetConnectorStatus", args, context)


register(
    "GetConnectorStatus",
    {
        "description": "The status of the user's connectors: what each source can do (its"
        " documented capabilities) and, for each connected account, the health of its installed"
        " monitoring. Pass server_id (the connector's provider id, such as hubspot, NEVER a"
        " display name) for one connector; omit it to list everything. A capability does not"
        " grant permission or prove that a subscription is installed. Not for asking the user"
        " to connect an app: use AskToConnect. Read-only and never needs the user's permission: no"
        " provider requests or setup changes occur. Returns the catalogue of sources and the"
        " user's connections, each with its health.",
        "parameters": {
            "type": "object",
            "properties": {
                "server_id": {
                    "type": "string",
                    "description": "Optional. One connector to report on, by its provider id"
                    " (hubspot, google, slack). Never a display name. Omit to list every"
                    " connector.",
                }
            },
            "additionalProperties": False,
        },
    },
    source_status,
    namespace="atlas",
    step=("check", "monitoring availability"),
)
