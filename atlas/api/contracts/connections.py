"""Connections on the WebSocket: connection.start, .invite, .add_key, .update, .list and .remove."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed
from atlas.integrations.sign_out_reasons import SignOutReason as SignOutReason

# A provider the user signs in to; an app of the apps table (`atlas.apps`) that signs in joins it.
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
    "monid",
    "treg",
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
    "gusto",
    "docusign",
    "x",
    "linkedin_publish",
]
# A provider the user connects with a key they paste; an app of the apps table connected with a key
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
    "blitz",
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
    "okta",
    "datadog",
    "pagerduty",
    "aws",
    "intercom",
    "bigquery",
    "snowflake",
    "shopify",
    "google_analytics",
    "google_search_console",
    "google_ads",
    "meta_ads",
    "square",
    "instagram",
    "plaid",
    "mixpanel",
    "box",
    "zoom",
    "workday",
]
# A provider the user signs in to or connects with a key: one both lists name.
type SignInOrKeyProvider = Literal["stripe", "linear", "github", "figma", "pipedrive", "notion"]
type ConnectionState = Literal["connected", "needs_reconnect"]


class ConnectionStartParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: Provider
    settings: dict[str, str] = Field(
        default_factory=dict[str, str],
        description=(
            "Answers to the connector's settings asked before its sign-in (`asked: "
            "\"before_sign_in\"`), by setting id: n8n's `address`, the user's own n8n. "
            "Empty for every other provider."
        ),
    )
    login_hint: str | None = Field(
        default=None,
        max_length=254,
        pattern=r"^[^@\s&?#=]+@[^@\s&?#=]+$",
        description=(
            "The email to sign in as (the Account's), so Google or Microsoft skips its "
            "account chooser and shows only Allow; ignored by every other provider."
        ),
    )
    relay_port: int | None = Field(
        default=None,
        ge=1,
        le=65535,
        description=(
            "Where the app's sign-in relay listens on the user's computer, while Atlas runs on "
            "another: a sign-in through Esoteria's desktop app comes back to this port there in "
            "place of the engine's, and the app hands it on. Every other sign-in ignores it."
        ),
    )


class DeviceCodeView(BaseModel):
    """The code the user types on the vendor's page to sign in (GitHub's through Esoteria's
    desktop app). The engine asks the vendor until they have: the connection lands, or the
    sign-in's problem says the code ran out or they said no (connection.list)."""

    model_config = ConfigDict(extra="forbid")

    user_code: str
    expires_at: float = Field(description="When the code runs out, in Unix seconds.")


class ConnectionStartResult(BaseModel):
    """The provider's consent page, which the desktop opens in the user's browser; for a sign-in
    by code, the vendor's page where the user types `device`'s code, which the desktop shows
    first and opens only when asked."""

    model_config = ConfigDict(extra="forbid")

    url: str
    sign_in_host: str | None = Field(
        description=(
            "The host that page is on, for an app at the user's own address (n8n), which "
            "the desktop opens for this one sign-in; null for every other provider, whose "
            "sign-in hosts it knows."
        )
    )
    device: DeviceCodeView | None = Field(
        description="The code to type at `url`; null for every sign-in that comes back to Atlas."
    )


class ConnectionInviteParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: Provider


class ConnectionInviteResult(BaseModel):
    """An admin link: the user sends it to their finance admin, who opens it to sign in."""

    model_config = ConfigDict(extra="forbid")

    url: str
    expires_at: float = Field(
        description="When it stops working (Unix seconds): seven days after it was made."
    )


class Workspace(BaseModel):
    """The provider workspace a connection is in: its id, name and address.

    Settings shows its name and address; the Mac's Glances match its id and address with a page's
    address."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        description=(
            "The provider's own id for it: Slack's team id (T0ACME), Notion's workspace "
            "id. The Mac's Glances match it with a page's address "
            "(desktop/src/main/glances/app-accounts.ts)."
        )
    )
    name: str
    address: str = Field(description="Its address, such as acme.slack.com; empty for Notion.")


class CrmAccount(BaseModel):
    """The CRM account a connection is in: its id and name.

    Settings shows its name; the Mac's Glances match its id with a page's address."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(
        description=(
            "The provider's own id for it: HubSpot's portal id (12345678), a Salesforce "
            "org's id. The Mac's Glances match it with a page's address "
            "(desktop/src/main/glances/app-accounts.ts)."
        )
    )
    name: str = Field(
        description=(
            "As the user knows it: HubSpot's account domain, such as northwind.io; a "
            "Salesforce org's or Pipedrive company's name, such as Northwind."
        )
    )


def _none(value: object) -> bool:
    return value is None


def _empty(value: object) -> bool:
    return not value


