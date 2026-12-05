"""How each held action reads and what its Always allow does (`KindPolicy`), the part of each
kind's entry in `kind_views` that `held_actions` reads: a card holding one action the user's
permission level held (`HELD`) is a question naming the app and the change, Deny, and
Allow once beside Always allow, which switches the account's action; an Auto Review card saves its
rule; a card asking to use an app on the user's Mac allows that app from now on; a text carries its
one person with the send; an "Add rule?" card keeps its own title and yes. Any other card reads as
its own and takes no Always allow (`OWN`)."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, replace

from atlas.api import auto_review_cards, mac_app_cards, text_always
from atlas.api.auto_review_views import auto_review_title
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.plain_headings import permission_title
from atlas.approvals import approvals, rule_changes
from atlas.store import action_permissions, auto_review_blocks, mac_execution, permission_levels
from atlas.store.approvals import Card, JsonObject
from atlas.store.lifecycles import APPROVALS
from atlas.tool_names import current_name
from atlas.tools import mac_app_permission
from atlas.tools.action_decision.floor import KeptEffect, clear_of_floor, kept_effect
from atlas.tools.registry import effects

ALWAYS_ON_THE_FLOOR = "This always asks first, so there's no Always allow: allow it once."
ALLOW_ONCE = "Allow once"
ALLOW = "Allow"
DENY = "Deny"
DONT_ALLOW = "Don't allow"
CANT_BE_UNDONE = "This can't be undone."
RAW_REQUEST = "This runs exactly this request in your account."
EMAILS_EVERYONE = "This emails everyone on the list as soon as you allow it."
SETS_UP_A_CAMPAIGN = (
    "This sets up a campaign to email everyone on the list. Nothing is sent until you launch it."
)
CHANGES_ACCESS = "This changes who can see your files"
STARTS_AT_ONCE = "This starts as soon as you allow it, and can't be called back."
ADDED_RULE = "Added to your Allow rules"
LEVEL_SET = "Set to Always allow in Connectors"
# The tools making a raw Google or Microsoft request.
RAW_REQUESTS = frozenset({"RunGoogleMethod", "RunMicrosoftMethod"})

# A held card's title from the card, its view and what it does from its own fields.
type Title = Callable[[Card, ApprovalCard, str], str]


@dataclass(frozen=True)
class YesWords:
    """A held card's yes: `beside_always` beside Always allow, else `alone`."""

    beside_always: str
    alone: str = ALLOW


@dataclass(frozen=True)
class KindPolicy:
    """How a card of one kind reads and what its Always allow does. A None title, yes or no keeps
    the card's own (Atlas's heading, its kind's yes word, Dismiss); `risk` is the card's risk
    line, None when nothing stands out."""

    title: Title | None = None
    yes: YesWords | None = None
    no: str | None = None
    offers_always: Callable[[Card], bool] = lambda _card: False
    # Refuses Always allow before anything changes (approvals.CardRefused); None refuses it
    # wherever `offers_always` doesn't offer it.
    check_always: Callable[[sqlite3.Connection, Card], None] | None = None
    always_allow: Callable[[sqlite3.Connection, Card, float], None] | None = None
    always_allowed: Callable[[sqlite3.Connection, Card], bool] = lambda _database, _card: False
    # What its settled line says Always allow kept from then on, once the card went.
    always_kept: Callable[[ApprovalCard], str | None] = lambda _view: None
    risk: Callable[[Card], str | None] = lambda _card: None


def computer_of(card: Card) -> str | None:
    """The device a held RunComputerCommand call targets, or a held coding job on the user's Mac
    (`CodingAgent`, one card for the whole job), if the card holds one."""
    device = card.payload.get("device_id")
    tool = card.payload.get("tool")
    if (
        card.kind == "tool.action"
        and isinstance(tool, str)
        and current_name(tool) in ("RunComputerCommand", "CodingAgent")
    ):
        return device if isinstance(device, str) else None
    return None


def _level_offered(card: Card) -> bool:
    """A card the user's permission level held, clear of the floor."""
    if computer_of(card) is not None:
        return True
    return (
        card.connection_id is not None
        and action_permissions.action_of(card) is not None
        and clear_of_floor(card.kind, card.payload)
    )


def _check_level_always(database: sqlite3.Connection, card: Card) -> None:
    """Refuses Always allow on a card it isn't offered on, and on one whose account isn't
    connected any more, saying how to connect it again: a level belongs to a connected account."""
    if not _level_offered(card):
        raise approvals.CardRefused(ALWAYS_ON_THE_FLOOR)
    if card.connection_id is not None and computer_of(card) is None:
        try:
            permission_levels.check_connected(database, card.connection_id, card.account)
        except permission_levels.AccountGone as gone:
            raise approvals.CardRefused(str(gone)) from gone


def _level_always(database: sqlite3.Connection, card: Card, now: float) -> None:
    """Its account's action switched to Always allow."""
    if (computer := computer_of(card)) is not None:
        mac_execution.set_mode(database, computer, "always", now=now)
        return
    action = action_permissions.action_of(card)
    assert card.connection_id is not None and action is not None
    permission_levels.set_permission(
        database, card.connection_id, action, level="always_allow", now=now
    )


