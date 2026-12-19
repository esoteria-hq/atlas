"""What an entry of the apps table (`atlas.apps`) holds: the app's shelf, its route, how the user
connects it, its tile's words, its settings and its sheet. Data only; it imports nothing of
Atlas."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

# The shelves these apps sit on, each one of the Connectors page's (the wire's `ConnectorShelf`).
type AppShelf = Literal[
    "finance",
    "crm",
    "find_people",
    "research",
    "outreach",
    "automation",
    "mail_and_calendar",
    "docs",
    "projects",
    "code",
]
# How the user connects it: sign in, paste a key, or give their own address then sign in.
type HowItConnects = Literal["sign_in", "key", "address_then_sign_in"]
# What a setting takes, and when the Connectors page asks it (the wire's `SettingKind` and
# `SettingAsked`): beside the key, once the key is good, or before the sign-in starts.
type SettingKind = Literal["choice", "text", "number"]
type SettingAsked = Literal["with_key", "after_key", "before_sign_in"]


@dataclass(frozen=True)
class McpRoute:
    """The app's own MCP server: Atlas signs in there, or carries the user's key as its bearer
    (`connects_by="key"`: SignalHire's), and calls its tools."""

    # Its Streamable HTTP address; for an app at the user's own address, the path after it, or empty
    # where the user gives the server's whole address.
    address: str
    # The scopes asked at registration and sign-in; none asks for none, and the server grants
    # what it assigns.
    scopes: tuple[str, ...] = ()
    # The issuer its sign-in server's metadata names, where it isn't the one its MCP metadata names.
    issuer_named: str | None = None
    # Whether its sign-in gives a refresh token; without one the user reconnects when access ends.
    refreshes: bool = True
    # The key file's names for the client Esoteria registers, where the server registers none;
    # a 1-tuple names a public PKCE client with no secret (X's MCP server).
    client: tuple[str, str] | tuple[str] | None = None
    # What its consent page is asked beyond OAuth's own, where a sign-in needs more (Dropbox's
    # `token_access_type=offline`, without which it gives no refresh token).
    consent_asks: tuple[tuple[str, str], ...] = ()
    # Whether its revocation endpoint takes the access token as its bearer and no form (Dropbox's
    # RPC) rather than RFC 7009's form.
    revokes_by_bearer: bool = False
    # Headers every request to its server sends besides the bearer (GitHub's `X-MCP-Toolsets`).
    headers: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class EsoteriasApp:
    """Signing in to an app's API through the app Esoteria registers with the vendor (Copper's,
    registered by emailing its partners): the vendor's consent page and token endpoint, the scopes
    asked, and the key file's names for its client id and secret. Until the key file holds both,
    the app's tile is unavailable."""

    authorize_url: str
    token_url: str
    scopes: tuple[str, ...]
    secrets: tuple[str, str]
    authorities: Mapping[str, str] = field(default_factory=dict[str, str])
    scope_separator: str = " "
    consent_asks: tuple[tuple[str, str], ...] = ()
    revocation_path: str = ""


@dataclass(frozen=True)
class RegistersItself:
    """Signing in to an app's API at the vendor's own authorization server, where each profile
    registers itself as a public client with PKCE, as an MCP server's sign-in does (Tomba's)."""

    # The authorization server, whose metadata names its endpoints (RFC 8414).
    issuer: str
    scopes: tuple[str, ...]
    resource_by_default: bool = False


# How a call carries the user's token or key; `api_key` puts it in every request's address, which
# is never logged as it is.
type ApiAuth = Literal[
    "bearer",
    "authorization",
    "apikey",
    "x_api_key",
    "basic",
    "api_key",
    "zoho",
    "ssws",
    "dd_api_key",
    "pagerduty",
]


@dataclass(frozen=True)
class ApiRoute:
    """The app's API: Atlas calls its actions from a committed catalogue
    (`atlas/integrations/catalogues/<app id>.json`)."""

    base: str
    # The only hosts a call may go to.
    hosts: tuple[str, ...]
    # How the user signs in there; None for an app connected with a key.
    sign_in: EsoteriasApp | RegistersItself | None = None
    auth: ApiAuth = "bearer"
    # Headers every call sends besides its auth (Copper's `X-PW-Application`).
    headers: Mapping[str, str] = field(default_factory=dict[str, str])
    # Fields Atlas never passes on from any answer, wherever in it they are (Tomba's account read
    # holds the account's API secret).
    withheld: tuple[str, ...] = ()
    # For `basic`, the setting asked with the key that holds the user's login there.
    login: str | None = None
    # Headers of an answer Atlas passes on as its fields, by the field each becomes (Coresignal's
    # `x-credits-remaining` and the next page's cursor).
    answer_headers: Mapping[str, str] = field(default_factory=dict[str, str])
    region_bases: Mapping[str, str] = field(default_factory=dict[str, str])
    research_bounds: Mapping[str, int] = field(default_factory=dict[str, int])
    response_bytes: int = 0
    tenant_setting: str = ""
    idempotent_actions: tuple[str, ...] = ()
    idempotency_header: str | None = None
    basic_user: str = ""
    bound_parameters: Mapping[str, str] = field(default_factory=dict[str, str])
    bound_headers: Mapping[str, str] = field(default_factory=dict[str, str])
    bound_secret_headers: Mapping[str, str] = field(default_factory=dict[str, str])
    bound_body: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class KeyHelp:
    """Where the user finds the app's key, in the app's own words, and its page."""

    words: str
    link: str


@dataclass(frozen=True)
class KeyCheck:
    """The free read Atlas tests a key the user pastes with, before keeping it, and what its
    answer says of whose account the key is."""

    action: str
    arguments: Mapping[str, object] = field(default_factory=dict[str, object])
    # Dot paths into its answer whose values, joined, tell the app's accounts apart.
    account: tuple[str, ...] = ()
    # A dot path the app makes negative for a key it doesn't know (ZeroBounce's): it is refused.
    refused_when_negative: str | None = None
    matches_settings: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class AppSetting:
    """A question the app's drawer asks besides the key, or before the sign-in, kept as the
    connection's setting."""

    id: str
    label: str
    # What it is for or where to find it, said under it; None when it needs nothing.
    help: str | None
    kind: SettingKind
    asked: SettingAsked
    # What the drawer fills in first, and what a setting asked with the key takes when left out.
    default: str | None = None
    choices: tuple[tuple[str, str], ...] = ()
    identity: bool = False
    secret: bool = False


@dataclass(frozen=True)
class BalanceRead:
    """The free read that says the user's credits left: the action, and where its answer holds
    them (a dot path, read inside a `data` object when the answer is wrapped in one)."""

    action: str
    credits_left: str
    # Where the answer holds the credits used so far, which the credits left are less, for an
    # app whose answer gives its allowance and its use (Tomba's); None where it gives what's left.
    used: str | None = None


@dataclass(frozen=True)
class BalanceInAnswers:
    """For an app with no free read of the balance: where each of its answers holds the credits
    left (a dot path). A card shows what the answer of the last action the user approved said."""

    credits_left: str


@dataclass(frozen=True)
class AskedFor:
    """What each item an action runs on costs by what it asks the app to find, summed: the list
    in each item naming them, and the credits each costs (FullEnrich's `enrich_fields`: a work
    email 1, a personal email 3, a mobile 10)."""

    argument: str
    credits: Mapping[str, float]


@dataclass(frozen=True)
class CreditAction:
    """An action that spends the user's credits, as its cost card estimates it: `credits_per_item`
    for each `items_per_charge` of the items it runs on, a part counting whole."""

    action: str
    # The credits each item costs; None when the app publishes no figure (the card says so).
    credits_per_item: float | None
    # The argument holding the items it runs on: a list by its length, a whole number, or a dot
    # path.
    items: str | None = None
    # The app charges only when it finds something: the card says "up to".
    only_on_result: bool = False
    # How many items one charge of `credits_per_item` covers (Hunter's domain search: a credit
    # for each 1-10 emails).
    items_per_charge: int = 1
    # The arguments that, set, make each item cost more, and what it costs then.
    costlier_when: Mapping[str, float] = field(default_factory=dict[str, float])
    # What it costs in the app's words where no one figure says it; its estimate is then unknown.
    in_words: str | None = None
    # The read of the credits it spends, where they aren't those the app's balance read says
    # (Tomba's verifier spends verification credits, not search credits).
    balance: BalanceRead | None = None
    # Where each item costs what it asks for (`items` naming the list of them), what each thing
    # asked for costs; an item asking for none of them costs `credits_per_item`.
    asked_for: AskedFor | None = None
    # Targeted identities must be checked before spending; broad/company queries filter results.
    person_lookup: bool = True


@dataclass(frozen=True)
class Cap:
    """An argument of an action holding how many results it returns, kept at most `at_most`, and
    set to it when the call leaves it out, so a search can't run up more than that (TheirStack's
    `limit`: 25)."""

    action: str
    # Its name, or a dot path into an object argument (Icypeas's `pagination.size`).
    argument: str
    at_most: int


@dataclass(frozen=True)
class CampaignStatus:
    """The free read of a campaign (Smartlead's): its status, which says whether people added to
    it get its emails at once (they do unless it is in a status that sends nothing), and its name,
    which its launch card reads it by."""

    action: str
    # Its argument naming the campaign, which takes the campaign the launch's call names.
    campaign: str
    # Where its answer holds the status (a dot path).
    status: str
    # The statuses in which the campaign sends nothing (a draft, a paused or stopped one).
    quiet: tuple[str, ...]
    # Where its answer holds the campaign's name (a dot path); "" when it holds none.
    name: str = ""


@dataclass(frozen=True)
class LaunchAction:
    """An action that starts a campaign or sequence, or adds people to one that is sending, whose
    people get its emails at once: its launch card shows which and how many people."""

    action: str
    # The argument naming the campaign or sequence (its id there).
    campaign: str
    # The arguments holding the people it adds, counted together: a list by its length, words by
    # the addresses or ids in them; none when it adds nobody (a start sends to everyone in it).
    people: tuple[str, ...] = ()
    # What the app calls what it launches, as the card says it.
    called: str = "campaign"
    # For an action adding people, the read saying whether the campaign is sending (adding them to a
    # quiet one runs at once); None where every call launches.
    while_sending: CampaignStatus | None = None
    # The read that names the campaign the call names, for its card; None where none does.
    named_by: CampaignStatus | None = None


@dataclass(frozen=True)
class WhoSignedIn:
    """The read that says who the user is in the app (an MCP tool or an API action), and where its
    answer holds them, each a dot path, read inside a `data` object when the answer is wrapped."""

    action: str
    # The fields that together tell the app's accounts apart: the connection's account key.
    account: tuple[str, ...]
    # The user's email there: the address the connection is shown as.
    address: str
    # The fields joined to make the name the user goes by there.
    name: tuple[str, ...] = ()
    arguments: Mapping[str, object] = field(default_factory=dict[str, object])


@dataclass(frozen=True)
class App:
    """One app of the table."""

    # Its provider's id: the connection's, and the wire's.
    id: str
    name: str
    # Its tile's one line, what it is for: "Finds work emails, on your credits".
    what: str
    shelf: AppShelf
    route: McpRoute | ApiRoute
    connects_by: HowItConnects
    # What its tile says Atlas reads there, as a phrase, and what Atlas may change there; None
    # when it only reads.
    reads: str
    may_change: str | None
    # Who the user is there; None for an app with no such read, which keeps one connection.
    who_signed_in: WhoSignedIn | None
    key_help: KeyHelp | None = None
    # For an app the user connects with a key, the read that tests it.
    key_check: KeyCheck | None = None
    settings: tuple[AppSetting, ...] = ()
    # A money app: whether it is on before config.yaml's `finance.providers` says
    # (`config.FINANCE_SWITCHES`); None for any other app, which is never switched.
    finance_switch: bool | None = None
    # Why it is switched off (the vendor's terms); None while Atlas offers it. Switching it on
    # replaces this with a comment naming the vendor's written permission and its date.
    switched_off: str | None = None
    # Whether its terms ask that Atlas reach it on its own only when the user chose that (Canva's
    # Developer Terms §5.1); then only a saved routine naming the app reaches it unasked.
    reached_when_asked: bool = False
    # The changes it runs only in work the user asked for, each with the words a saved routine's
    # instruction asks for it in (GitHub's merge: `tools.app_connections.unasked`).
    asked_only: tuple[tuple[str, str], ...] = ()
    # Its sheet: the actions it never offers, its free reads (run at once in every kind of run), its
    # free changes (run at once when the user asked), those that spend credits or launch a campaign,
    # and its balance. An action whose name says it does what Atlas never does is never offered.
    never: tuple[str, ...] = ()
    # What a refused `never` action is told instead of doing it in the app, by action (GitHub's
    # file writes: a coding job's work).
    never_because: tuple[tuple[str, str], ...] = ()
    never_words: tuple[str, ...] = ()
    # The arguments Atlas never passes to any of its actions: a call giving one is refused.
    never_arguments: tuple[str, ...] = ()
    free: tuple[str, ...] = ()
    changes: tuple[str, ...] = ()
    # Whether an action its sheet doesn't list is never offered, rather than a change or a spend
    # (GitHub's: its server adds tools Atlas hasn't judged).
    only_listed: bool = False
    # Its changes other people see (GitHub's pull requests and comments): each waits on its exact
    # card, which the request's scope never runs without the user's click.
    seen_by_others: tuple[str, ...] = ()
    credits: tuple[CreditAction, ...] = ()
    launches: tuple[LaunchAction, ...] = ()
    balance: BalanceRead | BalanceInAnswers | None = None
    caps: tuple[Cap, ...] = ()
    # The argument saying the user agreed to spend (SignalHire's `spend_credits_confirmed`): set
    # true only on the call a cost card's Approve runs; None for an app that asks none.
    confirms_spending: str | None = None
