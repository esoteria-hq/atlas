"""The Allow automatically rule for sends to exactly a draft card's recipients, in the user's
words ("Send emails from sam@acme.com to dana@acme.com without a draft card"): the one sentence a
draft card's menu offers and its Allow these recipients carries (`api.draft_mode`), and a Lessons
offer's yes saves (`api.lessons_review_offers`); and whether the user's rules of that shape cover
every recipient of a draft card (`covered`), which lets a draft of Atlas's own work go as its
direct send would (`sends.goes_now`). A Slack rule's words name the conversation by its label,
which two people of one name share, so it covers only the conversation its card went to, kept
beside its words (`conversation`): a channel by its id, a DM or group DM by its people."""

import sqlite3
from typing import cast

from atlas.store import auto_review_rules
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_recipients import one_address, recipients
from atlas.tools.action_decision.floor import MANY_PEOPLE

# How a DM's or group DM's label starts (`connections.slack_searches`), left out of the rule,
# which names the people.
_DM_LABELS = ("Group DM with ", "DM with ")


def send_rule(card: Card) -> str | None:
    """The Allow automatically rule for sends like `card` to exactly its recipients, in the
    user's words: "Send emails from sam@acme.com to dana@acme.com without a draft card", "Send
    Slack messages from Esoteria to #deals without a draft card". None for a card that isn't an
    email or Slack draft card, or reaches nobody it can name, someone by no address (a name a
    mail service may widen to a list) or more people than the floor ever lets go with no card
    (`floor.MANY_PEOPLE`)."""
    if card.kind == "email.send":
        reached = recipients(card.kind, card.payload)
        if not reached or len(reached) > MANY_PEOPLE or not all(map(one_address, reached)):
            return None
        return _email_rule(card.account, reached)
    if card.kind == "slack.send":
        where = slack_place(card.payload)
        if not where:
            return None
        return f"Send Slack messages from {card.account} to {where} without a draft card"
    return None


def covered(database: sqlite3.Connection, card: Card) -> bool:
    """Whether the user's Allow automatically rules cover every recipient of `card`, an email or
    Slack draft card: the rule for exactly its recipients, or for an email, one for each person
    alone; for a Slack message, the rule saved for exactly its conversation (`conversation`). A
    rule naming other people, the same people from another account, or a Slack conversation it
    wasn't saved for (a rule typed in Settings, or kept before rules kept theirs) covers nothing
    here."""
    exact = send_rule(card)
    if exact is None:
        return False
    if card.kind == "slack.send":
        where = conversation(card)
        return where is not None and auto_review_rules.allows(database, exact, conversation=where)
    if auto_review_rules.allows(database, exact):
        return True
    reached = recipients(card.kind, card.payload) if card.kind == "email.send" else []
    return len(reached) > 1 and all(
        auto_review_rules.allows(database, _email_rule(card.account, [person]))
        for person in reached
    )


def conversation(card: Card) -> str | None:
    """The Slack conversation a `slack.send` card goes to, as a rule saved from it keeps it: for
    a DM or group DM, its people's member ids ("U1,U2"), opened or not, since the first message
    opens it after Approve (`connections.slack_sends`) and the next names the DM's own id; else
    its channel's id (also an open DM's on a card from before its people were kept). None for any
    other card, and one that names neither."""
    if card.kind != "slack.send":
        return None
    people: object = card.payload.get("dm_members") or card.payload.get("open_with")
    members = (
        sorted(str(each) for each in cast(list[object], people)) if isinstance(people, list) else []
    )
    if members:
        return ",".join(members)
    destination: object = card.payload.get("destination")
    channel: object = (
        cast(JsonObject, destination).get("channel_id") if isinstance(destination, dict) else None
    )
    return channel if isinstance(channel, str) and channel else None


def slack_place(payload: JsonObject) -> str:
    """The channel ("#deals") or the people of a DM ("Priya Rao") the message goes to."""
    destination: object = payload.get("destination")
    if not isinstance(destination, dict):
        return ""
    label: object = cast(JsonObject, destination).get("label")
    if not isinstance(label, str):
        return ""
    for start in _DM_LABELS:
        if label.startswith(start):
            return label.removeprefix(start).strip()
    return label.strip()


def _email_rule(account: str, people: list[str]) -> str:
    return f"Send emails from {account} to {_and(people)} without a draft card"


def _and(words: list[str]) -> str:
    """ "a", "a and b", "a, b and c"."""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
