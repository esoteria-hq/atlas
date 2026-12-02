"""Words that point at a card no tool made: a chat message saying "the card's below" with no card,
or a result card saying a comment "posts when you approve" with no approval card. Grok Bot shows a
card only when SendToUser lists the id a tool's result gave it this turn, and refuses an id no
tool gave (`unknownRenderCardError`,
~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/tools/send-message-tool.ts:300;
~/code/grok-re/system-prompt/cards/CARD-TYPES.md:161,166). Atlas's cards are made by the tool
that proposes them, so the check runs the other way: words that point at a card are refused
unless one of this turn's calls made a card, or one still waits on the user in that chat
(docs/adr/2026-11-07-words-about-a-card-need-a-card.md). A tool that made a card says so in Grok
Bot's words, with the card's id (`now_a_card`)."""

import json
import re
import sqlite3
from collections.abc import Callable, Sequence
from typing import cast

from atlas.card_kinds import in_family
from atlas.store import (
    action_reviews,
    approvals,
    connect_cards,
    mcp_app_cards,
    saved_login_rows,
    secret_requests,
    secure_forms,
    tasks,
)
from atlas.store.sessions import Message, active_messages
from atlas.store.tasks import Task
from atlas.tool_names import current_name

# Words that say a card is in front of the user, or that something waits on their yes or Send:
# a card, draft or button below or above, connecting an app below, a card here or up, one Atlas has
# put up, or the user's own card. Words about cards in general ("a draft card is…") and about a
# card that couldn't be made ("it can't sit as a card yet") say none of these, nor does a yes the
# user types ("once you say yes I'll write the real slides"), which answers a question in words.
_POINTS_AT_A_CARD = re.compile(
    r"\bcards?(?:'s|’s| is| are)?\s+(?:just\s+)?(?:below|above|up|ready|waiting|here)\b"
    r"|\b(?:draft|button|form)(?:'s|’s| is| are)?\s+(?:just\s+)?(?:below|above)\b"
    r"|\bconnect(?:ing)?\s+(?:[\w.-]+\s+){0,3}?(?:below|above)\b"
    r"|\bhere(?:'s|’s| is| are)\s+(?:a|the|your)\s+(?:[\w-]+\s+){0,2}?cards?\b"
    r"|\b(?:is|are)\s+(?:now\s+)?(?:up|ready|waiting)\s+(?:as|on)\s+an?\s+(?:[\w-]+\s+)?card\b"
    r"|\bI(?:'ve|’ve| have)\s+(?:put|made|drafted|set|raised|added|left|brought|pulled)\b"
    r"[^.!?\n]{0,50}\bcards?\b"
    r"|\b(?:your|this|that)\s+(?:draft|approval|connect)\s+cards?\b"
    r"|\b(?:when|once|after|as soon as|if)\s+you\s+(?:approve|allow)\b"
    r"|(?:^|[.!?]\s+)approve\s+(?:it|the|this|that)\b"
    r"|\b(?:waits?|waiting)\s+(?:for|on)\s+your\s+(?:approval|yes|go-ahead|ok|okay)\b",
    re.IGNORECASE | re.MULTILINE,
)

# Each store of a chat's cards, by the call that made the card.
_MADE_BY_CALL: tuple[Callable[[sqlite3.Connection, str, str], object], ...] = (
    lambda database, session, call: approvals.cards_of_call(database, session, call) or None,
    connect_cards.of_call,
    secure_forms.of_call,
    secret_requests.of_call,
    mcp_app_cards.of_call,
    saved_login_rows.of_call,
)
# Calls whose card lives in their own arguments: info cards under the reply.
_CARDS_IN_ARGUMENTS = frozenset({"ShowInfoCards"})

NO_CARD_HERE = (
    "content points at a card (one below, or one that waits on the user's yes or Send), but no "
    "tool made a card this turn and none waits on the user in this chat, so nothing was sent. A "
    "card shows only when its tool makes it: make it first (DraftExternalMessage for a message, "
    "AskToConnect for an app, the action's own tool for an approval), then send; or say the "
    "actual state without pointing at a card."
)

