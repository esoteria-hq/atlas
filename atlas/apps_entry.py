"""What an entry of the apps table (`atlas.apps`) holds: the app's shelf, its route (its MCP server,
at an address of its own or at the rep's, or its API, with how the rep signs in there and how a
call carries the rep's token or key), how the rep connects it, its tile's words, its key help,
the read that tests a key the rep pastes, and its settings, whether it is switched off, who is
signed in there, and its sheet: the actions it never offers, its free reads and changes, those
that spend credits or launch a campaign, its balance read, the caps that hold a search's results
down, and the argument that confirms a spend. Data only; it imports nothing of Atlas."""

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
# How the rep connects it: signing in on the app's page, a key they paste, or the address of their
# own account or instance (n8n, ActiveCampaign) and then signing in there.
type HowItConnects = Literal["sign_in", "key", "address_then_sign_in"]
# What a setting takes, and when the Connectors page asks it (the wire's `SettingKind` and
# `SettingAsked`): beside the key, once the key is good, or before the sign-in starts.
type SettingKind = Literal["choice", "text", "number"]
type SettingAsked = Literal["with_key", "after_key", "before_sign_in"]


@dataclass(frozen=True)
class McpRoute:
    """The app's own MCP server: Atlas signs in there, or carries the rep's key as its bearer
    (`connects_by="key"`: SignalHire's), and calls its tools."""

    # Its Streamable HTTP address. For an app at the rep's own address (`address_then_sign_in`),
    # the path its server is at after the address the rep gives (n8n's `/mcp-server/http`), or
    # empty where the rep gives the server's whole address (ActiveCampaign's).
    address: str
    # The scopes asked at registration and sign-in; none asks for none, and the server grants
    # what it assigns.
    scopes: tuple[str, ...] = ()
    # The issuer its sign-in server's metadata names, where that isn't the server its MCP
    # server's metadata names (Prospeo's names mcp.prospeo.io, whose metadata says
    # prod.prospeo.io); None where they agree, as RFC 8414 asks.
    issuer_named: str | None = None
    # Whether its sign-in gives a refresh token. Where it gives none, a sign-in lasts until its
    # access runs out or is refused (Anymail Finder's: twelve months), then the rep reconnects.
    refreshes: bool = True
    # The key file's names for the id and secret of the client Esoteria registers with the vendor,
    # where its server registers no clients and reads no descriptions (Asana's); until the key
    # file holds both, the app's tile is unavailable. None where each profile registers itself.
    client: tuple[str, str] | None = None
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


# How a call to an app's API carries the rep's token or key: `bearer`, as `Authorization: Bearer
# <token>`; `authorization`, the key as the whole `Authorization` header (Icypeas's); `apikey`, as
# an `apikey` header (Coresignal's); `basic`, as HTTP Basic auth, the rep's login there its user
# name and the key its password (Nutshell's); `api_key`, as the `api_key` query parameter
# (Smartlead's), so every request's address holds it and is never logged as it is.
type ApiAuth = Literal["bearer", "authorization", "apikey", "basic", "api_key", "zoho"]


@dataclass(frozen=True)
class ApiRoute:
    """The app's API: Atlas calls its actions from a committed catalogue
    (`atlas/integrations/catalogues/<app id>.json`)."""

    base: str
    # The only hosts a call may go to.
    hosts: tuple[str, ...]
    # How the rep signs in there; None for an app the rep connects with a key.
    sign_in: EsoteriasApp | RegistersItself | None = None
    auth: ApiAuth = "bearer"
    # Headers every call sends besides its auth (Copper's `X-PW-Application`).
    headers: Mapping[str, str] = field(default_factory=dict[str, str])
    # Fields Atlas never passes on from any answer, wherever in it they are (Tomba's account read
    # holds the account's API secret).
    withheld: tuple[str, ...] = ()
    # For `basic`, the setting asked with the key that holds the rep's login there (Nutshell's
    # `email`): it travels with the key on every call, and the connection is shown as it.
    login: str | None = None
    # Headers of an answer Atlas passes on as its fields, by the field each becomes (Coresignal's
    # `x-credits-remaining` and the next page's cursor).
    answer_headers: Mapping[str, str] = field(default_factory=dict[str, str])
    region_bases: Mapping[str, str] = field(default_factory=dict[str, str])
    research_bounds: Mapping[str, int] = field(default_factory=dict[str, int])
    response_bytes: int = 0
    tenant_setting: str = ""
    idempotent_actions: tuple[str, ...] = ()
    basic_user: str = ""
    bound_parameters: Mapping[str, str] = field(default_factory=dict[str, str])
    bound_headers: Mapping[str, str] = field(default_factory=dict[str, str])
    bound_body: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class KeyHelp:
    """Where the rep finds the app's key, in the app's own words, and its page."""

    words: str
    link: str


