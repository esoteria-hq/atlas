"""What a tool declares where it registers (`register`): its `Declaration`, kept by its name, and
the readers' lookups of it, `declared_now` by the name a tool has now and `declaration` by an old
name too (`atlas.tool_names`)."""

import inspect
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import FrameType
from typing import Any, Literal, cast, get_args

from atlas import browser_state, connector_action_words
from atlas.browser_state import OnTheScreen
from atlas.connector_action_words import Drafts, Row
from atlas.tool_names import current_name
from atlas.tools.account_actions import AccountTarget
from atlas.tools.action_cards import Declared
from atlas.tools.arguments import text
from atlas.tools.services import Device
from atlas.tools.status_line import StatusKind, kind_of_namespace
from atlas.tools.step_verbs import Verb
from atlas.tools.tool_context import ToolContext

type JsonObject = dict[str, Any]
type CheckFn = Callable[[], bool]

type Handler = Callable[[JsonObject, ToolContext], str | Awaitable[str]]


@dataclass(frozen=True)
class Account:
    """A tool works through one of the user's connections that does `kind` of work ("mail"); with
    `provider`, only that provider's (`RunGoogleMethod` reaches the user's Google accounts
    alone)."""

    kind: str | None
    provider: str | None = None


@dataclass(frozen=True)
class OnTheMac:
    """A tool asks a Mac on the device line that has `connector` switched on ("apple_notes"); with
    `macs_only`, a Mac app's Device alone, never the engine's own, which reads files but opens or
    changes none."""

    connector: str
    macs_only: bool = False

    def serving[D: Device](self, on_the_line: Sequence[D]) -> list[D]:
        """The Devices among `on_the_line` (with the connector on) that can answer the tool."""
        return [d for d in on_the_line if not self.macs_only or d.platform == "macos"]

    def reaches(self, on_the_line: Sequence[Device]) -> bool:
        """Whether a Device among `on_the_line` (with the connector on) can answer the tool."""
        return bool(self.serving(on_the_line))


type Needs = Account | OnTheMac

# The group GetDynamicTools lists a tool in: Atlas's own, one per app, public research and the data
# partner; `computer` holds what any of the user's computers serves (Files, Commands, Apps,
# ListMachines), `mac` what only a Mac does. A connected MCP connector is a namespace of its own, by
# its connection id (`atlas.tools.discovery`).
type Namespace = Literal[
    "atlas",
    "google",
    "microsoft",
    "slack",
    "notion",
    "linear",
    "figma",
    "github",
    "instantly",
    "finance",
    "calendar",
    "computer",
    "mac",
    "email",
    "apps",
    "cloud-computer",
    "research",
    "atlas-data",
]
NAMESPACES: frozenset[str] = frozenset(get_args(Namespace.__value__))


type Words = tuple[Verb, str]
type WordsFor = Callable[[JsonObject], Words | None]


@dataclass(frozen=True)
class Step:
    """A tool's step words: `words` for any call of it, `about` for a call whose arguments say
    more (who an email goes to), `atlas_mailboxes` for its step in a campaign Atlas runs from
    Atlas mailboxes (`store.stackless_campaigns.atlas_run`), which never names their supplier."""

    words: Words
    about: WordsFor | None = None
    atlas_mailboxes: Words | None = None


type ByArguments = bool | Callable[[JsonObject], bool]


type NamesOpenItems = Callable[[JsonObject, JsonObject | None], Sequence[str]]


def cites_an_open_item(args: JsonObject, result: JsonObject | None) -> list[str]:
    """The Open item a call cites in `open_item` (a card's, a question's), before it runs."""
    return [str(args["open_item"])] if result is None and args.get("open_item") else []


type ActsInThread = Callable[[JsonObject, object], str | None]


def replies_in(args: JsonObject, found: object) -> str | None:
    """The email thread a reply goes in, by its `thread_id`."""
    return text(args, "thread_id")


def holds(rule: ByArguments, args: JsonObject) -> bool:
    """Whether `rule` is true of a call with `args`."""
    return rule(args) if callable(rule) else rule


