"""What a tool declares where it registers (`register`): its `Declaration`, kept by its name, and
the readers' lookups of it, `declared_now` by the name a tool has now and `declaration` by an old
name too (`atlas.tool_names`). Each fact's reader says which it reads. The harness reaches all of
it through the registry, which re-exports it (`pyproject.toml`, import-linter).
"""

import inspect
from collections.abc import Awaitable, Callable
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
from atlas.tools.run_counts import InARun, WaitsOn
from atlas.tools.status_line import StatusKind, kind_of_namespace
from atlas.tools.step_verbs import Verb
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_effects import Effects
from atlas.tools.tool_outcome import EndsRun

type JsonObject = dict[str, Any]
type CheckFn = Callable[[], bool]

# A handler that waits on the network is async, so the event loop keeps serving meanwhile.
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

    def serving[D](self, on_the_line: list[D]) -> list[D]:
        """The Devices among `on_the_line` (with the connector on) that can answer the tool."""
        return [
            d for d in on_the_line if not self.macs_only or getattr(d, "platform", None) == "macos"
        ]

    def reaches(self, on_the_line: list[object]) -> bool:
        """Whether a Device among `on_the_line` (with the connector on) can answer the tool."""
        return bool(self.serving(on_the_line))


# What a tool can't work without; discovery says not_connected while nothing the user has serves it.
type Needs = Account | OnTheMac

# The group GetDynamicTools lists a tool in (.scratch/atlas-harness-v2/spec.md, The catalog by
# namespace): Atlas's own, one per app, public research and the data partner; `computer` holds what
# any of the user's computers serves (Files, ListMachines), `mac` what only a Mac or its apps do. A
# connected MCP connector is a namespace of its own, by its connection id (`atlas.tools.discovery`).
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


# What the step line says of a call (`step_words`): its verb and what it acts on, ("check",
# "pending work") for "Checking pending work".
type Words = tuple[Verb, str]
# The words a call's arguments give where they say more than its tool's own; None where they don't.
type WordsFor = Callable[[JsonObject], Words | None]


@dataclass(frozen=True)
class Step:
    """A tool's step words: `words` for any call of it, `about` for a call whose arguments say
    more (who an email goes to), `atlas_mailboxes` for its step in a campaign Atlas runs from
    Atlas mailboxes (`store.stackless_campaigns.atlas_run`), which never names their supplier."""

    words: Words
    about: WordsFor | None = None
    atlas_mailboxes: Words | None = None


# The gates of a tool that declares none: it only reads.
ONLY_READS = Effects()
# How a run counts a call of a tool that declares nothing of it: a read whose results it reports.
COUNTED_AS_A_REPORT = InARun()
# What a call that ended the run waits on, as its tool declares (`register(waits_on=...)`): the
# same for every call, or by the call's arguments, None leaving it what the task waited on before.
type WaitsOnFor = WaitsOn | Callable[[JsonObject], WaitsOn | None]
# The kind of work a tool's steps are on the Status line, as it declares
# (`register(status=...)`): the same for every call, or by the call's arguments.
type StatusFor = StatusKind | Callable[[JsonObject], StatusKind]


@dataclass(frozen=True)
class Declaration:
    """Everything a tool declares where it registers (`register`); readers ask `declaration`."""

    step: Step
    schema: JsonObject
    handler: Handler
    check_fn: CheckFn | None
    ends_run: EndsRun
    needs: Needs | None
    card: Declared | None
    device: Literal["cloud computer"] | None
    namespace: Namespace
    in_toolset: Callable[[str], JsonObject] | None = None
    spends_credits: bool = False
    makes_file: bool = False
    status: StatusFor | None = None
    effects: Effects = ONLY_READS
    waits_on: WaitsOnFor | None = None
    in_a_run: InARun = COUNTED_AS_A_REPORT
    row: Row | None = None
    drafts: Drafts | None = None
    screen: OnTheScreen | None = None
    target: AccountTarget | None = None
    for_others: JsonObject | None = None
    hands_on: tuple[str, ...] = ()
    # Whether its results hold words others wrote; None leaves it to its namespace (`from_others`).
    from_others: bool | None = None


