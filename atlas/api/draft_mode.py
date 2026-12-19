"""What a card reaching people shows of how it goes out: draft or send, and its rule offers."""

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.api.contracts.approvals import PauseSource
from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.store import (
    action_permissions,
    auto_review_blocks,
    auto_review_rules,
    draft_rule_choices,
    permission_levels,
    text_allowances,
)
from atlas.store.approvals import Card
from atlas.store.auto_review_blocks import FLOOR_HELD, Block
from atlas.store.auto_review_rules import AutoReviewRule
from atlas.store.card_recipients import recipients
from atlas.store.db import transaction
from atlas.store.lifecycles import APPROVALS
from atlas.tools.action_decision.floor import MANY_PEOPLE
from atlas.tools.action_decision.send_rules import conversation, send_rule, slack_place
from atlas.tools.action_decision.sends import draft_sends

type DraftMode = Literal["draft", "send"]
type PermissionOf = Callable[[str, str], permission_levels.ActionPermission]

# Allow these recipients sent with a card that offers no rule for them.
NO_RULE_TO_ALLOW = "Only an email or Slack draft card can allow its recipients."


@dataclass(frozen=True)
class DraftBatch:
    """Preloaded per-batch state for `draft_fields`, `paused_by_rule` and `pause_source`."""

    blocks: dict[str, Block]
    draft_rule_outcomes: dict[str, draft_rule_choices.RuleOutcome]
    allowed_recipient_outcomes: dict[str, text_allowances.ChoiceOutcome]
    allow_rules: tuple[AutoReviewRule, ...] | None
    permission_of: PermissionOf


