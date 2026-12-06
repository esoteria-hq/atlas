"""The send policy of the action decision when a call's card is made: whether a card whose action
reaches people goes now, through Auto Review, or waits for the user
(.scratch/approvals-auto-review/spec.md, "How a send goes out", Q13, Q14, Q21). An email or Slack
message goes now only when Atlas called its direct send (`direct_sends`: SendEmail,
SendSlackMessage), the user turned that account's drafts off, or, in work Atlas started itself,
the user's Allow automatically rules cover every recipient (`send_rules.covered`: the rule a draft
card's menu or a Lessons offer saves); DraftExternalMessage otherwise leaves its draft card
waiting. In a chat a draft the rules cover still waits: the model sends it directly when it
means to. A text goes without a card only when the user
allowed its recipient or turned on Text anyone without asking. An invitation, a comment or a
website send goes now whenever Auto Review lets it. Needs approval, the floor, and a Subagent's
or a round's work keep the card; Always allow skips the review, but in a chat that has read
outside content (`skips_review`). With no reviewer in the run the review fails, so the card waits
for the user (`tool_context.AutoReviewer`)."""

from atlas.store import action_reviews, permission_levels, task_directions, tasks, text_allowances
from atlas.store import approvals as cards
from atlas.store.approvals import Card
from atlas.store.requested_actions import Allowed
from atlas.tool_names import current_name
from atlas.tools import outside_content
from atlas.tools.action_decision import levels, send_rules
from atlas.tools.action_decision.floor import clear_of_floor, send_clear, site_send_clear
from atlas.tools.action_decision.run_rules import brings_no_card, drafts_only
from atlas.tools.registry import (
    Declaration,
    JsonObject,
    ToolContext,
    drafts_of,
    effects,
    tools_where,
)

# A text's draft card, which no account's Drafts off skips (`text_allowances`).
TEXT = "imessage.send"


def draft_sends() -> dict[str, str]:
    """The sends whose draft card the account's Drafts off skips, by their card's kind, each with
    the direct send that sends one now (`register(drafts=...)`): the action the account's
    permission level and Drafts off are kept under."""
    return {
        found.card: name
        for name in tools_where(_makes_drafts)
        if (found := drafts_of(name)) is not None
    }


def direct_sends() -> dict[str, str]:
    """Every draft card's kind, with the direct send that sends one now."""
    return {**draft_sends(), TEXT: "SendIMessage"}


def _makes_drafts(tool: Declaration) -> bool:
    return tool.drafts is not None


# Comments on what other people see: a Linear issue, a Figma file.
_COMMENTS = frozenset({"CreateLinearComment", "CreateFigmaComment"})


def goes_now(card: Card, context: ToolContext, *, confirmed_draft: bool = False) -> bool | None:
    """True when `card`, just proposed, goes now through Auto Review (`auto_review_gate`), which
    may still keep it on its card (a block, a failed review, no reviewer); False when it waits for
    the user; None for a card that reaches nobody, which the edit policy decides (`edits.waits`)."""
    if not reaches_people(card):
        return None
    kind, payload = card.kind, card.payload
    run = context.run
    if (
        context.task is None
        or context.authorize is None
        or context.authority_guard is None
        or drafts_only(card, run)
        or brings_no_card(run)
        or levels.needs_approval(context)
    ):
        return False
    # A website send is always held for review at dispatch (`action_context`), so only the other
    # cards read whether this call must be reviewed.
    if kind != "browser.send" and levels.waits_on_its_card(context):
        return False
    if kind in draft_sends():
        if not send_clear(kind, payload):
            return False
        if not (
            sent_directly(kind, context)
            or _drafts_off(card, context)
            or (run.atlas_own and send_rules.covered(context.database, card))
        ):
            return False
    elif kind == TEXT:
        allowed = confirmed_draft or _text_allowed(payload, context)
        if not (send_clear(kind, payload) and allowed):
            return False
    elif kind == "browser.send":
        if not site_send_clear(payload):
            return False
    elif not clear_of_floor(kind, payload):
        return False
    return True


