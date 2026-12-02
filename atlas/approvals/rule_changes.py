"""An "Add rule?" card (`rule.change`, Grok's ProposeRuleChange): one Auto Review rule the user
said in chat, to add, update or remove, showing the exact sentence and its list. Proposing it
writes nothing; only the user's click on it does (`save`), through `store.auto_review_rules`,
a new rule saved from chat. It acts in no connection: the rules are Atlas's own."""

import sqlite3
from typing import Literal, cast

from atlas.connections.reach import Using
from atlas.store import approvals as cards
from atlas.store import auto_review_rules as rules
from atlas.store.approvals import Card, JsonObject
from atlas.store.db import transaction

type RuleAction = Literal["add", "update", "remove"]

LISTS = rules.LIST_NAMES
# What the card asks and what its yes does, by what it changes.
HEADINGS: dict[RuleAction, str] = {
    "add": "Add rule?",
    "update": "Update rule?",
    "remove": "Remove rule?",
}
YES: dict[RuleAction, str] = {"add": "Add rule", "update": "Update rule", "remove": "Remove rule"}
# Its no, Grok Bot's word: the user leaves their rules as they are.
NOT_NOW = "Not now"

GONE = "That rule is no longer in Settings, so nothing was changed."


def propose(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    action: RuleAction,
    text: str,
    kind: rules.RuleKind,
    now: float,
    rule: rules.AutoReviewRule | None = None,
) -> Card:
    """A pending card for the change; `rule` is the kept rule an update or remove changes, whose
    words and list a remove shows and an update shows as before."""
    payload: JsonObject = {
        "action": action,
        "text": text,
        "kind": kind,
        "rule_id": rule.id if rule else None,
        "before": {"text": rule.text, "kind": rule.kind} if rule and action == "update" else None,
    }
    return cards.create_card(
        database,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=None,
        account="Atlas",
        kind="rule.change",
        payload=payload,
        summary=summary(payload),
        now=now,
    )


def summary(payload: JsonObject) -> str:
    """One line: 'Add rule to Allow automatically: "Send my follow-ups without asking"'."""
    action = cast(RuleAction, payload["action"])
    where = LISTS[cast(rules.RuleKind, payload["kind"])]
    word = {"add": "Add rule to", "update": "Update rule in", "remove": "Remove rule from"}[action]
    return f'{word} {where}: "{payload["text"]}"'


def save(card: Card, using: Using) -> Card:
    """Make the change the user pressed and record how it ended, together: sent with the rule's
    id, or failed saying the rule an update or remove names is gone, or that its list filled up
    since the card was made."""
    with transaction(using.database):
        return _saved(card, using)


def _saved(card: Card, using: Using) -> Card:
    payload, database = card.payload, using.database
    action = cast(RuleAction, payload["action"])
    kind = cast(rules.RuleKind, payload["kind"])
    rule_id = str(payload.get("rule_id") or "")
    try:
        if action == "add":
            kept = rules.add_rule(
                database, str(payload["text"]), kind, "chat", now=using.clock().timestamp()
            )
            rule_id = kept.id
        elif action == "update":
            edited = rules.edit_rule(database, rule_id, str(payload["text"]), kind, "CHAT_REQUEST")
            if edited is None:
                return _finish(card, using, "failed", problem=GONE)
            rule_id = edited.id
    except rules.RulesFull as full:
        return _finish(card, using, "failed", problem=str(full))
    if action == "remove" and not rules.remove_rule(database, rule_id):
        return _finish(card, using, "failed", problem=GONE)
    return _finish(card, using, "sent", result_id=rule_id)


def _finish(
    card: Card,
    using: Using,
    status: Literal["sent", "failed"],
    *,
    result_id: str | None = None,
    problem: str | None = None,
) -> Card:
    finished = cards.finish(using.database, card.id, status, result_id=result_id, problem=problem)
    return finished or cards.find_card(using.database, card.id) or card
