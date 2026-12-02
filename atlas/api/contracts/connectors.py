"""The Connectors list on the WebSocket (connector.list): every connector this Atlas knows, and the
rep's connections under each."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.connections import (
    ConnectionView,
    KeyProvider,
    Provider,
    SignInOrKeyProvider,
)

# The shelf a connector sits on, in the order the Connectors page shows them.
type ConnectorShelf = Literal[
    "crm",
    "find_people",
    "research",
    "outreach",
    "automation",
    "finance",
    "mail_and_calendar",
    "chat",
    "docs",
    "projects",
    "code",
]
# How the rep connects it: a sign-in in their browser, a key they paste, or either (Stripe:
# an admin installs Esoteria's app, anyone pastes a restricted key).
type ConnectsBy = Literal["sign_in", "key", "sign_in_or_key"]
# What a setting takes: one of its choices, words, or a number written as words ("1").
type SettingKind = Literal["choice", "text", "number"]
# When the drawer asks it: beside the key, once the key is good, or before a sign-in starts (the
# address of an app at the rep's own address, which `connection.start` takes).
type SettingAsked = Literal["with_key", "after_key", "before_sign_in"]


class KeyHelp(BaseModel):
    """Where the rep finds a key connector's key."""

    model_config = ConfigDict(extra="forbid")

    # In the app's own words: "In Instantly, Settings, then Integrations, then API keys."
    words: str
    link: str


class SettingChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str
    label: str


class ConnectorSetting(BaseModel):
    """A question a connector's drawer asks besides the key or the sign-in: the connection's
    setting.

    Kept under its id: Instantly's CRM-recording question, asked once the key is good; Clay's
    research function and credits per company, asked beside the key; n8n's address, asked before
    its sign-in.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    # The question, or the field's label, in the rep's words.
    label: str
    # What it is for or where to find it, said under it; null when it needs nothing.
    help: str | None
    kind: SettingKind
    # A choice's answers, in the order the drawer shows them; empty for words and numbers.
    choices: list[SettingChoice]
    asked: SettingAsked
    # What the drawer fills in before the rep answers, and what a setting asked with the key
    # takes when left out; null when none.
    default: str | None
    secret: bool = False


class _ConnectorTile(BaseModel):
    """What every connector's tile carries, however it connects."""

    model_config = ConfigDict(extra="forbid")

    name: str
    # Its tile's one line, what it is for, beside its name: "Only the pages you share".
    what: str
    shelf: ConnectorShelf
    # Where to find the key; null for a sign-in.
    key_help: KeyHelp | None
    # What its drawer asks besides the key, or before the sign-in, in order; empty for most
    # sign-ins.
    settings: list[ConnectorSetting]
    # False when this server can't connect it (its client ID or secret isn't in the key file, and
    # it takes no key): listed, never connectable.
    offered: bool
    # What Atlas reads there, as a phrase: "Gmail, Calendar, Drive".
    reads: str
    # What Atlas may draft there, each draft waiting for the rep's yes; null when it only reads.
    may_draft: str | None
    # Whether the rep can send their admin a link to sign in with instead (connection.invite):
    # where only an admin may connect it, and this server can sign in to it.
    admin_invite: bool
    # The rep's connections to it, in the order they were first made.
    connections: list[ConnectionView]
    # Why it is worth connecting, beside `what`, for an app not connected whose signed-in site the
    # user had in front on their Mac on enough days lately, under its name on the tile: "Open on
    # 6 days in the past month." Counted by code from Glances; null for any other.
    why: str | None = None


class SignInConnectorView(_ConnectorTile):
    """A connector the user signs in to, a tile on the Connectors page."""

    id: Provider
    connects_by: Literal["sign_in"]


class KeyConnectorView(_ConnectorTile):
    """A connector the user pastes a key for, a tile on the Connectors page.

    One taking a sign-in or a key is this on a server that can't sign in to it.
    """

    id: KeyProvider
    connects_by: Literal["key"]


class SignInOrKeyConnectorView(_ConnectorTile):
    """A connector the user signs in to or pastes a key for (Stripe), a tile on the page."""

    id: SignInOrKeyProvider
    connects_by: Literal["sign_in_or_key"]


# One connector, a tile on the Connectors page: its id is a provider of the kind it connects by.
type ConnectorView = Annotated[
    SignInConnectorView | KeyConnectorView | SignInOrKeyConnectorView,
    Field(discriminator="connects_by"),
]


class ConnectorListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConnectorListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Every connector this Atlas knows, offered here or not, in the order the page lists them.
    connectors: list[ConnectorView]
