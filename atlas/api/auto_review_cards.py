"""What the user's decision on a card Auto Review made or kept does beyond any card's (GLOSSARY:
Auto Review): Always allow first saves the reviewer's suggested sentence to Allow automatically,
in place of the saved rule it rewords when the reviewer named one (Grok Bot's
`proposed_allow_rule_replaces`);
each decision is kept beside its block (`store.auto_review_blocks`), and a Deny keeps the action
refused until the user's next message (`tools.auto_review_gate.denied`); an Auto Review card's
Allow carries out the card it holds, or (a call only Atlas's run makes: `carry_run_on`) tells the
run to make it again, and lasts the turn, allowing the task's other waiting cards of the same kind
too (`allow_alike`); its Deny lets the held card go. Cards never expire."""

import asyncio
import sqlite3
import time

from atlas.approvals import approvals
from atlas.approvals.approvals import DecidedBy
from atlas.authority import AuthorityChanged
from atlas.store import action_reviews, auto_review_blocks, auto_review_rules
from atlas.store.approvals import Card, JsonObject, find_card, heard
from atlas.store.auto_review_blocks import Decision
from atlas.store.mac_app_grants import MAC_APP_CARD
from atlas.tools.auto_review_calls import AUTO_REVIEW_CARD, works_a_screen

# What the work hears of its allowed card, beside the card in its Task note.
RETRY_NOW = (
    "The user allowed this exact {tool} call on its Auto Review card. Nothing has run yet: make "
    "the exact same {tool} call again now, with the same arguments; it runs without another "
    "review."
)
# How often an allowed card looks again whether the run that made it has ended.
_WHILE_RUNNING = 0.1

NO_RULE = (
    "This one has no rule to save: allow it once, or change your rules in Settings → Auto-review."
)
ALLOW_FULL = (
    f"You already have {auto_review_rules.MOST_RULES} Allow automatically rules, the most there"
    " can be. Allow it once, or remove a rule in Settings → Auto-review."
)


def check_rule_to_save(database: sqlite3.Connection, card: Card) -> None:
    """Refuse Always allow before anything changes: raises approvals.CardRefused for a card that
    isn't an Auto Review card, has no sentence to save, or whose new sentence finds Allow
    automatically full."""
    rule = _rule_to_save(card)
    if _replaced(database, card) is not None:
        return
    try:
        auto_review_rules.check_room(database, rule)
    except auto_review_rules.RulesFull as full:
        raise approvals.CardRefused(ALLOW_FULL) from full


def save_rule(database: sqlite3.Connection, card: Card, *, now: float) -> None:
    """Save the sentence Always allow on `card` adds to Allow automatically, rewording the saved
    rule it replaces when that rule is still there."""
    rule = _rule_to_save(card)
    replaced = _replaced(database, card)
    if replaced is None:
        auto_review_rules.add_rule(database, rule, "allow_automatically", "card", now=now)
    else:
        auto_review_rules.edit_rule(
            database, replaced.id, rule, "allow_automatically", "SERVER_PROPOSAL"
        )


def _replaced(database: sqlite3.Connection, card: Card) -> auto_review_rules.AutoReviewRule | None:
    """The user's saved Allow rule `card`'s sentence rewords, while it is still saved."""
    replaces = card.payload.get("replaces")
    kept = auto_review_rules.auto_review_rules(database).allow_automatically
    return next((each for each in kept if each.text == replaces), None)


def _rule_to_save(card: Card) -> str:
    rule = card.payload.get("rule") if card.kind == AUTO_REVIEW_CARD else None
    if not isinstance(rule, str) or not rule.strip():
        raise approvals.CardRefused(NO_RULE)
    return rule


def record(database: sqlite3.Connection, card: Card, decision: Decision, *, now: float) -> None:
    """What the user did with a card Auto Review's block made or kept waiting: an Auto Review
    card, or the draft card, invitation, comment or website send a block held for them. Any
    other card has no block and records nothing."""
    auto_review_blocks.decided(database, card.id, decision, now=now)


def allow_alike(
    database: sqlite3.Connection, card: Card, *, now: float, by: DecidedBy | None
) -> list[Card]:
    """Allow once lasts the turn (Grok's "Allow lasts for this turn"): the other Auto Review cards
    still waiting in `card`'s task for calls of the same tool, account and effect, allowed once
    as the user allowed `card`, each checked as any yes is; one that can't be stays waiting. The
    caller carries each out."""
    block = auto_review_blocks.of_card(database, card.id)
    if block is None or (works_a_screen(block.tool) and block.site is None):
        # A screen input whose site couldn't be known (an app's, on the user's computer
        # always) lets no other card go.
        return []
    allowed: list[Card] = []
    for card_id in auto_review_blocks.alike_waiting(database, card.id):
        try:
            action_reviews.check(database, card_id, now=now)
            alike = approvals.approve(database, card_id, {}, now=now, by=by)
        except (approvals.CardRefused, AuthorityChanged):
            continue
        record(database, alike, "allowed_once", now=now)
        allowed.append(alike)
    return allowed


def held(database: sqlite3.Connection, card: Card) -> Card | None:
    """The card Atlas would have carried out at once, which `card` holds; None for none."""
    held_id = card.payload.get("holds") if card.kind == AUTO_REVIEW_CARD else None
    return find_card(database, held_id) if isinstance(held_id, str) else None


def let_go(database: sqlite3.Connection, card: Card, *, now: float) -> None:
    """The card `card` holds, withdrawn with it, when it still waits."""
    inner = held(database, card)
    if inner is not None and inner.status == "pending":
        approvals.dismiss(database, inner.id, now=now, by=None)
        heard(database, inner.id, now=now)


def retried_in_its_run(card: Card) -> bool:
    """Whether `card` is the Auto Review card of a call its run makes again once allowed (one
    only Atlas's run can make, or a Subagent's, `IN_RUN`), holding no card of its own; or a card
    asking to use an app on the user's Mac, whose call its run makes again once allowed."""
    return card.kind == MAC_APP_CARD or (
        card.kind == AUTO_REVIEW_CARD
        and card.payload.get("holds") is None
        and (
            card.payload.get("tool") in auto_review_blocks.RETRIED_IN_ITS_RUN
            or card.payload.get(auto_review_blocks.IN_RUN) is True
        )
    )


async def carry_run_on(
    database: sqlite3.Connection, card: Card, outcome: JsonObject | None = None
) -> Card:
    """The allowed card done, once the run that made it has ended, saying to make the call again
    (`outcome`, else `RETRY_NOW`); publishing it readies the work waiting on it
    (`action_reviews.settle`)."""
    # The task's status lives in the database, which nothing signals: look again shortly.
    task = action_reviews.task_for(database, card.id)
    while task is not None and task.status == "running":
        await asyncio.sleep(_WHILE_RUNNING)  # noqa: TID251 - polls a state that nothing signals
        task = action_reviews.task_for(database, card.id)
    said = outcome or {"said": RETRY_NOW.format(tool=card.payload["tool"])}
    done = approvals.cards.finish(database, card.id, "sent", outcome=said)
    if task is not None and task.parent_id is not None:
        # A Subagent's card waits in the user's chat, but only the Subagent makes the call again:
        # it hears this through its own task, and Atlas's next turn there never does.
        heard(database, card.id, now=time.time())  # noqa: TID251 - written before the clock rule
    return done or card