@dataclass(frozen=True)
class KeyCheck:
    """The free read Atlas tests a key the rep pastes with, as the rep, before keeping it, and
    what its answer says of whose account the key is."""

    action: str
    arguments: Mapping[str, object] = field(default_factory=dict[str, object])
    # Dot paths into its answer whose values, joined, tell the app's accounts apart (Nutshell's
    # instance); none where it doesn't say, so the app keeps one connection for each login (one in
    # all, for an app that asks none) that a new key replaces.
    account: tuple[str, ...] = ()
    # A dot path into its answer that the app makes negative for a key it doesn't know, answering
    # it as though it took it (ZeroBounce's credits read: `{"Credits": -1}`); such a key is
    # refused.
    refused_when_negative: str | None = None
    matches_settings: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class AppSetting:
    """A question the app's drawer asks besides the key, or before the sign-in (the rep's own
    address, for an app at it), kept as the connection's setting."""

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
    """The free read that says the rep's credits left: the action, and where its answer holds
    them (a dot path, read inside a `data` object when the answer is wrapped in one)."""

    action: str
    credits_left: str
    # Where the answer holds the credits used so far, which the credits left are less, for an
    # app whose answer gives its allowance and its use (Tomba's); None where it gives what's left.
    used: str | None = None


@dataclass(frozen=True)
class BalanceInAnswers:
    """For an app with no free read of the balance: where each of its answers holds the credits
    left (a dot path; Coresignal's `credits_remaining`, its answer header). A card shows what the
    answer of the last action the rep approved there said, as of then."""

    credits_left: str


@dataclass(frozen=True)
class AskedFor:
    """What each item an action runs on costs by what it asks the app to find, summed: the list
    in each item naming them, and the credits each costs (FullEnrich's `enrich_fields`: a work
    email 1, a personal email 3, a mobile 10)."""

    # The list's name in each item.
    argument: str
    credits: Mapping[str, float]


@dataclass(frozen=True)
class CreditAction:
    """An action that spends the rep's credits, as its cost card estimates it: `credits_per_item`
    for each `items_per_charge` of the items it runs on, a part counting whole."""

    action: str
    # The credits each item costs; None when the app publishes no figure (the card says so).
    credits_per_item: float | None
    # The argument holding the items it runs on, whose count the estimate multiplies: a list,
    # counted by its length, or a whole number of them (a search's most results); a dot path
    # into an object argument (Icypeas's `pagination.size`); None when it runs on one, as it does
    # when the call leaves the argument out.
    items: str | None = None
    # The app charges only when it finds something: the card says "up to".
    only_on_result: bool = False
    # How many items one charge of `credits_per_item` covers (Hunter's domain search: a credit
    # for each 1-10 emails).
    items_per_charge: int = 1
    # The arguments that, set (true, or a list or object with something in it), make each item
    # cost more, and what it costs then (Prospeo's `enrich_mobile`: a mobile 10 credits rather
    # than an email's 1); a dot path into an object argument (Explorium's
    # `filters.business_intent_topics`).
    costlier_when: Mapping[str, float] = field(default_factory=dict[str, float])
    # What it costs in the app's words where no one figure says it (TheirStack's webhook, which
    # charges for each record it sends, every day it runs): said in search and on its cost card,
    # whose estimate is then unknown.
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
    # For an action adding people, the read saying whether the campaign is sending: while it
    # sends nothing, adding them is a change the rep asked for, run at once; None where every
    # call launches.
    while_sending: CampaignStatus | None = None
    # The read that names the campaign the call names, for its card; None where none does.
    named_by: CampaignStatus | None = None


