"""MCP App cards on the wire: the app a custom or hosted MCP tool answered
with, shown under that step's reply in a sealed frame, and the tool calls the app makes, which the
engine runs only after the user's click in it, only for a read of that connection
(docs/adr/2026-11-02-mcp-app-cards-run-sealed-and-call-back-through-the-engine.md)."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.events import JsonValue
from atlas.api.contracts.request_keys import Keyed


class McpAppPage(BaseModel):
    """An app's page as its server served it, and the https origins it declared: those it reaches
    (connect), and those its scripts, styles, pictures and fonts load from (resource). One page
    serves every card of that app and content."""

    model_config = ConfigDict(extra="forbid")
    id: str
    html: str
    connect_domains: list[str]
    resource_domains: list[str]


class McpAppCard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    session_id: str
    tool_call_id: str = Field(
        description="The step that called the tool, so the card sits under that reply."
    )
    server: str = Field(
        description='How the connection is named ("Company CRM"), and the tool that answered.'
    )
    tool: str
    page_id: str = Field(description="The `McpAppPage` it shows.")
    tool_input: dict[str, JsonValue] = Field(
        description=(
            "What the tool was called with, and its MCP CallToolResult as the server sent "
            "it, which the app is told as it starts."
        )
    )
    tool_result: dict[str, JsonValue]


class McpAppCardPayload(BaseModel):
    """An MCP step answered with its app (right after that step's tool.complete), with its page."""

    model_config = ConfigDict(extra="forbid")
    card: McpAppCard
    page: McpAppPage


class McpAppListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str


class McpAppListResult(BaseModel):
    """The cards oldest first, and the pages they show, each once."""

    model_config = ConfigDict(extra="forbid")
    cards: list[McpAppCard]
    pages: list[McpAppPage]


class McpAppCallParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    card_id: str
    name: str = Field(
        min_length=1,
        max_length=256,
        description=(
            "A tool of the card's connection, by name, and its arguments, as the app asked."
        ),
    )
    arguments: dict[str, JsonValue]
    user_activated: bool = Field(
        description=(
            "The user clicked in the app just before it asked: without that, nothing runs."
        )
    )


class McpAppCallResult(BaseModel):
    """The tool's MCP CallToolResult as the server sent it, for the app alone: it never reaches
    the model."""

    model_config = ConfigDict(extra="forbid")
    result: dict[str, JsonValue]