@dataclass(frozen=True)
class AsItRuns:
    """Auto Review checks each call of the tool right before it runs, its own run changing
    something (`auto_review_gate.as_it_runs`)."""

    effect: str
    """What the reviewer is told a call of the tool does."""

    only_looks: Callable[[JsonObject], bool] | None = None
    """Which calls, by their arguments, change nothing, and so Auto Review leaves alone
    (`auto_review_calls.only_looks`)."""

    could_carry_out: Callable[[JsonObject, ToolContext], bool] | None = None
    """For a lookup that changes nothing: which calls, by their arguments and what the run has
    read, could carry it out to someone (a web address no search found and the user didn't
    write, `web_addresses`); Auto Review checks only those. None: every call it doesn't leave
    alone as `only_looks`."""


@dataclass(frozen=True)
class Effects:
    """The gates a call of a tool goes through, declared where it registers. The default is a tool
    that only reads: it goes through none of them."""

    scope_checked: bool = False
    """Checked against the user's scope before it acts (`action_decision.scope.within_scope`),
    unless the call is Atlas's own private work or runs on one of the user's computers."""

    review: Literal["card", "mixed"] | None = None
    """"card": a write the user reviews on a `tool.action` card, which says how it reads there
    (`register(card=...)`); "mixed": its effect depends on what it does, so a call waits on its
    card only once it must be reviewed."""

    tells_people: bool = False
    """A write other people see with no draft step: it goes once Auto Review lets it
    (`action_decision.sends`), never as an ordinary edit (`action_decision.edits.ordinary`)."""

    makes_card: bool = False
    """Makes a card the user decides, and so takes the card's `heading`; each app's generic
    caller is one, its card being the action it runs."""

    deletes_for_good: ByArguments = False
    """Deletes for good what other people saw, or what the user keeps with Atlas (a Rolodex
    page), every call or, as a function of its arguments, some: such a call waits on its card
    (`held_for_review`), which stays whatever the user's permission level, rules or Auto Review
    say (`floor`). Read through `deletes`."""

    held_in_atlas_own_work: ByArguments = False
    """Changes for good only what the user keeps with Atlas (a Rolodex forget of lines), every
    call or, as a function of its arguments, some: it goes at once when the user asked for it, and
    waits on its card in work Atlas started itself (`Run.atlas_own`), as an edit does
    (`action_decision.edits.waits`)."""

    access_change: bool = False
    """Changes who has access to something of the user's: its card stays whatever the user's
    permission level, rules or Auto Review say (`floor`)."""

    always_asks: bool = False
    """Every call proposes a card the floor keeps whatever the user's permission level (a purchase,
    a change in a money app), so its row on the Connectors page offers On and Off and no level
    (`tests/tools/test_floor.py`)."""

    emails_a_list: bool = False
    """Puts a list of people into a paused campaign that will email them all: its card stays
    whatever the user's permission level, rules or Auto Review say, and its risk line says
    nothing is sent until the campaign's Launch card (`floor.kept_effect`)."""

    users_computer_input: bool = False
    """An input in an app on the user's own computer (`mac_apps`): it changes something there."""

    may_run_on_users_computer: bool = False
    """Runs on the cloud computer, or on one of the user's computers when the call names its
    `machineId` (from ListMachines), as Shell and Read do."""

    private_work: Callable[[JsonObject], bool] | None = None
    """Which calls, by their arguments, are only Atlas's own private work, which proceeds
    directly and skips the scope check (docs/adr/2026-10-15-requests-authorize-ordinary-work.md)."""

    only_reads: Callable[[JsonObject], bool] | None = None
    """For a tool not scope checked as a whole: which calls, by their arguments, only read; every
    other call of it is scope checked, and only keeps Atlas's own records."""

    requested_action: str | None = None
    """The requested action's own description, which the model is offered instead of the
    schema's."""

    auto_review: AsItRuns | Literal["when its card runs"] | None = None
    """When Auto Review checks a call, which then takes the retry fields
    (`auto_review_calls.RETRY_FIELDS`): right before it runs (`AsItRuns`), or "when its card
    runs", for a write Atlas carries out at once through a card
    (`action_decision.when_a_card_is_made`), the same card waiting for the user never being
    checked. None: never."""

    acts: ByArguments = False
    """A working call carries out something the user asked for: sends, saves, books, changes,
    makes, publishes or remembers something (`acts.acts`), so a Compose answer after one says what
    happened instead of being words for Tab. Not the lookups (the browser's and computer's clicks,
    the terminal, searches) nor the provider APIs' generic calls, which read as often."""

    made_or_sent: bool = False
    """Of the calls that act, one is itself something made or sent for the user with no card to
    carry it (a document, canvas or image made, a file published, a campaign's message or step, a
    prospect list), so it keeps a promise the user asked Atlas to keep (`api/promise_states`).
    Atlas's own keeping (memory, the Rolodex, skills, routines, the Vault) and preparation (a
    draft, a file in its workspace, a copy) never do."""

    open_items: NamesOpenItems | None = None
    """The Open items a call names (one it reads, cites, writes, or whose card it joins or
    withdraws): dispatch holds them for Atlas's own work, which waits while other work is at work
    on one, before the call or, for those its result gave back, instead of that result
    (`store.open_item_runs.touch`, docs/adr/2026-11-15-one-run-per-open-item.md)."""

    in_thread: ActsInThread | None = None
    """The thread a call acts in (a reply drafted, sent or saved there): dispatch holds it for
    Atlas's own work, which waits while other work is at work on that thread, once the call is
    bound to its account and before it runs (`store.open_item_runs.touch`). Reading a thread
    holds nothing: research reads many."""

    def deletes(self, args: JsonObject) -> bool:
        """Whether the call with `args` deletes for good (`deletes_for_good`)."""
        return holds(self.deletes_for_good, args)


