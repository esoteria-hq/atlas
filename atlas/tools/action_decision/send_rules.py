"""The Allow automatically rule for sends to exactly a draft card's recipients, in the user's words
("Send emails from sam@acme.com to dana@acme.com without a draft card")."""

import re
import sqlite3
from typing import cast

from atlas.store import auto_review_rules
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_recipients import one_address, recipients
from atlas.tools.action_decision.floor import MANY_PEOPLE

_DM_LABELS = ("Group DM with ", "DM with ")


def send_rule(card: Card) -> str | None:
    """The Allow automatically rule for sends like `card` to exactly its recipients, in the user's
    words: "Send emails from sam@acme.com to dana@acme.com without a draft card", "Send Slack
    messages from Esoteria to #deals without a draft card". None for a card that isn't an email or
    Slack draft card, or reaches nobody it can name, someone by no address (a name a mail service
    may widen to a list) or more people than the floor ever lets go with no card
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
    alone or a matching `@domain.tld` pattern rule (never overriding Ask first or `MANY_PEOPLE`);
    for a Slack message, the rule saved for exactly its conversation (`conversation`)."""
    exact = send_rule(card)
    if exact is None:
        return False
    if card.kind == "slack.send":
        where = conversation(card)
        return where is not None and auto_review_rules.allows(database, exact, conversation=where)
    reached = recipients(card.kind, card.payload) if card.kind == "email.send" else []
    rules = auto_review_rules.auto_review_rules(database)
    if _asked_first(rules.ask_first, reached):
        return False
    if auto_review_rules.allows(database, exact):
        return True
    domains = _allowed_domains(rules.allow_automatically, card.account)
    return bool(reached) and all(
        auto_review_rules.allows(database, _email_rule(card.account, [person]))
        or _domain_of(person) in domains
        for person in reached
    )


_DOMAIN_PATTERN = re.compile(r"(?<![\w.+-])@([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b", re.IGNORECASE)
_FROM_ACCOUNT = re.compile(r"\bfrom\s+([^\s,;]+@[^\s,;]+)", re.IGNORECASE)


def _domain_of(address: str) -> str:
    return address.rsplit("@", 1)[-1].strip().casefold()


def _allowed_domains(rules: tuple[auto_review_rules.AutoReviewRule, ...], account: str) -> set[str]:
    allowed: set[str] = set()
    for rule in rules:
        from_match = _FROM_ACCOUNT.search(rule.text)
        if from_match and from_match.group(1).casefold() != account.casefold():
            continue
        for match in _DOMAIN_PATTERN.finditer(rule.text):
            allowed.add(match.group(1).casefold())
    return allowed


def _asked_first(rules: tuple[auto_review_rules.AutoReviewRule, ...], reached: list[str]) -> bool:
    if not rules or not reached:
        return False
    addresses = {person.casefold() for person in reached}
    domains = {_domain_of(person) for person in reached}
    for rule in rules:
        lower = rule.text.casefold()
        if any(addr in lower for addr in addresses):
            return True
        if any(
            match.group(1).casefold() in domains for match in _DOMAIN_PATTERN.finditer(rule.text)
        ):
            return True
    return False


def conversation(card: Card) -> str | None:
    """The Slack conversation a `slack.send` card goes to, as a rule saved from it keeps it: for a
    DM or group DM, its people's member ids ("U1,U2"), opened or not, since the first message opens
    it after Approve (`connections.slack_sends`) and the next names the DM's own id; else its
    channel's id (also an open DM's on a card from before its people were kept)."""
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
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
