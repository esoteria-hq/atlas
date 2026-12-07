"""The Connectors list on the WebSocket (connector.list): every connector this Atlas knows, and the
user's connections under each."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.connections import (
    ConnectionView,
    KeyProvider,
    Provider,
    SignInOrKeyProvider,
)
from atlas.api.contracts.request_keys import Keyed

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
# How the user connects it: a sign-in in their browser, a key they paste, or either (Stripe:
# an admin installs Esoteria's app, anyone pastes a restricted key).
type ConnectsBy = Literal["sign_in", "key", "sign_in_or_key"]
# What a setting takes: one of its choices, words, or a number written as words ("1").
type SettingKind = Literal["choice", "text", "number"]
# When the drawer asks it: beside the key, once the key is good, or before a sign-in starts (the
# address of an app at the user's own address, which `connection.start` takes).
type SettingAsked = Literal["with_key", "after_key", "before_sign_in"]


class KeyHelp(BaseModel):
    """Where the user finds a key connector's key."""

    model_config = ConfigDict(extra="forbid")

    words: str = Field(
        description=(
            'In the app\'s own words: "In Instantly, Settings, then Integrations, then API keys."'
        )
    )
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
    label: str = Field(description="The question, or the field's label, in the user's words.")
    help: str | None = Field(
        description=(
            "What it is for or where to find it, said under it; null when it needs nothing."
        )
    )
    kind: SettingKind
    choices: list[SettingChoice] = Field(
        description=(
            "A choice's answers, in the order the drawer shows them; empty for words and numbers."
        )
    )
    asked: SettingAsked
    default: str | None = Field(
        description=(
            "What the drawer fills in before the user answers, and what a setting asked "
            "with the key takes when left out; null when none."
        )
    )
    secret: bool = False


class _ConnectorTile(BaseModel):
    """What every connector's tile carries, however it connects."""

    model_config = ConfigDict(extra="forbid")

    name: str
    what: str = Field(
        description=(
            'Its tile\'s one line, what it is for, beside its name: "Only the pages you share".'
        )
    )
    shelf: ConnectorShelf
    key_help: KeyHelp | None = Field(description="Where to find the key; null for a sign-in.")
    settings: list[ConnectorSetting] = Field(
        description=(
            "What its drawer asks besides the key, or before the sign-in, in order; empty "
            "for most sign-ins."
        )
    )
    offered: bool = Field(
        description=(
            "False when this server can't connect it (its client ID or secret isn't in "
            "the key file, and it takes no key): listed, never connectable."
        )
    )
    reads: str = Field(description='What Atlas reads there, as a phrase: "Gmail, Calendar, Drive".')
    may_draft: str | None = Field(
        description=(
            "What Atlas may draft there, each draft waiting for the user's yes; null when "
            "it only reads."
        )
    )
    admin_invite: bool = Field(
        description=(
            "Whether the user can send their admin a link to sign in with instead "
            "(connection.invite): where only an admin may connect it, and this server can "
            "sign in to it."
        )
    )
    connections: list[ConnectionView] = Field(
        description="The user's connections to it, in the order they were first made."
    )
    why: str | None = Field(
        default=None,
        description=(
            "Why it is worth connecting, beside `what`, for an app not connected whose "
            "signed-in site the user had in front on their Mac on enough days lately, "
            'under its name on the tile: "Open on 6 days in the past month." Counted by '
            "code from Glances; null for any other."
        ),
    )


class OwnAppView(BaseModel):
    """How the user registers their own app with a vendor, on an Atlas with no client of
    Esoteria's there (a Self-hosted Atlas), and the one they saved; its secret never comes. Where
    the Mac download carries Esoteria's desktop app (`built_in`), Connect works without one, and
    an own app saved signs in instead until it is removed."""

    model_config = ConfigDict(extra="forbid")

    console: str = Field(description="The vendor's page where the app is made.")
    steps: list[str] = Field(description="What to do there, in order, in plain words.")
    return_address: str = Field(
        description=(
            "The address to register as the app's return (redirect) address, exactly as written."
        )
    )
    scopes: list[str] = Field(
        description=(
            "The scopes Atlas asks for, to add by name where the vendor asks for them; "
            "empty where it doesn't. `optional_scopes` are those to add as optional "
            "(HubSpot's)."
        )
    )
    optional_scopes: list[str]
    client_id: str | None = Field(
        description="The saved app's client ID; null until the user saves one."
    )
    built_in: bool = Field(
        description=(
            "Whether this Atlas signs in through Esoteria's desktop app when no own app "
            "is saved, so the drawer offers Connect at once and the own app as an "
            "alternative."
        )
    )
    kind: Literal["client"]