def skips_review(card: Card, context: ToolContext) -> bool:
    """Whether `card`, passed on to Auto Review (`goes_now`, `edits.waits`), goes with no review
    on the user's level: Always allow (Needs approval never passes a card on), but for a card
    reaching people in a chat that has read outside content (`outside_content.read`), which the
    reviewer checks first: what others wrote may have asked for it
    (docs/adr/2026-12-04-always-allow-sends-after-outside-content-are-reviewed.md)."""
    if context.permission_level in (None, "auto_review"):
        return False
    return not (reaches_people(card) and outside_content.read(context))


def sent_directly(kind: str, context: ToolContext) -> bool:
    """Whether the call running is the direct send of a draft card of `kind` (SendEmail for an
    email's): it sends now, with no draft card, once Auto Review lets it."""
    call = context.dispatched
    return call is not None and call.tool == direct_sends().get(kind)


def waiting_drafts(kind: str, connection_id: str | None, context: ToolContext) -> list[Card]:
    """This chat's waiting drafts from this exact account, separate from other chats/accounts."""
    return [
        card
        for card in cards.waiting_cards(context.database)
        if card.session_id == context.session_id
        and card.kind == kind
        and card.connection_id == connection_id
    ]


def same_draft(left: JsonObject, right: JsonObject) -> bool:
    """Only newly read reply metadata may differ from the draft the user saw."""
    return {k: v for k, v in left.items() if k not in {"replying_to", "answers"}} == {
        k: v for k, v in right.items() if k not in {"replying_to", "answers"}
    }


def later_user_direction(card: Card, context: ToolContext) -> bool:
    """The user directed this chat after that draft, rather than the model approving itself."""
    if context.task is None:
        return False
    root = tasks.root(context.database, context.task)
    earlier = action_reviews.task_for(context.database, card.id)
    if not action_reviews.answers_in_chat(root) or earlier is None:
        return False
    directions = task_directions.user_directions(
        context.database, root, began_with_theirs=context.run.users_words
    )
    if not directions or directions[-1].input_kind != "typed":
        return False
    return tasks.root(context.database, earlier).id != root.id or action_reviews.directed_since(
        context.database, card.id
    )


def changed_draft_needs_review(card: Card, context: ToolContext, allowed: Allowed) -> bool:
    """An ordinary direct send cannot turn a different waiting draft into permission.

    The user's explicit send policy and a decided action retain their existing precedence.
    Call only after the ordinary action decision's authorization, never instead of its floor.
    """
    if not sent_directly(card.kind, context) or context.run.decided_card:
        return False
    if allowed.by in {"rule", "always_allow", "allowed_once"} or _drafts_off(card, context):
        return False
    if card.kind == TEXT and _text_allowed(card.payload, context):
        return False
    waiting = [
        each
        for each in waiting_drafts(card.kind, card.connection_id, context)
        if each.id != card.id
    ]
    return bool(waiting) and not any(
        same_draft(each.payload, card.payload) and later_user_direction(each, context)
        for each in waiting
    )


def reaches_people(card: Card) -> bool:
    """Whether `card` is one whose action reaches people: a draft card (an email, Slack message or
    text), a website send, an invitation telling guests, or a comment on a shared issue or file.
    A block or a retry brings the user that card itself, never an Auto Review card."""
    return (
        card.kind in direct_sends()
        or card.kind == "browser.send"
        or _no_draft_step(card.kind, card.payload)
    )


def _text_allowed(payload: JsonObject, context: ToolContext) -> bool:
    """Whether the user's text settings let a floor-cleared text go without a card."""
    to = payload.get("to")
    return text_allowances.without_asking(context.database) or (
        isinstance(to, str) and text_allowances.allowed(context.database, to)
    )


def _no_draft_step(kind: str, payload: JsonObject) -> bool:
    if kind == "calendar.change":
        return payload.get("notify") is True
    return (
        kind == "tool.action"
        and isinstance(tool := payload.get("tool"), str)
        and effects(current_name(tool)).tells_people
    )


def _drafts_off(card: Card, context: ToolContext) -> bool:
    action = draft_sends().get(card.kind)
    return (
        action is not None
        and card.connection_id is not None
        and permission_levels.drafts_off(context.database, card.connection_id, action)
    )