type WaitsOn = Literal["answer", "sign-in"]


@dataclass(frozen=True)
class InARun:
    """How the run a call is in counts it, declared where its tool registers. The default is a call
    that only reads for the loop guards and brings back something the words after it may report."""

    progress: ByArguments = False
    """Beyond a call that acts, a working call changes something, and so is progress for the
    failures before it (Hermes's MUTATING_TOOL_NAMES and PROGRESS_RESET_TOOL_NAMES)."""

    honest_waiting: bool = False
    """A call is honest waiting (on Subagents, a recording, a sign-in or question for the user, a
    background command), which the loop guards never count (`loop_guards.exempt`)."""

    failure_tolerant: bool = False
    """Its failures are normal work output, so failing with different arguments is diagnosis,
    never set aside (Hermes's FAILURE_TOLERANT_TOOL_NAMES)."""

    speaks: bool = False
    """A call is Atlas talking to the user, a send or a reaction (`speaking`)."""

    keeps_records: ByArguments = False
    """A call only keeps Atlas's own records, whose results it never tells the user (the Status
    line, its to-do list, its Open items, a follow-up routine of its own), so the words a run
    ends on are about that bookkeeping (`speaking`)."""


@dataclass(frozen=True)
class FinishedCall:
    """A call that ran, as its tool's `ends_run` reads it to say whether the run ends there."""

    args: dict[str, Any]
    result: dict[str, Any]
    ok: bool


type EndsRun = bool | Callable[[FinishedCall], bool]


ONLY_READS = Effects()
COUNTED_AS_A_REPORT = InARun()
type WaitsOnFor = WaitsOn | Callable[[JsonObject], WaitsOn | None]
type StatusFor = StatusKind | Callable[[JsonObject], StatusKind]


class Undeclared(Enum):
    """An argument of `register` a tool left out, where None is a declaration of its own."""

    ROW = "undeclared"
    NEEDS = "needs undeclared"


@dataclass(frozen=True)
class ToolPresentation:
    """How a tool appears in step lines, status lines, and on the cloud computer screen."""

    step: Step
    status: StatusFor | None = None
    screen: OnTheScreen | None = None


@dataclass(frozen=True)
class ToolConnector:
    """Which account or Mac connector a tool needs, its Connectors row, drafts, and targeting."""

    needs: Needs | None | Literal[Undeclared.NEEDS] = Undeclared.NEEDS
    row: Row | None = None
    drafts: Drafts | None = None
    target: AccountTarget | None = None


@dataclass(frozen=True)
class ToolExposure:
    """How a tool is exposed across namespaces, toolsets, delegated work, and content sources."""

    namespace: Namespace
    in_toolset: Callable[[str], JsonObject] | None = None
    for_others: JsonObject | None = None
    hands_on: tuple[str, ...] = ()
    # Whether its results hold words others wrote; None leaves it to its namespace (`from_others`).
    from_others: bool | None = None


