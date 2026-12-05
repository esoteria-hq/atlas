"""Connections on the WebSocket: connection.start, .invite, .add_key, .update, .list and .remove.

connection.start begins a sign-in, given what its connector asks before it (the address of an app
at the rep's own address); connection.invite makes an admin link for the rep's finance admin to
sign in with instead; connection.add_key connects with a key the rep pasted;
connection.update changes a connection's settings.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# A provider the rep signs in to; an app of the apps table (`atlas.apps`) that signs in joins it.
type Provider = Literal[
    "dataverse",
    "zoho_books",
    "zoho_crm",
    "zoho_desk",
    "custom_mcp",
    "google",
    "microsoft",
    "slack",
    "notion",
    "linear",
    "figma",
    "hubspot",
    "salesforce",
    "pipedrive",
    "github",
    "apollo",
    "reddit",
    "attio",
    "close",
    "folk",
    "streak",
    "dayai",
    "affinity",
    "activecampaign",
    "copper",
    "intercom",
    "hunter",
    "prospeo",
    "rocketreach",
    "anymailfinder",
    "findymail",
    "lusha",
    "leadmagic",
    "dropcontact",
    "bouncer",
    "tomba",
    "theirstack",
    "storeleads",
    "explorium",
    "n8n",
    "calendly",
    "fireflies",
    "dropbox",
    "gamma",
    "canva",
    "miro",
    "atlassian",
    "asana",
    "monday",
    "clickup",
    "todoist",
    "airtable",
    "brex",
    "mercury",
    "expensify",
    "navan",
    "ramp",
    "stripe",
    "link",
    "quickbooks",
    "xero",
]
# A provider the rep connects with a key they paste; an app of the apps table connected with a key
# joins it, and those taking a sign-in or a key (Stripe, Linear) are here too.
type KeyProvider = Literal[
    "exa",
    "apify",
    "bright_data",
    "agentmail",
    "twilio",
    "whatsapp_business",
    "glean",
    "firecrawl",
    "mailgun",
    "instantly",
    "clay",
    "scrapecreators",
    "youtube",
    "x_official",
    "xquik",
    "nutshell",
    "icypeas",
    "signalhire",
    "fullenrich",
    "zerobounce",
    "coresignal",
    "smartlead",
    "stripe",
    "linear",
    "github",
    "figma",
    "pipedrive",
    "notion",
]
# A provider the user signs in to or connects with a key: one both lists name.
type SignInOrKeyProvider = Literal["stripe", "linear", "github", "figma", "pipedrive", "notion"]
type ConnectionState = Literal["connected", "needs_reconnect"]


class ConnectionStartParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: Provider
    # Answers to the connector's settings asked before its sign-in (`asked: "before_sign_in"`), by
    # setting id: n8n's `address`, the rep's own n8n. Empty for every other provider.
    settings: dict[str, str] = Field(default_factory=dict[str, str])
    # The email to sign in as (the Account's), so Google or Microsoft skips its account chooser
    # and shows only Allow; ignored by every other provider.
    login_hint: str | None = Field(
        default=None, max_length=254, pattern=r"^[^@\s&?#=]+@[^@\s&?#=]+$"
    )
    # Where the app's sign-in relay listens on the user's computer, while Atlas runs on another: a
    # sign-in through Esoteria's desktop app comes back to this port there in place of the
    # engine's, and the app hands it on. Every other sign-in ignores it.
    relay_port: int | None = Field(default=None, ge=1, le=65535)


class DeviceCodeView(BaseModel):
    """The code the user types on the vendor's page to sign in (GitHub's through Esoteria's
    desktop app). The engine asks the vendor until they have: the connection lands, or the
    sign-in's problem says the code ran out or they said no (connection.list)."""

    model_config = ConfigDict(extra="forbid")

    user_code: str
    # When the code runs out, in Unix seconds.
    expires_at: float


class ConnectionStartResult(BaseModel):
    """The provider's consent page, which the desktop opens in the user's browser; for a sign-in
    by code, the vendor's page where the user types `device`'s code, which the desktop shows
    first and opens only when asked."""

    model_config = ConfigDict(extra="forbid")

    url: str
    # The host that page is on, for an app at the rep's own address (n8n), which the desktop opens
    # for this one sign-in; null for every other provider, whose sign-in hosts it knows.
    sign_in_host: str | None
    # The code to type at `url`; null for every sign-in that comes back to Atlas.
    device: DeviceCodeView | None


class ConnectionInviteParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: Provider


class ConnectionInviteResult(BaseModel):
    """An admin link: the rep sends it to their finance admin, who opens it to sign in."""

    model_config = ConfigDict(extra="forbid")

    url: str
    # When it stops working (Unix seconds): seven days after it was made.
    expires_at: float


