"""The Connect card on the wire (GLOSSARY: Connect card): in a chat, Atlas asks the user to connect
a connector the request needs, with Connect (that connector's own steps on the Connectors page)
and Not now; for an app that connects with only a key, the card asks for the key itself, with
Save (`connect_card.save_key`). Connecting is the user's reply and Atlas carries on; Not now is
too, and Atlas does what it can without it."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.connectors import KeyHelp
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.worth import ProductivityCategory

# waiting: shown with Connect and Not now. connected: the rep connected it and Atlas carried on.
# not_now: the rep said Not now and Atlas went on without it.
type ConnectCardState = Literal["waiting", "connected", "not_now"]


class ConnectCard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    session_id: str
    # The ask_to_connect step that asked, so the card sits under that reply.
    tool_call_id: str
    # The provider id Connect opens on the Connectors page, such as hubspot.
    connector: str
    # How the Connectors page names it: "HubSpot".
    name: str
    # Atlas's words for what it needs it for: "I need HubSpot to read the Acme deal".
    why: str
    state: ConnectCardState
    asked_at: float
    # Its Grow, Save or Answer with the reason: a card made in a chat with no deal behind it, so
    # an Answer with no amount.
    category: ProductivityCategory
    category_reason: str
    # Once connected, the account that answered it and its workspace or CRM account
    # ("sasha@example.com", "Esoteria"), so the user sees which one Atlas will use; empty otherwise.
    connected_account: str = ""
    connected_workspace: str = ""
    # The account and workspace the work needs, when the app is connected to another; "" for any.
    target_account: str = ""
    target_workspace: str = ""
    # While it waits, the account connected since that misses the target, and its workspace.
    missed_account: str = ""
    missed_workspace: str = ""
    # Where to find the key, for an app that connects with only a key: the card asks for it in
    # the chat (`connect_card.save_key`). Null for one connected on the Connectors page.
    key_help: KeyHelp | None = None
    # For a card asked by a server's address (connector "custom_mcp"): the MCP server Connect
    # opens Add custom MCP on, filled in, or its catalog entry's setup; "" for any other card.
    server_url: str = ""
    # For a card asking to reconnect a lost custom connection: that connection, which Connect
    # opens on Connectors; null for any other card.
    connection_id: str | None = None


class ConnectCardPayload(BaseModel):
    """Atlas asked to connect (right after its AskToConnect step's tool.complete), or the card
    settled: connected or Not now."""

    model_config = ConfigDict(extra="forbid")
    card: ConnectCard


class ConnectCardListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str


class ConnectCardListResult(BaseModel):
    """Oldest first."""

    model_config = ConfigDict(extra="forbid")
    cards: list[ConnectCard]


class ConnectCardNotNowParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    card_id: str


class ConnectCardNotNowResult(BaseModel):
    """The card as Not now left it; its chat carries on without the connector."""

    model_config = ConfigDict(extra="forbid")
    card: ConnectCard


class ConnectCardSaveKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    card_id: str
    # The key as the user pasted it; never shown in logs or to Atlas's model.
    key: str = Field(repr=False, max_length=8192)


class ConnectCardSaveKeyResult(BaseModel):
    """The card as Save left it: connected, and its chat carrying on, or still waiting with the
    app's refusal."""

    model_config = ConfigDict(extra="forbid")
    card: ConnectCard
    # Why the key wasn't taken, in the user's words (`connection.add_key`'s); null once saved.
    refused: str | None