@dataclass(frozen=True)
class ToolLifecycle:
    """How a tool ends a run, what it waits on, and how the enclosing run counts its calls."""

    ends_run: EndsRun = False
    waits_on: WaitsOnFor | None = None
    in_a_run: InARun = COUNTED_AS_A_REPORT


@dataclass(frozen=True)
class ToolGovernance:
    """Safety gates, review card, execution device, cost, and file-publishing declarations."""

    effects: Effects = ONLY_READS
    card: Declared | None = None
    device: Literal["cloud computer"] | None = None
    spends_credits: bool = False
    makes_file: bool = False


@dataclass(frozen=True)
class Declaration:
    """Everything a tool declares where it registers (`register`); readers ask `declaration`."""

    schema: JsonObject
    handler: Handler
    check_fn: CheckFn | None
    presentation: ToolPresentation
    connector: ToolConnector
    exposure: ToolExposure
    lifecycle: ToolLifecycle
    governance: ToolGovernance


# The sends on a card of their own that declare no `drafts`, as no Drafts off may skip their card.
_SENDS_NO_DRAFTS_SKIP = frozenset(
    {
        # Its Launch card emails a whole campaign, which the floor keeps (`floor.kept_effect`).
        "LaunchInstantlyCampaign",
    }
)

# The argument names that are always a file handed on: a tool taking one declares it `hands_on`.
_ATTACHMENT_SLOTS = ("attachments", "file_attachments")


class DeclarationRefused(ValueError):
    """`register` refusing a tool: facts it declares that disagree, or a name already taken."""


_TOOLS: dict[str, Declaration] = {}
_REGISTERED_IN: dict[str, str] = {}
_REPOSITORY = Path(__file__).resolve().parents[2]


def _keep(name: str, declared: Declaration, registering: FrameType | None) -> None:
    caller = registering.f_back if registering else None
    path = Path(caller.f_code.co_filename).resolve() if caller else Path("?")
    here = (
        path.relative_to(_REPOSITORY).as_posix() if path.is_relative_to(_REPOSITORY) else str(path)
    )
    if (first := _REGISTERED_IN.get(name)) == here:
        raise DeclarationRefused(
            f"{here} registers the name {name!r} again. A test that registers a tool again"
            " unregisters it first (`registry.unregister`); a tool module registers each name once."
        )
    if first is not None:
        raise DeclarationRefused(
            f"Two tools register the name {name!r}: {first} and {here}. A tool's name is how the"
            " model calls it and how toolsets list it: rename one of them."
        )
    _TOOLS[name] = declared
    _REGISTERED_IN[name] = here