class Workspace(BaseModel):
    """The provider workspace a connection is in: its id, name and address.

    Settings shows its name and address; the Mac's Glances match its id and address with a page's
    address."""

    model_config = ConfigDict(extra="forbid")

    # The provider's own id for it: Slack's team id (T0ACME), Notion's workspace id. The Mac's
    # Glances match it with a page's address (desktop/src/main/glances/app-accounts.ts).
    id: str
    name: str
    # Its address, such as acme.slack.com; empty for Notion.
    address: str


class CrmAccount(BaseModel):
    """The CRM account a connection is in: its id and name.

    Settings shows its name; the Mac's Glances match its id with a page's address."""

    model_config = ConfigDict(extra="forbid")

    # The provider's own id for it: HubSpot's portal id (12345678), a Salesforce org's id. The
    # Mac's Glances match it with a page's address (desktop/src/main/glances/app-accounts.ts).
    id: str
    # As the rep knows it: HubSpot's account domain, such as northwind.io; a Salesforce org's or
    # Pipedrive company's name, such as Northwind.
    name: str


class ConnectionView(BaseModel):
    """One of the rep's accounts Atlas is linked to, as Settings shows it. No token, ever."""

    model_config = ConfigDict(extra="forbid")

    id: str
    provider: Provider | KeyProvider
    # In Slack or Notion, the rep’s workspace email; in a CRM, the rep’s email there; for an app at
    # the rep's own address that gives none (n8n), the host it is at; empty where the provider
    # gives none (Instantly).
    address: str
    # The name the account goes by (an Instantly workspace's); empty when the provider gave none.
    name: str
    state: ConnectionState
    # The products the account let Atlas use, such as "Gmail" and "Calendar".
    products: list[str]
    # Why it needs reconnecting, in the rep's words; null while connected.
    problem: str | None
    # The Slack or Notion workspace; null for any other provider.
    workspace: Workspace | None
    # The CRM account it is in; null for any other provider.
    crm_account: CrmAccount | None
    # Answers the rep gave when connecting it, by setting id (the connector's `settings`), such
    # as Instantly's `crm_recording` or n8n's `address`; empty when it asks none or none was
    # answered yet.
    settings: dict[str, str]
    # What the rep should know of it while it works, in their words, from its last connect: a
    # Clay research function Clay couldn't find; null when nothing.
    notice: str | None
    # Who signed in to make it through an admin link, as the provider reports them
    # (finance@acme.com); null when the rep made it.
    connected_by: str | None


class ConnectionListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SignInProblem(BaseModel):
    """Why the rep's last sign-in didn't connect, in their words."""

    model_config = ConfigDict(extra="forbid")

    provider: Provider
    text: str
    # Where their company's IT admin approves Atlas, when that is what it needs; else null.
    admin_link: str | None


class ConnectionListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # In the order the rep first made them; the first with email is their default for new emails.
    connections: list[ConnectionView]
    # The providers this server can connect, in the Connectors page's order.
    providers: list[Provider]
    # The last sign-in that didn't connect, until the next one starts; null otherwise.
    sign_in_problem: SignInProblem | None


class ConnectionRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    connection_id: str


class ConnectionRemoveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConnectionAddKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    connector: KeyProvider
    secrets: dict[str, str] = Field(default_factory=dict, repr=False)
    # The key as the rep pasted it.
    key: str
    # Answers to the connector's settings asked beside the key (`asked: "with_key"`), by setting
    # id; a setting left out takes its default.
    settings: dict[str, str]


class SettingGuess(BaseModel):
    """Atlas's guess at a setting asked once the key is good: the drawer pre-fills it.

    `because` says why, in the rep's words.
    """

    model_config = ConfigDict(extra="forbid")

    value: str
    because: str


class MessagingSetupView(BaseModel):
    """The provider-side setup to finish after a messaging account connects."""

    model_config = ConfigDict(extra="forbid")

    callback_url: str | None
    verification_token: str | None = Field(repr=False)
    routed: bool
    instructions: str


class ConnectionAddKeyResult(BaseModel):
    """The connection the key made, or why not; a refused key is never stored."""

    model_config = ConfigDict(extra="forbid")

    # Null when refused.
    connection: ConnectionView | None
    # Why the key wasn't taken, in the rep's words; null once connected.
    refused: str | None
    # Atlas's guesses at the settings asked once the key is good (`asked: "after_key"`), by
    # setting id: Instantly's `crm_recording` is "yes" when its webhooks point at a CRM recorder.
    guesses: dict[str, SettingGuess]
    setup: MessagingSetupView | None = None


class ConnectionUpdateParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    connection_id: str
    # Answers to the connector's settings, by setting id; settings left out keep their answers.
    settings: dict[str, str]


class ConnectionUpdateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection: ConnectionView


class ConnectionsChangedPayload(BaseModel):
    """The user's connections changed (one made, reconnected, changed or removed, whoever did it):
    read again what rests on them."""

    model_config = ConfigDict(extra="forbid")