# The sends on a card of their own that declare no `drafts`, as no Drafts off may skip their card.
_SENDS_NO_DRAFTS_SKIP = frozenset(
    {
        # Its Launch card emails a whole campaign, which the floor keeps (`floor.kept_effect`).
        "LaunchInstantlyCampaign",
    }
)

# The argument names that are always a file handed on: a tool taking one declares it `hands_on`.
_ATTACHMENT_SLOTS = ("attachments", "file_attachments")


class _Undeclared(Enum):
    """An argument of `register` a tool left out, where None is a declaration of its own."""

    ROW = "undeclared"


class DeclarationRefused(ValueError):
    """`register` refusing a tool: facts it declares that disagree, or a name already taken."""


_TOOLS: dict[str, Declaration] = {}
# The file each tool registered from, for the error a second tool of the same name gets.
_REGISTERED_IN: dict[str, str] = {}
_REPOSITORY = Path(__file__).resolve().parents[2]


def _keep(name: str, declared: Declaration, registering: FrameType | None) -> None:
    """Keep a tool under a name no other tool registered; a second one raises, naming both files
    (`registering` is `register`'s frame, whose caller is the file registering)."""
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
    needs: Needs | None = None,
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
    row: Row | None | Literal[_Undeclared.ROW] = _Undeclared.ROW,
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
    their answer or a sign-in (`run_counts.WaitsOn`), or a function of the call's arguments.
    `needs` is the connection or Mac it can't work without, None when it needs neither:
    discovery checks it, and the handler still refuses for itself when nothing serves it.
    `card` is how a write the user reviews on a `tool.action` card reads there
    (`action_cards`); every such write declares one.
    `device` identifies a tool that always executes on the cloud computer, for scope checks.
    `spends_credits` marks a tool a call of which can cost money or credits: a paid research read,
    Atlas's own paid lookups, a Clay or Apollo spend, Tavily's web reads. `makes_file` marks one
    a call of which publishes a file for download. Both are checked against the code that
    charges and publishes (`tests/tools/test_tool_costs.py`).
    `step` is what the step line says of a call (`Step`; its words alone for most tools).
    `status` is the kind of work its steps are on the Status line, for a tool whose kind isn't
    its namespace's (`status_line.kind_of_namespace`): a web search, a read, Atlas speaking;
    or a function of a call's arguments, for a tool whose kind depends on them (a `Task` to a
    helper on the cloud computer).
    `effects` are the gates a call goes through (`tool_effects.Effects`); a tool that declares
    none only reads. A write reviewed on a card must say how its card reads (`card`).
    `in_a_run` is how the run a call is in counts it (`run_counts.InARun`): progress or honest
    waiting for the loop guards, Atlas speaking or keeping its own records.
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
    `from_others` says its results hold words others wrote (an email, a page, a file, a message,
    a Subagent's report): True for an Atlas tool that reads them; left out, every tool of an app or
    the web holds them and Atlas's own don't (`from_others`).
    `target` is how a call finds which of the user's accounts it acts through
    (`account_actions.AccountTarget`; the kinds are `call_targets`'), for a tool whose search
    isn't the account its arguments name; None for one that names it
    (`call_targets.NAMED_ACCOUNT`, read only for a tool with a row). The permission gate finds it
    once; a `call_targets.Target`'s handler takes what it found.
    """
    declared = Declaration(
        step if isinstance(step, Step) else Step(step),
        schema,
        handler,
        check_fn,
        ends_run,
        needs,
        card,
        device,
        namespace,
        in_toolset,
        spends_credits,
        makes_file,
        status,
        effects,
        waits_on,
        in_a_run,
        None if row is _Undeclared.ROW else row,
        drafts,
        screen,
        target,
        for_others,
        hands_on,
        from_others,
    )
    _check(name, declared, row_declared=row is not _Undeclared.ROW)
    _keep(name, declared, inspect.currentframe())


def _check(name: str, tool: Declaration, *, row_declared: bool) -> None:
    """Refuse a tool whose declared facts disagree, before it is registered."""
    if tool.effects.review == "card" and tool.card is None:
        raise DeclarationRefused(f"{name} is reviewed on a tool.action card but declares no card=")
    if tool.waits_on is not None and tool.ends_run is False:
        raise DeclarationRefused(f"{name} says what a run it ended waits on but never ends the run")
    if isinstance(tool.needs, Account) and not row_declared:
        raise DeclarationRefused(
            f"{name} works through one of the user's accounts but declares no row= on its"
            " Connectors page (None for no action of its own)"
        )
    if not isinstance(tool.needs, Account) and row_declared:
        raise DeclarationRefused(f"{name} declares a Connectors row but works through no account")
    if tool.drafts is not None and (tool.row is None or tool.row[1] != "sends"):
        raise DeclarationRefused(f"{name} makes a draft card first but its row is no send")
    sends = tool.row is not None and tool.row[1] == "sends"
    own_card = tool.effects.makes_card and tool.card is None
    if sends and own_card and tool.drafts is None and name not in _SENDS_NO_DRAFTS_SKIP:
        raise DeclarationRefused(
            f"{name} sends on a card of its own: declare drafts=Drafts(card=, called=) with its"
            " card's kind, so the account's Drafts off skips it, or add it to"
            " declarations._SENDS_NO_DRAFTS_SKIP saying why its card always stays"
        )
    acts = tool.row is not None and tool.row[1] not in ("reads", "drafts")
    if tool.effects.always_asks and not (acts and tool.effects.makes_card):
        raise DeclarationRefused(f"{name} always asks but makes no card on a row that acts")
    parameters = cast(JsonObject, tool.schema.get("parameters") or {})
    properties = cast(JsonObject, parameters.get("properties") or {})
    taken = [slot for slot in _ATTACHMENT_SLOTS if slot in properties]
    if unsaid := [slot for slot in taken if slot not in tool.hands_on]:
        raise DeclarationRefused(f"{name} takes {unsaid[0]} but doesn't declare it in hands_on=")


def declared_now(name: str) -> Declaration | None:
    """What the tool called `name` now declared where it registered; None for any other name, an
    old one (`atlas.tool_names`) included.

    The registry's two lookups: this one, by the name a tool has now, and `declaration`, which
    also resolves an old name. The gates' facts (`effects`, `in_a_run`, `waits_on`, `row_of`,
    `target_of`, `drafts_of`) and dispatch read this one: their callers pass names that are not
    always Atlas's tools' (an app's own action id that shares an old tool name, as GitHub's
    `delete_file` does; a held card's stored tool) and resolve an old name themselves where they
    mean a tool, as each gate's table always did. Every other fact reads `declaration`."""
    return _TOOLS.get(name)


def declaration(name: str) -> Declaration | None:
    """What the tool called `name`, now or by an old name (`atlas.tool_names`), declared where it
    registered; None for no such tool."""
    return declared_now(current_name(name))


def effects(name: str) -> Effects:
    """The gates a call of the tool named `name` goes through, as it declared them; a tool that
    only reads (`ONLY_READS`) for any other name (`declared_now`)."""
    return tool.effects if (tool := declared_now(name)) else ONLY_READS


def in_a_run(name: str) -> InARun:
    """How a run counts a call of the tool named `name`, as it declared it; a read whose results
    the run reports (`COUNTED_AS_A_REPORT`) for any other name (`declared_now`)."""
    return tool.in_a_run if (tool := declared_now(name)) else COUNTED_AS_A_REPORT


def waits_on(name: str, args: JsonObject) -> WaitsOn | None:
    """What the task waits on once a call of the tool named `name` with `args` ended the run, as
    its tool declares (`register(waits_on=...)`); None for what it waited on before, and for any
    other name (`declared_now`)."""
    rule = tool.waits_on if (tool := declared_now(name)) else None
    return rule(args) if callable(rule) else rule


def row_of(name: str) -> Row | None:
    """The row of the tool named `name` on its account's Connectors page, as it declared it; None
    for a tool that is no action of its own there or works through no account, and for any other
    name (`declared_now`)."""
    return tool.row if (tool := declared_now(name)) else None


# The store reads a level kept under an old tool name by the rows the tools declare.
connector_action_words.rows_from(row_of)


def _on_the_screen() -> dict[str, OnTheScreen]:
    """Where each registered tool that works the cloud computer's screen works on it."""
    return {name: tool.screen for name, tool in _TOOLS.items() if tool.screen is not None}


# The browser's and the screen's tools are the ones that declare it (`browser_state`).
browser_state.screens_from(_on_the_screen)


def target_of(name: str) -> AccountTarget | None:
    """How a call of the tool named `name` finds the account it acts through, as it declared it;
    None for one that declared none, and for any other name (`declared_now`)."""
    return tool.target if (tool := declared_now(name)) else None


def drafts_of(name: str) -> Drafts | None:
    """The draft card a call of the send named `name` makes first, as it declared it; None for
    any other name (`declared_now`)."""
    return tool.drafts if (tool := declared_now(name)) else None


def tools_where(predicate: Callable[[Declaration], bool]) -> frozenset[str]:
    """The registered tools whose declaration `predicate` holds for, asked once registration has
    finished (the first import of `atlas.tools` registers every tool)."""
    return frozenset(name for name, tool in _TOOLS.items() if predicate(tool))


def action_card(name: str) -> Declared | None:
    """How the write of the tool named `name` reads on its card; None when it declares none."""
    return tool.card if (tool := declaration(name)) else None


def unregister(name: str) -> None:
    """Forget a tool registered for one test, so it never reaches another test's registry."""
    _TOOLS.pop(name, None)
    _REGISTERED_IN.pop(name, None)


def registered_names() -> frozenset[str]:
    """Every registered tool's name, configured or not."""
    return frozenset(_TOOLS)


def needs_of(name: str) -> Needs | None:
    """What the tool named `name` can't work without, as it was registered; None for neither."""
    return tool.needs if (tool := declaration(name)) else None


def spends_credits(name: str) -> bool:
    """Whether a call of this tool can cost money or credits."""
    return tool.spends_credits if (tool := declaration(name)) else False


def hands_on(name: str) -> tuple[str, ...]:
    """The arguments of the tool named `name` that are files a call hands on as they are."""
    return tool.hands_on if (tool := declaration(name)) else ()


def from_others(name: str | None) -> bool:
    """Whether a result of the tool named `name` holds words others wrote, which the evidence
    wrapper labels and the send rule counts as outside content: as the tool declares, else every
    tool outside Atlas's own namespace (an app's, the web's, a computer's), and any name no tool
    registered (a connector's own, a tool since removed)."""
    tool = declaration(name) if name else None
    if tool is None:
        return True
    return tool.from_others if tool.from_others is not None else tool.namespace != "atlas"


def makes_file(name: str) -> bool:
    """Whether a call of this tool publishes a file."""
    return tool.makes_file if (tool := declaration(name)) else False


def namespace_of(name: str) -> Namespace | None:
    """The namespace the tool named `name` was registered in; None for no such tool."""
    return tool.namespace if (tool := declaration(name)) else None


def status_kind(name: str, args: JsonObject | None = None) -> StatusKind | None:
    """The kind of work a step of the tool `name` called with `args` is on the Status line: the
    kind it declares (read from `args` when it declares one by them), else its namespace's; None
    for a tool nothing places (a connector's own, which the caller shows as plain working)."""
    if (tool := declaration(name)) is None:
        return None
    rule = tool.status
    if callable(rule):
        return rule(args or {})
    return rule or kind_of_namespace(tool.namespace)


def on_the_cloud_computer(name: str, args: JsonObject | None = None) -> bool:
    """Whether a step of the tool `name` called with `args` is Atlas on its cloud computer: its
    screen's tools, or a `Task` handing work there to a helper. The one rule the Status line's
    phrase and the chat's Cloud computer entry follow."""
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
    return tool.device if (tool := declaration(name)) else None


def tool_configured(name: str) -> bool:
    """Current configuration, checked separately from the pinned catalog and task authority."""
    tool = declaration(name)
    return tool is not None and (tool.check_fn is None or tool.check_fn())