def register(
    name: str,
    schema: JsonObject,
    handler: Handler,
    check_fn: CheckFn | None = None,
    *,
    ends_run: EndsRun = False,
    waits_on: WaitsOnFor | None = None,
    needs: Needs | None | Literal[Undeclared.NEEDS] = Undeclared.NEEDS,
    card: Declared | None = None,
    device: Literal["cloud computer"] | None = None,
    in_toolset: Callable[[str], JsonObject] | None = None,
    spends_credits: bool = False,
    makes_file: bool = False,
    namespace: Namespace,
    step: Words | Step,
    status: StatusFor | None = None,
    effects: Effects = ONLY_READS,
    in_a_run: InARun = COUNTED_AS_A_REPORT,
    row: Row | None | Literal[Undeclared.ROW] = Undeclared.ROW,
    drafts: Drafts | None = None,
    screen: OnTheScreen | None = None,
    target: AccountTarget | None = None,
    for_others: JsonObject | None = None,
    hands_on: tuple[str, ...] = (),
    from_others: bool | None = None,
) -> None:
    """Make a tool callable. `schema` has its description and JSON-schema parameters;
    `in_toolset` gives the schema a toolset offers instead, for a tool that differs by toolset;
    `for_others` the one work the user's own words didn't start is offered, for a tool that
    always refuses that work some of what it does.
    `namespace` is the group GetDynamicTools lists it in and CallDynamicTool names it by.
    `check_fn` answers "is this configured?"; a tool whose check fails is left out of every
    toolset. A handler returns a JSON string, and a JSON object with "error" when it failed.
    `ends_run` says whether a call ends the run: True for every call of it that works
    (`AskUserQuestion`: the user answers next), or read from the call and its result.
    `waits_on` is what the task then waits on, for a tool whose call ends the run on the user:
    their answer or a sign-in (`WaitsOn`), or a function of the call's arguments.
    `needs` is the connection or Mac it can't work without, None when it needs neither:
    discovery checks it, and the handler still refuses for itself when nothing serves it. Left
    out, unlike None, it says nothing, which a tool reaching an account or a Mac may not do.
    `card` is how a write the user reviews reads on its `tool.action` card (`action_cards`).
    `device` identifies a tool that always executes on the cloud computer, for scope checks.
    `spends_credits` marks a tool a call of which can cost money or credits (a paid research read,
    Atlas's own paid lookups, a Clay or Apollo spend, Tavily's web reads), `makes_file` one that
    publishes a file; both are checked against the code (`tests/tools/test_tool_costs.py`).
    `step` is what the step line says of a call (`Step`; its words alone for most tools).
    `status` is the kind of work its steps are on the Status line, for a tool whose kind isn't
    its namespace's (`status_line.kind_of_namespace`): a web search, a read, Atlas speaking;
    or a function of a call's arguments, for a tool whose kind depends on them (a `Task` to a
    helper on the cloud computer).
    `effects` are the gates a call goes through (`Effects`); a tool that declares none only reads. A
    write reviewed on a card must say how its card reads (`card`). `in_a_run` is how the run a call
    is in counts it (`InARun`): progress or honest waiting for the loop guards, Atlas speaking or
    keeping its own records.
    `row` is its row on its account's Connectors page (`connector_action_words.Row`: the row's
    label and what the action does), required of a tool that works through one of the user's
    accounts (`needs=Account(...)`), None for one that is no action of its own there (the generic
    app tools, whose rows are the app's own actions, and the campaign machinery, whose launches
    carry their own cards). `drafts` is the draft card a send's call makes first, which the
    account's Drafts off skips (`connector_action_words.Drafts`).
    `screen` is where on the cloud computer's screen it works (`browser_state.OnTheScreen`): its
    browser, by an input to the page or otherwise, its desktop and apps, a look at it or a
    recording of it; None for a tool that works no screen there.
    `hands_on` names the arguments that are files the call sends or uploads as they are (an
    attachment, an upload's file), which it hands on without looking inside: an argument named
    `attachments` or `file_attachments` must be among them.
    `from_others`: its results hold words others wrote (`Declaration.from_others`).
    `target` is how a call finds which of the user's accounts it acts through
    (`account_actions.AccountTarget`; the kinds are `call_targets`'), for a tool whose search
    isn't the account its arguments name; None for one that names it
    (`call_targets.NAMED_ACCOUNT`, read only for a tool with a row). The permission gate finds it
    once; a `call_targets.Target`'s handler takes what it found."""
    declared = Declaration(
        schema=schema,
        handler=handler,
        check_fn=check_fn,
        presentation=ToolPresentation(
            step if isinstance(step, Step) else Step(step), status, screen
        ),
        connector=ToolConnector(needs, None if row is Undeclared.ROW else row, drafts, target),
        exposure=ToolExposure(namespace, in_toolset, for_others, hands_on, from_others),
        lifecycle=ToolLifecycle(ends_run, waits_on, in_a_run),
        governance=ToolGovernance(effects, card, device, spends_credits, makes_file),
    )
    _check(name, declared, row_declared=row is not Undeclared.ROW)
    _keep(name, declared, inspect.currentframe())


