"""Which gates a call goes through on its way to running, read from the `Effects` its tool
declares where it registers (`declarations`)."""

from __future__ import annotations

from typing import Any

from atlas.tools import declarations
from atlas.tools.action_decision import levels
from atlas.tools.arguments import text
from atlas.tools.declarations import holds
from atlas.tools.tool_context import ToolContext

type JsonObject = dict[str, Any]


def private_work(name: str, args: JsonObject) -> bool:
    """Whether the call is only Atlas's own private work, which proceeds directly
    (docs/adr/2026-10-15-requests-authorize-ordinary-work.md) and so skips the action-scope
    check, as its tool declares (`Effects.private_work`)."""
    rule = declarations.effects(name).private_work
    return rule is not None and rule(args)


def on_users_computer(name: str, args: JsonObject) -> bool:
    """Whether the call acts on one of the user's computers rather than the cloud computer."""
    return (
        declarations.effects(name).may_run_on_users_computer and text(args, "machineId") is not None
    )


def only_reads(name: str, args: JsonObject) -> bool:
    """Whether the call only reads, by its tool's declaration (`Effects.only_reads`:
    UpdateOpenItems' reads); False for a tool that declares no such calls."""
    rule = declarations.effects(name).only_reads
    return rule is not None and rule(args)


def scope_checked(name: str, args: JsonObject) -> bool:
    """Whether the call is checked against the user's scope before it acts, by its tool's
    declaration: a scope-checked tool's call that is neither Atlas's own private work nor on one
    of the user's computers, or a call of a tool checked call by call that doesn't only read."""
    effects = declarations.effects(name)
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

MOST_REASON_CHARS = 300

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
    (`review_required`: Needs approval, or a card the scope check keeps). The caller asks only when
    no card of the user's carries the call already."""
    effects = declarations.effects(name)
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
    effects = declarations.effects(name)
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
    effects = declarations.effects(name)
    return (
        effects.scope_checked
        or makes_cards(name)
        or effects.review == "mixed"
        or effects.users_computer_input
    )
