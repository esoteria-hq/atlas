"""The Connect card on the wire: in a chat, Atlas asks the user to connect
a connector the request needs, with Connect (that connector's own steps on the Connectors page)
and Not now; for an app that connects with only a key, the card asks for the key itself, with
Save (`connect_card.save_key`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.connectors import KeyHelp
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.worth import ProductivityCategory

# waiting: shown with Connect and Not now. connected: the user connected it and Atlas carried on.
# not_now: the user said Not now and Atlas went on without it.
type ConnectCardState = Literal["waiting", "connected", "not_now"]


class CompanionOffer(BaseModel):
    """An available, unconnected app that pairs well with a newly connected one."""

    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    about: str


class ConnectCard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    session_id: str
    tool_call_id: str = Field(
        description="The ask_to_connect step that asked, so the card sits under that reply."
    )
    connector: str = Field(
        description="The provider id Connect opens on the Connectors page, such as hubspot."
    )
    name: str = Field(description='How the Connectors page names it: "HubSpot".')
    why: str = Field(
        description=(
            'Atlas\'s words for what it needs it for: "I need HubSpot to read the Acme deal".'
        )
    )
    state: ConnectCardState
    asked_at: float
    category: ProductivityCategory = Field(
        description=(
            "Its Grow, Save or Answer with the reason: a card made in a chat with no deal "
            "behind it, so an Answer with no amount."
        )
    )
    category_reason: str
    connected_account: str = Field(
        default="",
        description=(
            "Once connected, the account that answered it and its workspace or CRM "
            'account ("sasha@example.com", "Esoteria"), so the user sees which one Atlas '
            "will use; empty otherwise."
        ),
    )
    connected_workspace: str = ""
    target_account: str = Field(
        default="",
        description=(
            "The account and workspace the work needs, when the app is connected to "
            'another; "" for any.'
        ),
    )
    target_workspace: str = ""
    missed_account: str = Field(
        default="",
        description=(
            "While it waits, the account connected since that misses the target, and its workspace."
        ),
    )
    missed_workspace: str = ""
    key_help: KeyHelp | None = Field(
        default=None,
        description=(
            "Where to find the key, for an app that connects with only a key: the card "
            "asks for it in the chat (`connect_card.save_key`). Null for one connected on "
            "the Connectors page."
        ),
    )
    server_url: str = Field(
        default="",
        description=(
            'For a card asked by a server\'s address (connector "custom_mcp"): the MCP '
            "server Connect opens Add a custom connector on, filled in, or its catalog entry's "
            'setup; "" for any other card.'
        ),
    )
    connection_id: str | None = Field(
        default=None,
        description=(
            "For a card asking to reconnect a lost custom connection: that connection, "
            "which Connect opens on Connectors; null for any other card."
        ),
    )
    reconnect: bool = Field(
        default=False,
        description=(
            "True when the card asks to sign in again to an existing connection that lost "
            "access; false for a first-time connect."
        ),
    )
    companions: list[CompanionOffer] = Field(
        default_factory=list[CompanionOffer],
        description=(
            "Once connected, up to three available, unconnected apps that pair with this one; "
            "empty while waiting or after Not now."
        ),
    )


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
    key: str = Field(
        repr=False,
        max_length=8192,
        description="The key as the user pasted it; never shown in logs or to Atlas's model.",
    )


class ConnectCardSaveKeyResult(BaseModel):
    """The card as Save left it: connected, and its chat carrying on, or still waiting with the
    app's refusal."""

    model_config = ConfigDict(extra="forbid")
    card: ConnectCard
    refused: str | None = Field(
        description=(
            "Why the key wasn't taken, in the user's words (`connection.add_key`'s); null "
            "once saved."
        )
    )