def _check(name: str, tool: Declaration, *, row_declared: bool) -> None:
    gov = tool.governance
    conn = tool.connector
    if gov.effects.review == "card" and gov.card is None:
        raise DeclarationRefused(f"{name} is reviewed on a tool.action card but declares no card=")
    if tool.lifecycle.waits_on is not None and tool.lifecycle.ends_run is False:
        raise DeclarationRefused(f"{name} says what a run it ended waits on but never ends the run")
    if isinstance(conn.needs, Account) and not row_declared:
        raise DeclarationRefused(
            f"{name} works through one of the user's accounts but declares no row= on its"
            " Connectors page (None for no action of its own)"
        )
    if not isinstance(conn.needs, Account) and row_declared:
        raise DeclarationRefused(f"{name} declares a Connectors row but works through no account")
    if conn.drafts is not None and (conn.row is None or conn.row[1] != "sends"):
        raise DeclarationRefused(f"{name} makes a draft card first but its row is no send")
    sends = conn.row is not None and conn.row[1] == "sends"
    own_card = gov.effects.makes_card and gov.card is None
    if sends and own_card and conn.drafts is None and name not in _SENDS_NO_DRAFTS_SKIP:
        raise DeclarationRefused(
            f"{name} sends on a card of its own: declare drafts=Drafts(card=, called=) with its"
            " card's kind, so the account's Drafts off skips it, or add it to"
            " declarations._SENDS_NO_DRAFTS_SKIP saying why its card always stays"
        )
    acts = conn.row is not None and conn.row[1] not in ("reads", "drafts")
    if gov.effects.always_asks and not (acts and gov.effects.makes_card):
        raise DeclarationRefused(f"{name} always asks but makes no card on a row that acts")
    parameters = cast(JsonObject, tool.schema.get("parameters") or {})
    properties = cast(JsonObject, parameters.get("properties") or {})
    taken = [slot for slot in _ATTACHMENT_SLOTS if slot in properties]
    if unsaid := [slot for slot in taken if slot not in tool.exposure.hands_on]:
        raise DeclarationRefused(f"{name} takes {unsaid[0]} but doesn't declare it in hands_on=")


def declared_now(name: str) -> Declaration | None:
    """What the tool called `name` now declared where it registered; None for any other name, an old
    one (`atlas.tool_names`) included."""
    return _TOOLS.get(name)


def declaration(name: str) -> Declaration | None:
    """What the tool called `name`, now or by an old name (`atlas.tool_names`), declared where it
    registered; None for no such tool."""
    return declared_now(current_name(name))


def effects(name: str) -> Effects:
    """The gates a call of the tool named `name` goes through, as it declared them; a tool that
    only reads (`ONLY_READS`) for any other name (`declared_now`)."""
    return tool.governance.effects if (tool := declared_now(name)) else ONLY_READS


def in_a_run(name: str) -> InARun:
    """How a run counts a call of the tool named `name`, as it declared it; a read whose results
    the run reports (`COUNTED_AS_A_REPORT`) for any other name (`declared_now`)."""
    return tool.lifecycle.in_a_run if (tool := declared_now(name)) else COUNTED_AS_A_REPORT


def waits_on(name: str, args: JsonObject) -> WaitsOn | None:
    """What the task waits on once a call of the tool named `name` with `args` ended the run, as
    its tool declares (`register(waits_on=...)`); None for what it waited on before, and for any
    other name (`declared_now`)."""
    rule = tool.lifecycle.waits_on if (tool := declared_now(name)) else None
    return rule(args) if callable(rule) else rule


def row_of(name: str) -> Row | None:
    """The row of the tool named `name` on its account's Connectors page, as it declared it; None
    for a tool that is no action of its own there or works through no account, and for any other
    name (`declared_now`)."""
    return tool.connector.row if (tool := declared_now(name)) else None


def _on_the_screen() -> dict[str, OnTheScreen]:
    return {
        name: tool.presentation.screen
        for name, tool in _TOOLS.items()
        if tool.presentation.screen is not None
    }


browser_state.screens_from(_on_the_screen)


def target_of(name: str) -> AccountTarget | None:
    """How a call of the tool named `name` finds the account it acts through, as it declared it;
    None for one that declared none, and for any other name (`declared_now`)."""
    return tool.connector.target if (tool := declared_now(name)) else None


def drafts_of(name: str) -> Drafts | None:
    """The draft card a call of the send named `name` makes first, as it declared it; None for
    any other name (`declared_now`)."""
    return tool.connector.drafts if (tool := declared_now(name)) else None


def tools_where(predicate: Callable[[Declaration], bool]) -> frozenset[str]:
    """The registered tools whose declaration `predicate` holds for, asked once registration has
    finished (the first import of `atlas.tools` registers every tool)."""
    return frozenset(name for name, tool in _TOOLS.items() if predicate(tool))


def action_card(name: str) -> Declared | None:
    """How the write of the tool named `name` reads on its card; None when it declares none."""
    return tool.governance.card if (tool := declaration(name)) else None


