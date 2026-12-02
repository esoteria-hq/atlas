"""`ProposeRuleChange` (chat and Compose only, since a rule comes only from the user's own words):
reads the user's Auto Review rules, or offers one change to them on an "Add rule?", "Update rule?"
or "Remove rule?" card (`rule.change`, Grok's ProposeRuleChange) with the exact sentence and its
list. It never writes the rules: the user's click on the card does (`approvals.rule_changes`).
The card is the whole ask, as Grok Bot's is: a call that made one ends the turn with nothing said
of it, and the user's press wakes Atlas in the chat to confirm in a line (`api/chat_wakes`)."""

import json
import re

from atlas.approvals import rule_changes
from atlas.approvals.rule_changes import LISTS
from atlas.store import auto_review_rules as rules
from atlas.tools.arguments import text
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import FinishedCall, JsonObject, ToolContext, register, tool_error

# One sentence, or a short paragraph at most, as Settings takes it.
_MOST_CHARS = 1000


def rule_propose(args: JsonObject, context: ToolContext) -> str:
    kept = rules.auto_review_rules(context.database)
    action = args.get("action")
    if action == "read":
        return json.dumps(
            {**_listed(kept), "message": "The user's Auto Review rules, oldest first."},
            ensure_ascii=False,
        )
    if action not in ("add", "update", "remove"):
        return tool_error("action is read, add, update or remove.")
    rule = None
    if action != "add":
        rule = next(
            (each for each in _every(kept) if each.id == text(args, "rule_id")),
            None,
        )
        if rule is None:
            return tool_error(
                "No rule of the user's has that rule_id: choose the one they mean from these.",
                **_listed(kept),
            )
    if action == "remove" and rule is not None:
        sentence, kind = rule.text, rule.kind
    else:
        sentence = re.sub(r"\s+", " ", text(args, "sentence") or "").strip()
        kind = args.get("list")
        if not sentence or kind not in LISTS:
            return tool_error(
                "Give the rule's exact sentence and its list: allow_automatically or ask_first."
            )
        if len(sentence) > _MOST_CHARS:
            return tool_error(f"A rule is one sentence, at most {_MOST_CHARS} characters.")
    if action == "add" and any(each.text == sentence for each in _in(kept, kind)):
        return json.dumps(
            {"message": f"That is already a rule in {LISTS[kind]}: no card was made."},
            ensure_ascii=False,
        )
    if rule is not None and action == "update" and (rule.text, rule.kind) == (sentence, kind):
        return json.dumps(
            {"message": "That rule already reads so: no card was made."}, ensure_ascii=False
        )
    joining = action == "add" or (rule is not None and action == "update" and rule.kind != kind)
    if joining and len(_in(kept, kind)) >= rules.MOST_RULES:
        # Grok Bot's words when no rule can make room.
        return tool_error(
            f"No card was shown: the user already has {rules.MOST_RULES} {LISTS[kind]} rules,"
            " the most there can be. Ask which one to remove or reword first.",
            **_listed(kept),
        )
    card = rule_changes.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        action=action,
        text=sentence,
        kind=kind,
        now=context.clock().timestamp(),
        rule=rule,
    )
    message = (
        f"Proposed: {card.summary}. The card in the chat is the whole ask: send no message"
        f" describing it. Nothing is saved until the user presses {rule_changes.YES[action]};"
        " their press, or Not now, wakes you here to confirm in a line."
    )
    return proposes(
        ProposedCard(card.id),
        json.dumps({"message": message, "approval_id": card.id}, ensure_ascii=False),
    )


def _every(kept: rules.AutoReviewRules) -> tuple[rules.AutoReviewRule, ...]:
    return (*kept.allow_automatically, *kept.ask_first)


def _in(kept: rules.AutoReviewRules, kind: rules.RuleKind) -> tuple[rules.AutoReviewRule, ...]:
    return kept.allow_automatically if kind == "allow_automatically" else kept.ask_first


def _listed(kept: rules.AutoReviewRules) -> JsonObject:
    return {
        kind: [{"rule_id": rule.id, "sentence": rule.text} for rule in _in(kept, kind)]
        for kind in LISTS
    }


_SCHEMA: JsonObject = {
    "description": (
        "Offer the user one change to their Auto Review rules on a card, which saves it only"
        " when they press it; or read the rules (action read). A rule is one sentence of the"
        " user's in a list: allow_automatically (what Atlas may do without asking, such as 'Send"
        " my follow-up emails without asking') or ask_first (what always waits for them, such as"
        " 'Always ask before anything goes to a client'); ask_first wins when both match. Offer"
        " add when the user states a lasting rule about what Atlas may do on its own ('from now"
        " on…', 'always…', 'never ask me before…'), with the closest exact sentence to their"
        " words. Not for a one-off ('send this one', 'just handle it'): that is not a rule. When"
        " they want a rule stopped or changed, read the rules and offer remove or update for the"
        " matching one by its rule_id. read returns both lists, each rule with its rule_id; a"
        " change returns the card's approval_id. A change puts the card, showing the sentence and"
        " its list, in the chat and ends your turn. Only the user's press changes a rule, so send"
        " no message describing the card; their press, or Not now, wakes you to confirm in a"
        " line."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["read", "add", "update", "remove"],
                "description": (
                    "Required. read the rules, or add, update or remove"
                    " one on a card the user presses."
                ),
            },
            "sentence": {
                "type": "string",
                "description": "add or update: the rule, one sentence close to the user's words.",
            },
            "list": {
                "type": "string",
                "enum": list(LISTS),
                "description": "add or update: the list it goes in.",
            },
            "rule_id": {
                "type": "string",
                "description": "update or remove: the kept rule's id, from action read.",
            },
        },
        "required": ["action"],
    },
}


def _made_a_card(call: FinishedCall) -> bool:
    """A call that put a card in the chat ends the turn; a read, or a change that made no card,
    carries it on."""
    return call.ok and "approval_id" in call.result


register(
    "ProposeRuleChange",
    _SCHEMA,
    rule_propose,
    ends_run=_made_a_card,
    namespace="atlas",
    step=("prepare", "a rule for you to confirm"),
)
