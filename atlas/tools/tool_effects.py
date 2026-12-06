"""The gates a call goes through on its way to running, as each tool declares them where it
registers (`Effects`, `register(effects=...)`), and the rules dispatch reads of them: Atlas's own
private work (`private_work`), a call on one of the user's computers (`on_users_computer`), a call
that waits on its card (`held_for_review`), a tool that makes a card and so takes its `heading`
(`makes_cards`), a tool that can change something (`changes_something`), when Auto Review
checks a call (`AsItRuns`, or when its card runs), whether a working call carried out
something the user asked for (`acts`), the Open items a call names (`NamesOpenItems`) and the
thread it acts on (`ActsInThread`)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

# The registry imports this module, so each rule reads a tool's declaration when it is asked.
from atlas.tools import registry
from atlas.tools.action_decision import levels
from atlas.tools.arguments import text

if TYPE_CHECKING:
    from atlas.tools.registry import ToolContext

type JsonObject = dict[str, Any]
# A fact true of every call of a tool, or, as a function of the call's arguments, of some.
type ByArguments = bool | Callable[[JsonObject], bool]


# The Open items a call names, by id: read from its arguments before it runs (result None), and
# from its result once it ran, for the items a call that changed nothing gave back (a refused
# second item's).
type NamesOpenItems = Callable[[JsonObject, JsonObject | None], Sequence[str]]


def cites_an_open_item(args: JsonObject, result: JsonObject | None) -> list[str]:
    """The Open item a call cites in `open_item` (a card's, a question's), before it runs."""
    return [str(args["open_item"])] if result is None and args.get("open_item") else []


# The thread a call acts in (a reply it drafts, sends or saves there), in the account it is bound
# to, named as that app's change names its thread (`observations.thread_of`): read from its
# arguments and what its target found for it (`Targeted.found`, None when it kept nothing). None
# for a call that acts in no thread, a new message among them.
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
    """The gates a call of a tool goes through, declared where it registers. The default is a
    tool that only reads: it goes through none of them."""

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


def private_work(name: str, args: JsonObject) -> bool:
    """Whether the call is only Atlas's own private work, which proceeds directly
    (docs/adr/2026-10-15-requests-authorize-ordinary-work.md) and so skips the action-scope
    check, as its tool declares (`Effects.private_work`)."""
    rule = registry.effects(name).private_work
    return rule is not None and rule(args)


def on_users_computer(name: str, args: JsonObject) -> bool:
    """Whether the call acts on one of the user's computers rather than the cloud computer. There
    it goes the way the Mac's own tools always have: a command, read-only in its sealed box,
    waits on the user's Allow on their computer (`mac_commands`), and a read only reads; neither
    is checked against the cloud computer's scope or by Auto Review. The handlers' own test: a
    blank `machineId`, or one that isn't text, runs on the cloud computer and is checked there."""
    return registry.effects(name).may_run_on_users_computer and text(args, "machineId") is not None


def only_reads(name: str, args: JsonObject) -> bool:
    """Whether the call only reads, by its tool's declaration (`Effects.only_reads`:
    UpdateOpenItems' reads); False for a tool that declares no such calls."""
    rule = registry.effects(name).only_reads
    return rule is not None and rule(args)


def scope_checked(name: str, args: JsonObject) -> bool:
    """Whether the call is checked against the user's scope before it acts, by its tool's
    declaration: a scope-checked tool's call that is neither Atlas's own private work nor on one
    of the user's computers, or a call of a tool checked call by call that doesn't only read."""
    effects = registry.effects(name)
    if effects.only_reads is not None and not effects.only_reads(args):
        return True
    return (
        effects.scope_checked and not private_work(name, args) and not on_users_computer(name, args)
    )


HEADING: JsonObject = {
    "type": "string",
    "description": "When this makes a card for the user: its first line, which they read before"
    " anything else. Say what it does and why it matters to them, as a good assistant would"
    " say it aloud: the person or thing first, present tense, one clause, at most 60 characters,"
    " no full stop. 'Reply to Priya to lock in the $30k pilot', 'Move the Globex renewal call to"
    " Friday', 'Tell #deals the Acme pilot is signed'. A dollar figure only when it is written"
    " in the card or the chat. Never Atlas as its subject, an email address, link, id or"
    " timestamp, markdown, the card's kind alone ('Email', 'Meeting'), or words like pending,"
    " approval or notification.",
}

# The most of a reason a card arrives by (`card_arrival`) that is kept.
MOST_REASON_CHARS = 300

# What a card of Atlas's own work takes to arrive with no ring (`card_arrival`): a result, a
# question, and every card tool's card in work Atlas started itself (`added_fields`).
QUIET: JsonObject = {
    "type": "string",
    "maxLength": MOST_REASON_CHARS,
    "description": (
        "Only on a card of work Atlas started itself, to bring it quietly: the specific reason "
        '("the user left the last five CI failure cards alone"). It lands on Needs you with no '
        "notice and counts nothing against the day's limit. Without it the card's notice rings "
        "as usual, so never say a card arrives quietly unless this call sets it. For a marginal "
        "card a lesson or the user's Quiet level says to bring quietly; never for a buyer, "
        "money, an Open item with a deadline or something the user asked Atlas to watch."
    ),
}


def held_for_review(name: str, args: JsonObject, context: ToolContext) -> bool:
    """Whether a call to the tool named `name` with `args` waits on its card instead of running: a
    write the user reviews on a card (`Effects.review` "card"), a call that deletes for good (the
    floor's), one held in work Atlas started itself (`Effects.held_in_atlas_own_work`), or a tool
    whose effect depends on what it does ("mixed") once this call must be reviewed
    (`review_required`: Needs approval, or a card the scope check keeps). The caller asks only
    when no card of the user's carries the call already."""
    effects = registry.effects(name)
    return (
        effects.review == "card"
        or effects.deletes(args)
        or (holds(effects.held_in_atlas_own_work, args) and context.run.atlas_own)
        or (effects.review == "mixed" and levels.waits_on_its_card(context))
    )


def makes_cards(name: str) -> bool:
    """Whether the tool named `name` can make a card the user decides, and so takes `heading`: a
    tool that declares it makes one, a write the user reviews on a card, or one that can delete
    for good or be held in Atlas's own work."""
    effects = registry.effects(name)
    return (
        effects.makes_card
        or effects.review == "card"
        or effects.deletes_for_good is not False
        or effects.held_in_atlas_own_work is not False
    )


def changes_something(name: str) -> bool:
    """Whether the tool named `name` can change something outside Atlas's own work: a call that
    passes the gate before acting (`within_scope`), one that can make a card, or one whose effect
    depends on what it does, or an input in an app on the user's computer."""
    effects = registry.effects(name)
    return (
        effects.scope_checked
        or makes_cards(name)
        or effects.review == "mixed"
        or effects.users_computer_input
    )