@dataclass(frozen=True)
class WhoSignedIn:
    """The read that says who the rep is in the app (an MCP tool or an API action), and where its
    answer holds them, each a dot path into the answer, read inside a `data` object when the
    answer is wrapped in one."""

    action: str
    # The fields that together tell the app's accounts apart: the connection's account key.
    account: tuple[str, ...]
    # The rep's email there: the address the connection is shown as.
    address: str
    # The fields joined to make the name the rep goes by there.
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
    # Who the rep is there; None for an app with no such read, which keeps one connection that
    # signing in again replaces.
    who_signed_in: WhoSignedIn | None
    key_help: KeyHelp | None = None
    # For an app the rep connects with a key, the read that tests it.
    key_check: KeyCheck | None = None
    settings: tuple[AppSetting, ...] = ()
    # A money app: whether it is on before config.yaml's `finance.providers` says
    # (`config.FINANCE_SWITCHES`); None for any other app, which is never switched.
    finance_switch: bool | None = None
    # Why it is switched off (the vendor's terms); None while Atlas offers it. Switching it on
    # replaces this with a comment naming the vendor's written permission and its date.
    switched_off: str | None = None
    # Whether its terms ask that Atlas reach it on its own only when the user chose that (Canva's
    # Developer Terms §5.1: scheduled or background retrieval opt-in, never on by default): then
    # beyond work the user asked for (or Atlas finishing it), only a run of a saved routine whose
    # instruction names the app reaches it, never a round, a Wake-up or a built-in brief
    # (`tools.app_connections.may_reach`).
    reached_when_asked: bool = False
    # The changes it runs only in work the user asked for, each with the words (a pattern) a
    # saved routine's instruction asks for it in, counted only as an instruction (where one
    # starts, never after "never" or as a state: `tools.app_connections.instructed`): beyond the
    # user's request (or Atlas finishing it), only such a routine's run, never a Round, a Wake-up
    # or Atlas's own follow-up (GitHub's merge: `tools.app_connections.unasked`).
    asked_only: tuple[tuple[str, str], ...] = ()
    # Its sheet: the actions it never offers, its free reads (they only read and cost nothing,
    # so they run at once in every kind of run, Compose too), its free changes (they change
    # something there and cost nothing, so they run at once when the rep asked for them, never in
    # Compose), those that spend credits or launch a campaign, and its balance. On Find people
    # and Research an action the sheet doesn't list spends credits; elsewhere it is a change. An
    # action whose name says it does what Atlas never does (deleting, keys, billing:
    # `atlas.tools.app_rules`) is never offered unless it is listed here as something else, nor
    # is one whose name holds a word of its `never_words` (what this app never offers, whatever a
    # tool doing it is called: Lusha's webhooks). Its caps hold a search's results down.
    never: tuple[str, ...] = ()
    # What a refused `never` action is told instead of doing it in the app, by action (GitHub's
    # file writes: a coding job's work).
    never_because: tuple[tuple[str, str], ...] = ()
    never_words: tuple[str, ...] = ()
    # The arguments Atlas never passes to any of its actions (Gamma's `sharingOptions`, which
    # emails a deck to whoever it names): left out of every input schema Atlas offers, and a call
    # giving one is refused with nothing sent.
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
    # The argument its actions that spend credits take saying the rep agreed to spend
    # (SignalHire's `spend_credits_confirmed`): never passed on from a call Atlas makes, and set
    # true only on the call a cost card's Approve runs; None for an app that asks none.
    confirms_spending: str | None = None
