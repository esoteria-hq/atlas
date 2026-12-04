"""Atlas's own connectors, the ones with code of their own (Google, Slack, HubSpot, Stripe and the
rest), one entry each, in the order the Connectors page lists them within a shelf: the name the
user knows it by, its tile, how it connects, the key file's names for Esoteria's client and for
its built-in desktop app, its finance switch and whether an admin link is offered, and how the user
registers their own app; and the page's shelves in order, which every
list of connectors follows (`in_page_order`).
An app of the apps table is its `App` entry instead (`atlas.apps`). Data only
(.scratch/connector-entries/spec.md, Decision 1): each layer keeps its own behaviour for a native
connector (its sign-in in `integrations.providers`, its clients in `connections.reach`) and checks
it against these entries as it loads. The store's provider names read it, so it is a leaf that
imports nothing of Atlas but the apps table's entry (`pyproject.toml`, import-linter;
docs/adr/2026-11-05-a-native-connector-is-one-entry-every-layer-reads.md)."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.apps_entry import AppSetting, AppShelf, KeyHelp

# The Connectors page's shelves: the apps table's, and Slack's.
type Shelf = AppShelf | Literal["chat"]
# How the user connects it: a sign-in in their browser, a key they paste, or either (Stripe: an
# admin installs Esoteria's app, anyone pastes a restricted key).
type ConnectsBy = Literal["sign_in", "key", "sign_in_or_key"]


@dataclass(frozen=True, kw_only=True)
class Tile:
    """The connector as its tile on the Connectors page shows it."""

    shelf: Shelf
    # Its one line, what it is for ("Only the pages you share").
    line: str
    # What it reads and what it may draft, in the drawer's words; None when it drafts nothing.
    reads: str
    may_draft: str | None
    # The tile's name where it isn't the connector's ("Microsoft 365").
    name: str | None = None
    # Where to find its key; None for a sign-in.
    key_help: KeyHelp | None = None
    # What its key drawer asks besides the key, kept as the connection's settings.
    settings: tuple[AppSetting, ...] = ()


@dataclass(frozen=True, kw_only=True)
class PastedToken:
    """The token the user's own app shows once installed, pasted in place of a sign-in where the
    vendor returns a sign-in only to an https address, which a Self-hosted Atlas doesn't have
    (Slack). The app is made from the manifest its sign-in gives (`integrations.providers`)."""

    # As the vendor's page names it.
    name: str
    # What it starts with, which tells it from the vendor's other tokens.
    prefix: str


@dataclass(frozen=True, kw_only=True)
class OwnAppSteps:
    """How the user registers their own app with the vendor, for an Atlas with no client of
    Esoteria's (a Self-hosted Atlas): the vendor's page where the app is made, then the steps in
    plain words. The page the steps sit on gives the return address to register beside them and,
    where `lists_scopes`, the scopes Atlas asks for, which the vendor wants added by name; where
    the user pastes the app's `token` instead, it gives the app's manifest and takes the token."""

    console: str
    steps: tuple[str, ...]
    lists_scopes: bool = False
    # None where the user pastes the app's client ID and secret and Atlas signs in through it.
    token: PastedToken | None = None


@dataclass(frozen=True, kw_only=True)
class BuiltInApp:
    """Esoteria's desktop app with the vendor, whose client the official Mac download carries in
    its key file, so a downloaded Atlas connects with no app of the user's
    (docs/adr/2026-12-04-a-self-hosted-atlas-connects-google-and-microsoft-through-esoterias-built-in-app.md):
    the key file's names for its client, and the loopback host the vendor takes in a desktop app's
    return address, `http://<loopback>:<the engine's port>/`."""

    client_id: str
    # None for a public client, which has no secret and must send none (Microsoft's).
    client_secret: str | None
    loopback: Literal["127.0.0.1", "localhost"]


@dataclass(frozen=True, kw_only=True)
class NativeConnector:
    # Its provider's id, as the wire and the store name it.
    id: str
    # As the user knows the provider, in sentences ("Microsoft").
    name: str
    # None for a connector with no tile (Custom MCP, added by its server's address).
    tile: Tile | None
    connects_by: ConnectsBy
    # The key file's names for the client ID and secret of Esoteria's app with the provider, and
    # any more of Esoteria's its sign-in needs (Link's publishable key), in the order its app
    # takes them; None when it takes no client of Esoteria's (a key, Apollo, the finance MCP
    # servers, where each profile registers itself), so it is always set up.
    secrets: tuple[str, ...] | None = None
    # A money app: whether it is on before config.yaml's `finance.providers` says
    # 2026-10-12-finance-apps-through-mcp-where-reps-can-sign-in-themselves.md; allow-word: rep
    # None for any other connector, which is never switched.
    finance_switch: bool | None = None
    # Only an admin may connect it, so the user can send their admin an admin link.
    admin_invite: bool = False
    # How the user registers their own app with the vendor where Esoteria's client isn't set up;
    # None where Atlas offers no own app (the vendor takes no http return address, or the
    # connector needs more of Esoteria's than a client).
    own_app: OwnAppSteps | None = None
    # Esoteria's desktop app, used where Esoteria's client isn't set up and the user saved no own
    # app; None where the Mac download carries none.
    built_in: BuiltInApp | None = None

    @property
    def signs_in(self) -> bool:
        return self.connects_by != "key"

    @property
    def takes_a_key(self) -> bool:
        return self.connects_by != "sign_in"


def _yes_no(setting: str, label: str, help: str, *, yes: bool) -> AppSetting:
    """A Yes or No asked beside the key."""
    return AppSetting(
        id=setting,
        label=label,
        help=help,
        kind="choice",
        choices=(("yes", "Yes"), ("no", "No")),
        asked="with_key",
        default="yes" if yes else "no",
    )


_RESEARCH: tuple[NativeConnector, ...] = (
    NativeConnector(
        id="reddit",
        name="Reddit",
        connects_by="sign_in",
        secrets=("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET"),
        tile=Tile(
            shelf="research",
            line="Public discussions, once Reddit approves access",
            reads="approved public discussions; commercial access and retention review required",
            may_draft=None,
        ),
    ),
    NativeConnector(
        id="xquik",
        name="Xquik",
        connects_by="key",
        tile=Tile(
            shelf="research",
            line="Public posts on X, paid for with credits",
            reads="public X evidence through a third-party credit provider",
            may_draft=None,
            key_help=KeyHelp(
                words=(
                    "Copy an account API key from Xquik. Connect uses its free account "
                    "check. Public reads spend credits under configured bounds; "
                    "subscription fees are separate. No X account sign-in is needed. "
                    "Private/write actions and recurring monitors are unavailable."
                ),
                link="https://xquik.com/",
            ),
        ),
    ),
    NativeConnector(
        id="x_official",
        name="X official",
        connects_by="key",
        tile=Tile(
            shelf="research",
            line="Public posts and profiles on X",
            reads="public posts, users and timelines through the official API",
            may_draft=None,
            key_help=KeyHelp(
                words="Paste your developer app bearer token. Public reads use prepaid API "
                "credits and operator-configured finite resource allowances. A consumer X "
                "subscription does not pay API charges. No browser cookie or "
                "rep password is collected.",  # allow-word: rep
                link="https://developer.x.com/",
            ),
            settings=(
                _yes_no("recent", "Recent search", "Select only an entitled capability.", yes=True),
                _yes_no(
                    "archive", "Full archive", "Select only an entitled capability.", yes=False
                ),
            ),
        ),
    ),
    NativeConnector(
        id="youtube",
        name="YouTube Data API",
        connects_by="key",
        tile=Tile(
            shelf="research",
            line="Public channels, videos and comments",
            reads="public channels, videos, playlists and comments using project quota",
            may_draft=None,
            key_help=KeyHelp(
                words=(
                    "Enable YouTube Data API v3 on your Google project. Restrict the key "
                    "to that API and your Atlas server IP. This key consumes project "
                    "quota, not Gmail scopes. Enter the owning project ID; your operator "
                    "allocates quota. Shared projects need central admission. Extra "
                    "quota requires Google's audit; transcripts are a separate "
                    "connection."
                ),
                link="https://console.cloud.google.com/apis/library/youtube.googleapis.com",
            ),
            settings=(
                AppSetting(
                    id="project",
                    label="Google project ID",
                    help="Project that owns the key.",
                    kind="text",
                    asked="with_key",
                ),
            ),
        ),
    ),
    NativeConnector(
        id="scrapecreators",
        name="ScrapeCreators",
        connects_by="key",
        tile=Tile(
            shelf="research",
            line="Public TikTok, LinkedIn and YouTube posts",
            reads="selected public TikTok, LinkedIn and YouTube products within your allowance",
            may_draft=None,
            key_help=KeyHelp(
                words="Copy your key from the ScrapeCreators dashboard. Connect stores it "
                "unverified without spending credits. Requested reads spend credits; "
                "your server must have dated rates and an account assigned to this Profile.",
                link="https://app.scrapecreators.com/",
            ),
            settings=tuple(
                _yes_no(
                    product,
                    "Allow " + label,
                    "Only supported public reads are available.",
                    yes=product == "tiktok",
                )
                for product, label in (
                    ("tiktok", "TikTok"),
                    ("linkedin", "LinkedIn"),
                    ("youtube_transcripts", "YouTube transcripts"),
                )
            ),
        ),
    ),
)

_CRM: tuple[NativeConnector, ...] = (
    NativeConnector(
        id="hubspot",
        name="HubSpot",
        connects_by="sign_in",
        secrets=("ATLAS_HUBSPOT_CLIENT_ID", "ATLAS_HUBSPOT_CLIENT_SECRET"),
        # HubSpot takes http only for localhost (developers.hubspot.com, app configuration).
        own_app=OwnAppSteps(
            console="https://developers.hubspot.com/",
            steps=(
                "Sign in to a HubSpot developer account, which is free, and create an app.",
                "On its Auth page, add the return address below as a redirect URL.",
                "Add the scopes listed below as required, and the optional ones as optional.",
                "Copy the client ID and client secret from the Auth page into the fields below.",
                "When Atlas opens HubSpot, install the app as a Super Admin of your account.",
            ),
            lists_scopes=True,
        ),
        tile=Tile(
            shelf="crm",
            line="Contacts, companies, deals, activity",
            reads="your contacts, companies, deals and their activity",
            may_draft="Changes to your own records you ask for",
        ),
    ),
    NativeConnector(
        id="salesforce",
        name="Salesforce",
        connects_by="sign_in",
        secrets=("ATLAS_SALESFORCE_CLIENT_ID", "ATLAS_SALESFORCE_CLIENT_SECRET"),
        own_app=OwnAppSteps(
            console="https://login.salesforce.com/",
            steps=(
                "In Salesforce Setup, open External Client App Manager and press New External"
                " Client App.",
                "Turn on OAuth, paste the return address below as the callback URL, and add the"
                " scopes listed below.",
                "Copy the consumer key and consumer secret into the fields below.",
                "A new app can take a few minutes before Salesforce lets it sign in.",
            ),
            lists_scopes=True,
        ),
        tile=Tile(
            shelf="crm",
            line="Contacts, accounts, opportunities, activity",
            reads="your contacts, accounts, opportunities and their activity",
            may_draft="Changes to your own records you ask for",
        ),
    ),
    NativeConnector(
        id="pipedrive",
        name="Pipedrive",
        connects_by="sign_in",
        secrets=("ATLAS_PIPEDRIVE_CLIENT_ID", "ATLAS_PIPEDRIVE_CLIENT_SECRET"),
        tile=Tile(
            shelf="crm",
            line="Deals, people, organizations, activity",
            reads="your people, organizations, deals and their activity",
            may_draft="Changes to your own records you ask for",
        ),
    ),
)

_CLAY_FUNCTION = (
    "Build it once in Clay: open Functions, press New function and name it Atlas research. Give"
    " it three inputs, company_name, company_domain and question. Add an AI web research step"
    " (Claygent) that answers the question with Yes, No or Unclear, why, and the web address it"
    " found it at. Set its outputs to answer, why and source. Then open its Details, turn on API"
    " access and copy its id, which starts with t_."
)

_SALES: tuple[NativeConnector, ...] = (
    NativeConnector(
        id="apollo",
        name="Apollo",
        connects_by="sign_in",
        tile=Tile(
            shelf="find_people",
            line="Finds people and their work emails",
            reads="people and companies, your Apollo contacts and your credits",
            may_draft="Email lookups, which spend your credits",
        ),
    ),
    NativeConnector(
        id="clay",
        name="Clay",
        connects_by="key",
        tile=Tile(
            shelf="research",
            line="Enrichment waterfalls and AI research",
            reads="your research function's answers and your credit balance",
            may_draft="Research runs, which spend your credits",
            # Clay's menu path and page as its docs gave them on 2026-10-10.
            key_help=KeyHelp(
                words=(
                    "In Clay, open Settings, then Account, then API keys. Create a key and paste"
                    " it here. Research needs a paid Clay plan: Launch, Growth or Enterprise."
                ),
                link="https://app.clay.com/workspaces/~/settings/account?accountTab=api-keys-beta",
            ),
            settings=(
                # Clay's API runs a function the user built, never a free question.
                AppSetting(
                    id="function_id",
                    label="Your Atlas research function's id",
                    help=_CLAY_FUNCTION,
                    kind="text",
                    asked="with_key",
                ),
                # What a research run's cost card estimates from, until runs show what one spends.
                AppSetting(
                    id="credits_per_company",
                    label="Credits it costs per company",
                    help=(
                        "Shown next to the AI model in your function: 1 on Helium, 3 on Argon."
                        " Atlas estimates research with it before you approve."
                    ),
                    kind="number",
                    asked="with_key",
                    default="1",
                ),
            ),
        ),
    ),
    NativeConnector(
        id="instantly",
        name="Instantly",
        connects_by="key",
        tile=Tile(
            shelf="outreach",
            line="Your campaigns, their numbers and replies",
            reads="your campaigns, their numbers and the replies",
            may_draft="Campaigns, which launch only on your yes",
            key_help=KeyHelp(
                words=(
                    "In Instantly, open Settings, then Integrations, then API Keys. Press Create"
                    " API Key, give it all scopes, and paste it here."
                ),
                link="https://app.instantly.ai/app/settings/integrations",
            ),
            settings=(
                # The campaign spec decides from it whether Atlas logs Instantly's emails itself.
                AppSetting(
                    id="crm_recording",
                    label="Does something already record your Instantly emails in your CRM?",
                    help=(
                        "Such as OutboundSync, a Zapier zap or a Make scenario. Atlas won't log"
                        " the same emails twice."
                    ),
                    kind="choice",
                    choices=(("yes", "Yes"), ("no", "No"), ("not_sure", "Not sure")),
                    asked="after_key",
                ),
            ),
        ),
    ),
)

_FINANCE: tuple[NativeConnector, ...] = (
    NativeConnector(
        id="stripe",
        name="Stripe",
        connects_by="sign_in_or_key",
        # Esoteria's Stripe App; without it in the key file the user still pastes a restricted key.
        secrets=("ATLAS_STRIPE_CLIENT_ID", "ATLAS_STRIPE_SECRET_KEY"),
        finance_switch=False,
        admin_invite=True,
        tile=Tile(
            shelf="finance",
            line="Customers, invoices, payments, subscriptions",
            reads=(
                "your customers, invoices and whether they're paid, charges, refunds, disputes,"
                " subscriptions, payment links, products, prices and balance"
            ),
            may_draft=(
                "Customers and invoices made, finalized, sent or voided; payment links; refunds;"
                " subscriptions cancelled or moved to another price; each only on your yes"
            ),
            # Stripe's restricted keys for agents, as its docs gave them (catalogue.md).
            key_help=KeyHelp(
                words=(
                    "In Stripe, open Developers, then API keys, and press Create restricted key."
                    " Choose that an AI agent will use it, name it Atlas, and give it Read on"
                    " customers, invoices, charges, payment intents, subscriptions, payment"
                    " links, disputes, balance, products and prices, and Write on what Atlas may"
                    " change for you. Then paste it here."
                ),
                link="https://dashboard.stripe.com/apikeys",
            ),
        ),
    ),
    NativeConnector(
        id="link",
        name="Link",
        connects_by="sign_in",
        # Esoteria's Link client, with Esoteria's Stripe publishable key; the user's own wallet.
        secrets=("ATLAS_LINK_CLIENT_ID", "ATLAS_LINK_CLIENT_SECRET", "ATLAS_LINK_PUBLISHABLE_KEY"),
        finance_switch=False,
        tile=Tile(
            shelf="finance",
            line="Buys with your Link wallet, each on your Allow",
            reads="your saved cards and your agent spending limits",
            # Link's agent payments are for US and Canadian customers only (catalogue.md).
            may_draft=(
                "Purchases Atlas fills on its cloud computer, each only after you tap Allow in"
                " Link. Link pays only for customers in the US and Canada"
            ),
        ),
    ),
    NativeConnector(
        id="quickbooks",
        name="QuickBooks",
        connects_by="sign_in",
        secrets=("ATLAS_QUICKBOOKS_CLIENT_ID", "ATLAS_QUICKBOOKS_CLIENT_SECRET"),
        finance_switch=False,
        # Only a company admin can connect an app to QuickBooks Online (catalogue.md, [UNV]).
        admin_invite=True,
        tile=Tile(
            shelf="finance",
            line="Customers, invoices, payments and reports",
            reads="your company's customers, invoices, payments, items and reports",
            may_draft="Customers and invoices made, and invoices emailed; each only on your yes",
        ),
    ),
    NativeConnector(
        id="xero",
        name="Xero",
        connects_by="sign_in",
        secrets=("ATLAS_XERO_CLIENT_ID", "ATLAS_XERO_CLIENT_SECRET"),
        own_app=OwnAppSteps(
            console="https://developer.xero.com/app/manage",
            steps=(
                "In Xero's developer portal, under My Apps, press New app and choose Web app.",
                "Paste the return address below as the redirect URI and create the app.",
                "Under Configuration, press Generate a secret, then copy the client ID and the"
                " secret into the fields below.",
            ),
        ),
        # On since Esoteria's Xero app (2026-10-20; its free plan connects 5 organisations at
        # most); anyone with access to an organisation connects it, one at a time.
        finance_switch=True,
        tile=Tile(
            shelf="finance",
            line="Contacts, invoices, payments and reports",
            reads="your organisation's contacts, invoices, payments and reports",
            may_draft="Contacts and invoices made, and invoices emailed; each only on your yes",
        ),
    ),
    NativeConnector(
        id="ramp",
        name="Ramp",
        connects_by="sign_in",
        # Off until Ramp allowlists Atlas.
        finance_switch=False,
        tile=Tile(
            shelf="finance",
            line="Card spend, reimbursements and trips",
            reads=(
                "your card transactions and what each is missing, reimbursements, trips, cards"
                " and funds"
            ),
            may_draft=(
                "Memos, attendees, trips, no-receipt reasons and comments on your transactions;"
                " your reimbursements created, edited and submitted; your cards locked or"
                " unlocked; new trips; purchases Atlas fills on its cloud computer, paid with"
                " your Agent Card; each only on your yes"
            ),
        ),
    ),
    NativeConnector(
        id="brex",
        name="Brex",
        connects_by="sign_in",
        finance_switch=True,
        tile=Tile(
            shelf="finance",
            line="Card spend, receipts and trips",
            reads="your card expenses, cards, limits, trips and business accounts",
            may_draft="Memos, attendees and receipts on your expenses, each only on your yes",
        ),
    ),
    NativeConnector(
        id="mercury",
        name="Mercury",
        connects_by="sign_in",
        finance_switch=True,
        tile=Tile(
            shelf="finance",
            line="Bank accounts, balances and transactions, read-only",
            reads=(
                "your company's accounts, balances, transactions, cards, invoices and customers,"
                " as your Mercury role allows"
            ),
            may_draft=None,
        ),
    ),
    NativeConnector(
        id="expensify",
        name="Expensify",
        connects_by="sign_in",
        finance_switch=True,
        tile=Tile(
            shelf="finance",
            line="Expenses, reports and receipts, read-only",
            reads="your expenses, reports, reimbursements, receipts and trips",
            may_draft=None,
        ),
    ),
    NativeConnector(
        id="navan",
        name="Navan",
        connects_by="sign_in",
        finance_switch=True,
        tile=Tile(
            shelf="finance",
            line="Trips, travel and expenses, read-only",
            reads="your trips, travel and expenses, and spend by vendor or category",
            may_draft=None,
        ),
    ),
)

_WORK: tuple[NativeConnector, ...] = (
    NativeConnector(
        id="google",
        name="Google",
        connects_by="sign_in",
        secrets=("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET"),
        # Google's desktop clients have a secret that isn't confidential, and take the bare
        # loopback address (developers.google.com/identity/protocols/oauth2/native-app).
        built_in=BuiltInApp(
            client_id="GOOGLE_DESKTOP_CLIENT_ID",
            client_secret="GOOGLE_DESKTOP_CLIENT_SECRET",
            loopback="127.0.0.1",
        ),
        # A Web application client takes a localhost return address with its path
        # (developers.google.com/identity/protocols/oauth2/web-server); an External app left in
        # Testing ends each sign-in after 7 days (developers.google.com/identity/protocols/oauth2).
        own_app=OwnAppSteps(
            console="https://console.cloud.google.com/auth/clients",
            steps=(
                "In Google Cloud, create a project for Atlas, or pick one of yours.",
                "Under APIs and services, Library, enable the Gmail, Google Calendar, Google"
                " Drive, Google Docs, Google Sheets, Google Slides, People, Tasks, Google Meet"
                " REST, Google Chat and Google Forms APIs. The Chat API also asks for an app name"
                " on its Configuration tab.",
                "Under Google Auth Platform, Branding, give the app a name. Choose Internal if"
                " yours is a Google Workspace account; otherwise choose External, add yourself"
                " as a test user, then under Audience press Publish app, or Google ends your"
                " sign-in after 7 days.",
                "Under Data Access, add the scopes listed below.",
                "Under Clients, press Create client, choose Web application, and add the return"
                " address below under Authorized redirect URIs.",
                "Copy the client ID and secret Google shows into the fields below. Google shows"
                " the secret only once.",
            ),
            lists_scopes=True,
        ),
        tile=Tile(
            shelf="mail_and_calendar",
            line="Gmail, Calendar, Drive, Docs, Sheets, Contacts",
            reads="Gmail, Calendar, Drive, Contacts, Tasks, Meet, Chat and Forms",
            may_draft="Emails and invites",
        ),
    ),
    NativeConnector(
        id="microsoft",
        name="Microsoft",
        connects_by="sign_in",
        secrets=("MS_OAUTH_CLIENT_ID", "MS_OAUTH_CLIENT_SECRET"),
        # A public client, registered with `http://localhost` under Mobile and desktop; Microsoft
        # matches any port on localhost (learn.microsoft.com, Redirect URI restrictions).
        built_in=BuiltInApp(
            client_id="MS_DESKTOP_CLIENT_ID", client_secret=None, loopback="localhost"
        ),
        # Microsoft takes http only for localhost (learn.microsoft.com, Redirect URI restrictions).
        own_app=OwnAppSteps(
            console="https://entra.microsoft.com/",
            steps=(
                "Sign in to Microsoft Entra with your work account or a free Azure account, open"
                " App registrations and press New registration.",
                "Name it Atlas and, under Supported account types, choose accounts in any"
                " organizational directory and personal Microsoft accounts.",
                "Under Redirect URI, choose Web, paste the return address below, then press"
                " Register.",
                "Copy the Application (client) ID from Overview into the field below.",
                "Under Certificates and secrets, press New client secret and copy its Value into"
                " the field below.",
            ),
        ),
        tile=Tile(
            shelf="mail_and_calendar",
            name="Microsoft 365",
            line="Outlook, Calendar, OneDrive, Teams",
            reads="Outlook, Calendar, OneDrive, Contacts, To Do, OneNote and Teams",
            may_draft="Emails and invites",
        ),
    ),
    NativeConnector(
        id="slack",
        name="Slack",
        connects_by="sign_in",
        secrets=("SLACK_OAUTH_CLIENT_ID", "SLACK_OAUTH_CLIENT_SECRET"),
        # Slack's sign-in returns only to https (docs.slack.dev, Installing with OAuth), so the
        # user installs their own app and pastes its user token; with token rotation off, as its
        # manifest has it, the token never expires.
        own_app=OwnAppSteps(
            console="https://api.slack.com/apps",
            steps=(
                "On Slack's apps page, press Create New App, choose From a manifest, and pick your"
                " workspace.",
                "Choose JSON, replace Slack's example with the manifest below, then press Next and"
                " Create.",
                "Press Install to Workspace and allow what it asks.",
                "Under OAuth & Permissions, copy the User OAuth Token into the field below.",
            ),
            token=PastedToken(name="User OAuth Token", prefix="xoxp-"),
        ),
        tile=Tile(
            shelf="chat",
            line="Your channels and messages; sends what you ask",
            reads="the messages and channels you can see",
            may_draft="Messages",
        ),
    ),
    NativeConnector(
        id="figma",
        name="Figma",
        connects_by="sign_in",
        secrets=("FIGMA_OAUTH_CLIENT_ID", "FIGMA_OAUTH_CLIENT_SECRET"),
        # A private Figma app needs no review (developers.figma.com, OAuth apps).
        own_app=OwnAppSteps(
            console="https://www.figma.com/developers/apps",
            steps=(
                "In Figma's developer apps, create a new app in your team.",
                "Under OAuth credentials, add the return address below as a redirect URL.",
                "Under OAuth scopes, tick the scopes listed below.",
                "Copy the client ID and client secret into the fields below. Figma shows the"
                " secret only once.",
                "Publish the app as private to your team, which Figma doesn't review.",
            ),
            lists_scopes=True,
        ),
        tile=Tile(
            shelf="docs",
            line="Design files and frames; comments when you ask",
            reads="design files and selected frames when asked",
            may_draft="Comments and replies; native editing is unavailable",
        ),
    ),
    NativeConnector(
        id="notion",
        name="Notion",
        connects_by="sign_in",
        secrets=("NOTION_OAUTH_CLIENT_ID", "NOTION_OAUTH_CLIENT_SECRET"),
        # A public connection works unlisted, with no review (developers.notion.com,
        # Authorization); Notion takes http for localhost alone, never 127.0.0.1.
        own_app=OwnAppSteps(
            console="https://app.notion.com/developers/connections",
            steps=(
                "In Notion's developer page, press New connection and choose OAuth.",
                "Add the return address below as a redirect URI, and under Installable in choose"
                " Any workspace.",
                "Copy the client ID and client secret from its Configuration tab into the fields"
                " below.",
            ),
        ),
        tile=Tile(
            shelf="docs",
            line="Only the pages you share",
            reads="the pages you share with Atlas",
            may_draft="Pages and the words added to them",
        ),
    ),
    NativeConnector(
        id="linear",
        name="Linear",
        connects_by="sign_in",
        secrets=("LINEAR_OAUTH_CLIENT_ID", "LINEAR_OAUTH_CLIENT_SECRET"),
        own_app=OwnAppSteps(
            console="https://linear.app/settings/api/applications/new",
            steps=(
                "In Linear's settings, under API, create a new OAuth application named Atlas.",
                "Add the return address below as a callback URL and save it.",
                "Copy the client ID and client secret Linear shows into the fields below.",
            ),
        ),
        tile=Tile(
            shelf="code",
            line="Issues and projects; changes what you ask",
            reads="your issues and projects when asked",
            may_draft="Issues, projects and comments you ask for",
        ),
    ),
    NativeConnector(
        id="github",
        name="GitHub",
        connects_by="sign_in",
        secrets=("GITHUB_APP_CLIENT_ID", "GITHUB_APP_CLIENT_SECRET"),
        tile=Tile(
            shelf="code",
            line="Only the repositories you pick",
            reads="pull requests, issues, code and CI in the repositories you pick",
            may_draft="Issues and labels; pull requests and comments after you approve. Code"
            " changes go to coding jobs",
        ),
    ),
    # The user's own hosted MCP servers, each added by its address
    # (docs/adr/2026-10-21-users-add-hosted-mcp-servers-in-connectors.md): no tile of its own.
    NativeConnector(id="custom_mcp", name="Custom MCP", connects_by="sign_in", tile=None),
)

# Every native connector, in the Connectors page's order within each shelf.
NATIVE_CONNECTORS: tuple[NativeConnector, ...] = (*_RESEARCH, *_CRM, *_SALES, *_FINANCE, *_WORK)

# The Connectors page's shelves, in its order (the wire's `ConnectorShelf` names the same).
SHELVES: tuple[Shelf, ...] = (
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
)


def in_page_order[T](connectors: Iterable[T], shelf: Callable[[T], Shelf]) -> list[T]:
    """`connectors` in the Connectors page's order: shelf by shelf, each shelf's as given (Atlas's
    own first, then the apps table's). Every list of connectors the user sees follows it, the
    sign-ins Settings and onboarding offer among them (.scratch/small-decisions/spec.md)."""
    return sorted(connectors, key=lambda connector: SHELVES.index(shelf(connector)))


_BY_ID = {connector.id: connector for connector in NATIVE_CONNECTORS}


def native_connector(provider: str) -> NativeConnector | None:
    """The native connector `provider` names; None for an app of the apps table or any other."""
    return _BY_ID.get(provider)


def check_entries(connectors: Sequence[NativeConnector]) -> None:
    """Each id is one entry's. Raises ValueError naming the ids; run on the entries as the engine
    starts."""
    ids = [connector.id for connector in connectors]
    if len(ids) != len(set(ids)):
        raise ValueError(f"a native connector's id is repeated: {sorted(ids)}")


check_entries(NATIVE_CONNECTORS)