def load_batch(
    database: sqlite3.Connection,
    cards: Sequence[Card],
    *,
    permission_of: PermissionOf | None = None,
) -> DraftBatch:
    """Batch-load auto_review_blocks, rule/recipient outcomes, and cached permissions."""
    card_ids = [card.id for card in cards]
    blocks = auto_review_blocks.of_cards(database, card_ids)
    draft_outcomes: dict[str, draft_rule_choices.RuleOutcome] = {}
    recipient_outcomes: dict[str, text_allowances.ChoiceOutcome] = {}
    for start in range(0, len(card_ids), 500):
        chunk = card_ids[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for cid, outcome in database.execute(
            f"SELECT card_id, outcome FROM draft_rule_choices WHERE card_id IN ({marks})", chunk
        ):
            draft_outcomes[str(cid)] = outcome
        for cid, outcome in database.execute(
            f"SELECT card_id, outcome FROM allowed_recipient_choices WHERE card_id IN ({marks})",
            chunk,
        ):
            recipient_outcomes[str(cid)] = outcome
    if permission_of is None:
        cache: dict[tuple[str, str], permission_levels.ActionPermission] = {}

        def _perm(connection_id: str, action: str) -> permission_levels.ActionPermission:
            key = (connection_id, action)
            if key not in cache:
                cache[key] = permission_levels.permission(database, connection_id, action)
            return cache[key]

        permission_of = _perm
    sends = draft_sends()
    needs_rules = any(card.kind in sends and card.connection_id is not None for card in cards)
    allow_rules = (
        auto_review_rules.auto_review_rules(database).allow_automatically if needs_rules else None
    )
    return DraftBatch(blocks, draft_outcomes, recipient_outcomes, allow_rules, permission_of)


def _rule_allowed(
    database: sqlite3.Connection,
    rule: str,
    *,
    conv: str | None,
    batch: DraftBatch | None,
) -> bool:
    if batch is None or batch.allow_rules is None:
        return auto_review_rules.allows(database, rule, conversation=conv)
    words = " ".join(rule.split()).casefold()
    return any(
        each.text.casefold() == words and (conv is None or each.conversation == conv)
        for each in batch.allow_rules
    )


def draft_fields(
    database: sqlite3.Connection, card: Card, *, batch: DraftBatch | None = None
) -> dict[str, object]:
    """The card view's `draft_mode`, `draft_rule`, `draft_rule_saved`, `draft_rule_outcome`,
    `allowed_recipient_outcome` and `auto_review_reason` for `card`."""
    mode = _mode(database, card, batch=batch)
    rule = send_rule(card) if mode == "draft" else None
    block = (
        batch.blocks.get(card.id)
        if batch is not None
        else auto_review_blocks.of_card(database, card.id)
    )
    return {
        "draft_mode": mode,
        "draft_rule": rule,
        "draft_rule_saved": rule is not None
        and _rule_allowed(database, rule, conv=conversation(card), batch=batch),
        "draft_rule_outcome": (
            batch.draft_rule_outcomes.get(card.id)
            if batch is not None
            else draft_rule_choices.outcome(database, card.id)
        ),
        "allowed_recipient_outcome": (
            batch.allowed_recipient_outcomes.get(card.id)
            if batch is not None
            else text_allowances.outcome(database, card.id)
        ),
        "auto_review_reason": block.reason if block and card.kind != AUTO_REVIEW_CARD else None,
    }


def paused_by_rule(
    database: sqlite3.Connection, card: Card, *, batch: DraftBatch | None = None
) -> str | None:
    """The user's Ask first rule, as saved, that paused `card`'s action (the card's "Paused by your
    Ask first rule"); None when nothing did, or Auto Review stopped it on its own."""
    block = (
        batch.blocks.get(card.id)
        if batch is not None
        else auto_review_blocks.of_card(database, card.id)
    )
    rule: object = block.verdict.get("paused_by_rule") if block else None
    return rule if isinstance(rule, str) else None


def pause_source(
    database: sqlite3.Connection, card: Card, *, batch: DraftBatch | None = None
) -> PauseSource | None:
    """Why `card` paused for user approval: an Ask first rule, a Needs approval setting, Atlas's
    safety floor, or Auto Review; None when not applicable."""
    block = (
        batch.blocks.get(card.id)
        if batch is not None
        else auto_review_blocks.of_card(database, card.id)
    )
    if block is not None:
        if isinstance(block.verdict.get("paused_by_rule"), str):
            return "ask_first_rule"
        return "safety_floor" if block.verdict.get("decision") == FLOOR_HELD else "auto_review"
    if card.connection_id is not None and (action := action_permissions.action_of(card)):
        perm = (
            batch.permission_of(card.connection_id, action)
            if batch is not None
            else permission_levels.permission(database, card.connection_id, action)
        )
        if perm.level == "needs_approval":
            return "needs_approval"
    return None


def drafts_off(database: sqlite3.Connection, card: Card, *, now: float) -> None:
    """Send without a draft from now on: Drafts off for the account's sends `card` is one of.
    Raises ValueError for a card that isn't an email or Slack draft card with an account, and
    AccountGone, saying how to connect it again, when that account isn't connected any more."""
    action = draft_sends().get(card.kind)
    if action is None or card.connection_id is None:
        raise ValueError("Only an email or Slack draft card can turn its account's drafts off.")
    permission_levels.check_connected(database, card.connection_id, card.account)
    permission_levels.set_permission(database, card.connection_id, action, drafts_off=True, now=now)


def save_send_rule(database: sqlite3.Connection, card: Card, *, now: float) -> AutoReviewRule:
    """The user's click on the draft card's rule: `send_rule(card)` kept in Allow automatically,
    saved from a draft card; the one already there when it is. The card still waits for Send.
    Raises ValueError for a card that offers none."""
    rule = send_rule(card) if _mode(database, card) == "draft" else None
    if rule is None:
        raise ValueError("Only an email or Slack draft card can save a rule for its recipients.")
    return auto_review_rules.add_rule(
        database,
        rule,
        "allow_automatically",
        "draft_card",
        now=now,
        conversation=conversation(card),
    )


def send_rule_to_carry(
    database: sqlite3.Connection, card: Card, *, now: float | None = None
) -> str:
    """The rule Allow these recipients carries with the user's Send on `card` as it goes (its
    edits in its payload): the one for exactly who it goes to, kept until the send settles
    (`draft_rule_choices`, `settle_send_rule`). Raises ValueError for a card that offers none, or
    whose rule finds Allow automatically full."""
    rule = offered_send_rule(database, card)
    if rule is None:
        raise ValueError(NO_RULE_TO_ALLOW)
    auto_review_rules.check_room(database, rule, conversation=conversation(card), now=now)
    return rule


def offered_send_rule(database: sqlite3.Connection, card: Card) -> str | None:
    """The rule a draft card offers for exactly its recipients (`send_rule`) while its account's
    sends wait on their draft card; None otherwise. The one sentence the card shows, a Send
    carries and Allow automatically keeps."""
    return send_rule(card) if _mode(database, card) == "draft" else None


def settle_send_rule(database: sqlite3.Connection, card: Card, *, now: float) -> bool:
    """Once `card`'s send settled, the rule its Send carried: added to Allow automatically when it
    went ("added"; "not_saved" when the list filled meanwhile), dropped when it didn't
    ("not_sent"). True when this settled it; nothing while the send still goes, for a card that
    carried none, or one already settled."""
    if card.kind not in draft_sends() or card.status in APPROVALS.group("in_play"):
        return False
    with transaction(database):
        rule = draft_rule_choices.on_send(database, card.id)
        if rule is None:
            return False
        if card.status != "sent":
            return draft_rule_choices.settle(database, card.id, "not_sent")
        try:
            auto_review_rules.add_rule(
                database,
                rule,
                "allow_automatically",
                "draft_card",
                now=now,
                conversation=conversation(card),
            )
        except ValueError:
            return draft_rule_choices.settle(database, card.id, "not_saved")
        return draft_rule_choices.settle(database, card.id, "added")


def why_no_send_rule(card: Card) -> str | None:
    """Why `send_rule` names no rule for an email or Slack draft card's recipients, in a few of
    the user's words: "no one to name", "more than 10 people". None when it names one, or for any
    other card."""
    if card.kind == "email.send":
        reached = recipients(card.kind, card.payload)
        if not reached:
            return "no one to name"
        return f"more than {MANY_PEOPLE} people" if len(reached) > MANY_PEOPLE else None
    if card.kind == "slack.send" and not slack_place(card.payload):
        return "no one to name"
    return None


def _mode(
    database: sqlite3.Connection, card: Card, *, batch: DraftBatch | None = None
) -> DraftMode | None:
    action = draft_sends().get(card.kind)
    if action is None or card.connection_id is None:
        return None
    off = (
        batch.permission_of(card.connection_id, action).drafts_off
        if batch is not None
        else permission_levels.drafts_off(database, card.connection_id, action)
    )
    return "send" if off else "draft"