def unregister(name: str) -> None:
    """Forget a tool registered for one test, so it never reaches another test's registry."""
    _TOOLS.pop(name, None)
    _REGISTERED_IN.pop(name, None)


def registered_in(name: str) -> str | None:
    """The file that registered the tool named `name`, from the repository's root; None for no
    such tool (`declared_now`)."""
    return _REGISTERED_IN.get(name)


def registered_names() -> frozenset[str]:
    """Every registered tool's name, configured or not."""
    return frozenset(_TOOLS)


def needs_of(name: str) -> Needs | None:
    """What the tool named `name` can't work without, as it was registered; None for neither, or
    when it didn't say."""
    tool = declaration(name)
    return (
        None if tool is None or tool.connector.needs is Undeclared.NEEDS else tool.connector.needs
    )


def spends_credits(name: str) -> bool:
    """Whether a call of this tool can cost money or credits."""
    return tool.governance.spends_credits if (tool := declaration(name)) else False


def hands_on(name: str) -> tuple[str, ...]:
    """The arguments of the tool named `name` that are files a call hands on as they are."""
    return tool.exposure.hands_on if (tool := declaration(name)) else ()


def from_others(name: str | None) -> bool:
    """Whether a result of the tool named `name` holds words others wrote, which the evidence
    wrapper labels and the send rule counts as outside content: as the tool declares, else every
    tool outside Atlas's own namespace (an app's, the web's, a computer's), and any name no tool
    registered (a connector's own, a tool since removed)."""
    tool = declaration(name) if name else None
    if tool is None:
        return True
    explicit = tool.exposure.from_others
    return explicit if explicit is not None else tool.exposure.namespace != "atlas"


def makes_file(name: str) -> bool:
    """Whether a call of this tool publishes a file."""
    return tool.governance.makes_file if (tool := declaration(name)) else False


def namespace_of(name: str) -> Namespace | None:
    """The namespace the tool named `name` was registered in; None for no such tool."""
    return tool.exposure.namespace if (tool := declaration(name)) else None


connector_action_words.rows_from(row_of, namespace_of)


def status_kind(name: str, args: JsonObject | None = None) -> StatusKind | None:
    """The kind of work a step of the tool `name` called with `args` is on the Status line: the
    kind it declares (read from `args` when it declares one by them), else its namespace's; None
    for a tool nothing places (a connector's own, which the caller shows as plain working)."""
    if (tool := declaration(name)) is None:
        return None
    rule = tool.presentation.status
    if callable(rule):
        return rule(args or {})
    return rule or kind_of_namespace(tool.exposure.namespace)


def on_the_cloud_computer(name: str, args: JsonObject | None = None) -> bool:
    """Whether a step of the tool `name` called with `args` is Atlas on its cloud computer: its
    screen's tools, or a `Task` handing work there to a helper."""
    return status_kind(name, args) == "on_its_cloud_computer"


def schema_of(name: str) -> JsonObject | None:
    """The tool's schema (its description and parameters) as it was registered, before a toolset
    or the card and retry fields change it; None for no such tool."""
    return tool.schema if (tool := declaration(name)) else None


def description_of(name: str) -> str | None:
    """The registered tool contract, separate from untrusted model arguments."""
    return str(tool.schema["description"]) if (tool := declaration(name)) else None


def device_of(name: str) -> str | None:
    """The tool's registered execution device; model arguments cannot change it."""
    return tool.governance.device if (tool := declaration(name)) else None


def tool_configured(name: str) -> bool:
    """Current configuration, checked separately from the pinned catalog and task authority."""
    tool = declaration(name)
    return tool is not None and (tool.check_fn is None or tool.check_fn())


def configured_names(names: Iterable[str]) -> frozenset[str]:
    """The `names` whose tools `tool_configured` holds, each check asked once: a dozen of the
    Vault's and the browser's tools share one, which opens the database."""
    answers: dict[CheckFn, bool] = {}
    configured: set[str] = set()
    for name in names:
        if (tool := declaration(name)) is None:
            continue
        if (check := tool.check_fn) is not None and check not in answers:
            answers[check] = check()
        if check is None or answers[check]:
            configured.add(name)
    return frozenset(configured)