def _level_kept(_view: ApprovalCard) -> str:
    """The setting its Always allow switched: the account's action on Connectors."""
    return LEVEL_SET


def _level_always_allowed(database: sqlite3.Connection, card: Card) -> bool:
    """Its Auto Review block says the user pressed Always allow, or its account's action is
    Always allow now it went."""
    block = auto_review_blocks.of_card(database, card.id)
    if block is not None:
        return block.decision == "always_allowed"
    action = action_permissions.action_of(card)
    if (
        card.connection_id is None
        or action is None
        or card.status not in APPROVALS.group("sent_or_failed")
    ):
        return False
    return permission_levels.permission(database, card.connection_id, action).level == (
        "always_allow"
    )


# The risk line of each kind of effect the floor keeps.
_KEPT_RISK: dict[KeptEffect, str] = {
    "access_change": CHANGES_ACCESS,
    "many_people": EMAILS_EVERYONE,
    "campaign_set_up": SETS_UP_A_CAMPAIGN,
    "permanent": CANT_BE_UNDONE,
}


def _floor_risk(card: Card) -> str | None:
    effect = kept_effect(card.kind, card.payload)
    return None if effect is None else _KEPT_RISK[effect]


def _call_risk(payload: JsonObject) -> str | None:
    """The risk line of the call an Auto Review card holds (its `tool`, `arguments` and `context`),
    read as the floor reads that tool's own card: a raw request runs exactly as written, and a write
    or app change the floor keeps says what keeps it when it stands out (a delete for good or a
    replace can't be undone; an access change changes who can see the user's files; a move to the
    Trash, which gives it back, says nothing). Any other call Auto Review checks is clear of the
    floor by then, the floor keeping or refusing the rest first (`action_decision.edits`,
    `action_decision.sends`, `floor.command_clear`), or acts on the cloud computer, Atlas's own
    workspace."""
    tool = current_name(str(payload.get("tool") or ""))
    if tool in RAW_REQUESTS:
        return RAW_REQUEST
    if effects(tool).review == "card" or tool == "RunAppAction":
        effect = kept_effect("tool.action", payload)
        return None if effect is None else _KEPT_RISK[effect]
    return None


def _has_rule(card: Card) -> bool:
    rule = card.payload.get("rule")
    return isinstance(rule, str) and bool(rule.strip())


def _auto_review_title(card: Card, _view: ApprovalCard, _does: str) -> str:
    return auto_review_title(card)


def _save_rule(database: sqlite3.Connection, card: Card, now: float) -> None:
    auto_review_cards.save_rule(database, card, now=now)


def _rule_kept(_view: ApprovalCard) -> str:
    return ADDED_RULE


def _auto_review_risk(card: Card) -> str | None:
    return _call_risk(card.payload)


def _starts_at_once(_card: Card) -> str | None:
    return STARTS_AT_ONCE


def _runs_as_written(_card: Card) -> str | None:
    return RAW_REQUEST


# A card holding one action the user's permission level held: a question naming the app
# and the change, Deny, and Allow once beside Always allow, which switches the account's action.
HELD = KindPolicy(
    title=lambda _card, view, does: permission_title(view, does),
    yes=YesWords(beside_always=ALLOW_ONCE),
    no=DENY,
    offers_always=_level_offered,
    check_always=_check_level_always,
    always_allow=_level_always,
    always_allowed=_level_always_allowed,
    always_kept=_level_kept,
    risk=_floor_risk,
)
AUTO_REVIEW = replace(
    HELD,
    title=_auto_review_title,
    offers_always=_has_rule,
    check_always=auto_review_cards.check_rule_to_save,
    always_allow=_save_rule,
    always_kept=_rule_kept,
    risk=_auto_review_risk,
)
# Asking to use an app on the user's computer changes nothing by itself, so it has no risk;
# its Allow lasts the request.
MAC_APP = KindPolicy(
    title=lambda card, _view, _does: mac_app_permission.title(
        str(card.payload["app"]), card.payload.get("platform", "macos")
    ),
    yes=YesWords(beside_always=ALLOW),
    no=DONT_ALLOW,
    offers_always=lambda _card: True,
    always_allow=lambda database, card, now: mac_app_cards.always_allow(database, card, now=now),
    always_allowed=lambda _database, card: mac_app_cards.always_allowed(card),
)
LAUNCH = replace(HELD, risk=_starts_at_once)
REQUEST = replace(HELD, risk=_runs_as_written)
# An offer ("Add rule?", "Save as a skill?", a Lessons offer) is no held action: it keeps its own
# title and yes, and its no is Not now.
OFFER = KindPolicy(no=rule_changes.NOT_NOW)
# A text keeps its own title and keys, its Always allow naming its one person.
TEXT = KindPolicy(
    offers_always=text_always.offers,
    always_allow=lambda database, card, now: text_always.always_allow(database, card, now=now),
)
# Any other card reads as its own and takes no Always allow.
OWN = KindPolicy()