class ConnectionView(BaseModel):
    """One of the user's accounts Atlas is linked to, as Settings shows it. No token, ever."""

    model_config = ConfigDict(extra="forbid")

    id: str
    provider: Provider | KeyProvider
    address: str = Field(
        description=(
            "In Slack or Notion, the user’s workspace email; in a CRM, the user’s email "
            "there; for an app at the user's own address that gives none (n8n), the host "
            "it is at; empty where the provider gives none (Instantly)."
        )
    )
    name: str = Field(
        description=(
            "The name the account goes by (an Instantly workspace's); empty when the "
            "provider gave none."
        )
    )
    state: ConnectionState
    products: list[str] = Field(
        description='The products the account let Atlas use, such as "Gmail" and "Calendar".'
    )
    problem: str | None = Field(
        description="Why it needs reconnecting, in the user's words; null while connected."
    )
    workspace: Workspace | None = Field(
        description="The Slack or Notion workspace; null for any other provider."
    )
    crm_account: CrmAccount | None = Field(
        description="The CRM account it is in; null for any other provider."
    )
    settings: dict[str, str] = Field(
        description=(
            "Answers the user gave when connecting it, by setting id (the connector's "
            "`settings`), such as Instantly's `crm_recording` or n8n's `address`; empty "
            "when it asks none or none was answered yet."
        )
    )
    notice: str | None = Field(
        description=(
            "What the user should know of it while it works, in their words, from its "
            "last connect: a Clay research function Clay couldn't find; null when "
            "nothing."
        )
    )
    connected_by: str | None = Field(
        description=(
            "Who signed in to make it through an admin link, as the provider reports them "
            "(finance@acme.com); null when the user made it."
        )
    )
    connected_at: float = Field(
        default=0.0,
        description="Unix timestamp of the last connect or reconnect.",
    )
    sign_out_reason: SignOutReason | None = Field(
        default=None,
        exclude_if=_none,
        description="Structured reason the provider signed Atlas out; omitted while connected.",
    )
    sign_out_help_url: str | None = Field(
        default=None,
        exclude_if=_none,
        description="Help page for recurring sign-out issues, such as Google Security Checkup.",
    )
    blocked_products: list[str] = Field(
        default_factory=list[str],
        exclude_if=_empty,
        description="Products requested on the last sign-in that were not granted or were blocked.",
    )
    selected_repositories: int | None = Field(
        default=None,
        exclude_if=_none,
        description=(
            "Count of repositories selected for a GitHub connection; omitted for other providers."
        ),
    )


class ConnectionListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SignInProblem(BaseModel):
    """Why the user's last sign-in didn't connect, in their words."""

    model_config = ConfigDict(extra="forbid")

    provider: Provider
    text: str
    admin_link: str | None = Field(
        description=(
            "Where their company's IT admin approves Atlas, when that is what it needs; else null."
        )
    )


class ConnectionListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connections: list[ConnectionView] = Field(
        description=(
            "In the order the user first made them; the first with email is their default "
            "for new emails."
        )
    )
    providers: list[Provider] = Field(
        description="The providers this server can connect, in the Connectors page's order."
    )
    sign_in_problem: SignInProblem | None = Field(
        description=(
            "The last sign-in that didn't connect, until the next one starts; null otherwise."
        )
    )


class ConnectionRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    connection_id: str
    forget: bool = Field(
        default=False,
        description=(
            "Also delete what Atlas read from the account and what it built only from that"
            " (`store.connection_forget`); Google's alone, refused (invalid params) for another"
            " provider."
        ),
    )


class ConnectionRemoveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConnectionAddKeyParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    connector: KeyProvider
    secrets: dict[str, str] = Field(default_factory=dict, repr=False)
    key: str = Field(description="The key as the user pasted it.")
    settings: dict[str, str] = Field(
        description=(
            "Answers to the connector's settings asked beside the key (`asked: "
            '"with_key"`), by setting id; a setting left out takes its default.'
        )
    )


class SettingGuess(BaseModel):
    """Atlas's guess at a setting asked once the key is good: the drawer pre-fills it.

    `because` says why, in the user's words.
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

    connection: ConnectionView | None = Field(description="Null when refused.")
    refused: str | None = Field(
        description="Why the key wasn't taken, in the user's words; null once connected."
    )
    guesses: dict[str, SettingGuess] = Field(
        description=(
            "Atlas's guesses at the settings asked once the key is good (`asked: "
            '"after_key"`), by setting id: Instantly\'s `crm_recording` is "yes" when its '
            "webhooks point at a CRM recorder."
        )
    )
    setup: MessagingSetupView | None = None


class ConnectionUpdateParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    connection_id: str
    settings: dict[str, str] = Field(
        description=(
            "Answers to the connector's settings, by setting id; settings left out keep "
            "their answers."
        )
    )


class ConnectionUpdateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection: ConnectionView


class ConnectionsChangedPayload(BaseModel):
    """The user's connections changed (one made, reconnected, changed or removed, whoever did it):
    read again what rests on them."""

    model_config = ConfigDict(extra="forbid")
