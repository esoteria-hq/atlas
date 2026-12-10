"""Read Profile source capability and monitoring health through the shared engine tool port."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.tools.registry import (
    ToolContext,
    register,
    schema_from_model,
    tool_error,
    typed_handler,
)


class ConnectorStatusParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server_id: str | None = Field(
        default=None,
        description="Optional. One connector to report on, by its provider id"
        " (hubspot, google, slack). Never a display name. Omit to list every connector.",
    )


async def source_status(params: ConnectorStatusParams, context: ToolContext) -> str:
    if context.decision.routine_control is None:
        return tool_error("Source monitoring information is unavailable on this surface.")
    raw = params.model_dump(exclude_none=True)
    return await context.decision.routine_control("GetConnectorStatus", raw, context)


register(
    "GetConnectorStatus",
    schema_from_model(
        "The status of the user's connectors: what each source can do (its"
        " documented capabilities) and, for each connected account, the health of its installed"
        " monitoring. Pass server_id (the connector's provider id, such as hubspot, NEVER a"
        " display name) for one connector; omit it to list everything. A capability does not"
        " grant permission or prove that a subscription is installed. Not for asking the user"
        " to connect an app: use AskToConnect. Read-only and never needs the user's permission: no"
        " provider requests or setup changes occur. Returns the catalogue of sources and the"
        " user's connections, each with its health.",
        ConnectorStatusParams,
    ),
    typed_handler(ConnectorStatusParams, source_status),
    namespace="atlas",
    step=("check", "monitoring availability"),
)