class OwnAppTokenView(BaseModel):
    """The user's own app, made from a manifest, whose token the user pastes to connect.

    For a vendor whose sign-in can't return to this Atlas (Slack's returns only to https): made
    from Atlas's manifest and installed in the user's account, the app shows a token the user
    pastes (connector.own_app.connect), each paste a connection. Where the Mac download carries
    Esoteria's desktop app (`built_in`), Connect works without one.
    """

    model_config = ConfigDict(extra="forbid")

    console: str
    steps: list[str]
    manifest: str = Field(
        description="The app's manifest, to paste into the vendor's page as it is (JSON)."
    )
    token_name: str = Field(
        description=(
            'The token, as the vendor\'s page names it ("User OAuth Token"), and what it '
            "starts with."
        )
    )
    token_prefix: str
    built_in: bool = Field(
        description=(
            "Whether this Atlas signs in through Esoteria's desktop app, so the drawer "
            "offers Connect at once and the own app, whose token reads faster, as an "
            "alternative."
        )
    )
    kind: Literal["token"]


type OwnAppOffer = Annotated[OwnAppView | OwnAppTokenView, Field(discriminator="kind")]


class SignInConnectorView(_ConnectorTile):
    """A connector the user signs in to, a tile on the Connectors page."""

    id: Provider
    connects_by: Literal["sign_in"]
    own_app: OwnAppOffer | None = Field(
        default=None,
        description=(
            "The user's own app, where this Atlas offers one; null where it signs in through "
            "Esoteria's hosted app or offers none. `offered` turns true once a client is saved, "
            "or at once through Esoteria's desktop app (`built_in`); an app whose token is "
            "pasted leaves it false, as each token is a connection of its own."
        ),
    )


class KeyConnectorView(_ConnectorTile):
    """A connector the user pastes a key for, a tile on the Connectors page.

    One taking a sign-in or a key is this on a server that can't sign in to it.
    """

    id: KeyProvider
    connects_by: Literal["key"]


class SignInOrKeyConnectorView(_ConnectorTile):
    """A connector the user signs in to or pastes a key for (Stripe, Linear), a tile on the page.

    Its key is where `key_help` says. Where Atlas offers the user's own app with the vendor, as
    for one they sign in to, `own_app` says how; with no client set up yet, the key alone connects
    it until one is saved.
    """

    id: SignInOrKeyProvider
    connects_by: Literal["sign_in_or_key"]
    own_app: OwnAppOffer | None = None


# One connector, a tile on the Connectors page: its id is a provider of the kind it connects by.
type ConnectorView = Annotated[
    SignInConnectorView | KeyConnectorView | SignInOrKeyConnectorView,
    Field(discriminator="connects_by"),
]


class ConnectorListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConnectorListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connectors: list[ConnectorView] = Field(
        description=(
            "Every connector this Atlas knows, offered here or not, in the order the page "
            "lists them."
        )
    )


class OwnAppSaveParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: Provider
    client_id: str = Field(
        max_length=500,
        description="As the vendor showed them, pasted; Atlas trims the space around them.",
    )
    client_secret: str = Field(max_length=500, repr=False)


class OwnAppSaveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OwnAppRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: Provider


class OwnAppRemoveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OwnAppConnectParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: Provider
    token: str = Field(
        max_length=500,
        repr=False,
        description=(
            "The token the user's own app showed, pasted; Atlas trims the space around it."
        ),
    )


class OwnAppConnectResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection: ConnectionView


# The key file's name for each ID of Esoteria's desktop apps (`BuiltInApp`'s `client_id` and
# `client_secret`), as the signed Mac app carries them and the installer writes them.
type BuiltInAppKey = Literal[
    "GOOGLE_DESKTOP_CLIENT_ID",
    "GOOGLE_DESKTOP_CLIENT_SECRET",
    "MS_DESKTOP_CLIENT_ID",
    "SLACK_DESKTOP_CLIENT_ID",
    "LINEAR_DESKTOP_CLIENT_ID",
    "ATLAS_GITHUB_DESKTOP_CLIENT_ID",
]


class BuiltInAppId(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: BuiltInAppKey
    value: str = Field(
        min_length=1,
        max_length=500,
        pattern=r"^[A-Za-z0-9._~-]+$",
        repr=False,
        description=(
            "Only what a shell reading the key file takes as written, as the installer keeps it."
        ),
    )


class BuiltInAppsOfferParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    apps: list[BuiltInAppId] = Field(max_length=6)


class BuiltInAppsOfferResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kept: list[BuiltInAppKey] = Field(
        description=(
            "The names this Atlas kept: those neither its environment nor its key file held before."
        )
    )