# A result card of Atlas's own work whose words point at an approval no tool of that work made.
NO_APPROVAL_CARD = (
    "The card's words point at something waiting on the user's yes or Send (a draft, a change "
    "that goes when they approve), but no approval card or question of this work waits, so "
    "nothing was published. Make that action's card first with its own tool (DraftExternalMessage "
    "for a message, the change's own tool, which holds it for the user's yes), then publish; or "
    "say what is actually prepared without pointing at a card."
)


# The cards that hold their turn while they wait on the user: an approval card (a held action) or a
# money card, Grok Bot's cards that pause its run until answered
# (~/code/grok-re/system-prompt/cards/CARD-TYPES.md:139). Nothing new with an effect starts
# meanwhile (`auto_review_gate.locked`), and nothing is said about them (`CARD_SPEAKS_FOR_ITSELF`).
_HOLD_THEIR_TURN = in_family("held_action", "payment")

# A message about a card that holds the turn (ticket 33: "waits on your OK to run", then "still
# waiting on your approval card", both in the turn that raised it).
CARD_SPEAKS_FOR_ITSELF = (
    "content talks about the card that waits on the user, so nothing was sent: the card is the "
    "whole ask and says what it does, and nothing is said about it while it waits. Send only "
    "other news, or end your turn now with no message; their answer on the card wakes you with "
    "what it did."
)


def holds_the_turn(database: sqlite3.Connection, task: Task) -> bool:
    """Whether an approval or money card raised in `task`'s turn still waits on the user: its
    own, or one of its family's (a Subagent's card holds its parent, and the parent's its
    Subagents). A card an earlier turn left holds nothing: the user's new message moved on."""
    turn = tasks.root(database, task)
    return any(
        action_reviews.locks_turn(database, each.id, kinds=_HOLD_THEIR_TURN)
        for each in tasks.with_subagents(database, turn.id)
    )


def now_a_card(what: str, card_id: str, *, in_chat: bool = True) -> str:
    """What a tool that just made a card tells the model, in Grok Bot's words ("Draft email … is
    now an editable card in the chat (id: {id})",
    ~/code/grok-re/system-prompt/cards/CARD-STATES-AND-RELIABILITY.md:351): what the card is,
    where it shows (a chat, or Needs you for work nobody is watching) and its id."""
    where = "in the chat" if in_chat else "on Needs you"
    return f"{what} is now a card {where} (id: {card_id})."


def waits_on_its_card(database: sqlite3.Connection, session_id: str, call_id: str) -> bool:
    """Whether the call made an approval card that still waits on the user: the card is the ask,
    so it answers the turn as a message does (Grok Bot's "send no message describing the
    card")."""
    return any(
        card.status == "pending" for card in approvals.cards_of_call(database, session_id, call_id)
    )


def points_at_a_card(*texts: str) -> bool:
    """Whether any of `texts` says a card is in front of the user or that something waits on
    their yes or Send."""
    return any(_POINTS_AT_A_CARD.search(text) for text in texts if text)


def card_in_the_chat(database: sqlite3.Connection, session_id: str) -> bool:
    """Whether a call of the chat's current turn (since the user's last message) made a card, or
    one of the chat's approval or Connect cards still waits on the user."""
    if any(card.status == "pending" for card in approvals.cards_of_session(database, session_id)):
        return True
    if any(card.state == "waiting" for card in connect_cards.of_session(database, session_id)):
        return True
    turn = _turn(active_messages(database, session_id))
    failed = {m.tool_call_id for m in turn if m.role == "tool" and _failed(m.content)}
    for message in turn:
        for call in message.tool_calls:
            if call.call_id in failed:
                continue
            if current_name(call.name) in _CARDS_IN_ARGUMENTS:
                return True
            if any(made(database, session_id, call.call_id) for made in _MADE_BY_CALL):
                return True
    return False


def _turn(history: Sequence[Message]) -> Sequence[Message]:
    users = [index for index, message in enumerate(history) if message.role == "user"]
    return history[users[-1] + 1 :] if users else history


def _failed(content: str) -> bool:
    try:
        output: object = json.loads(content)
    except ValueError:
        return False
    return isinstance(output, dict) and "error" in cast(dict[str, object], output)
