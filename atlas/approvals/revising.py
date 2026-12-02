"""A waiting card changed in the rep's words ("make it shorter", "say Thursday instead"): which of
its fields words may rewrite, the change kept as an edit checked exactly as one made in the editor
(`approvals.edited`), the card still waiting, never sent, and Undo putting back the version before.
Who it reaches (recipients, guests) and what a card does are never rewritten from words. A Sales
quote's words change only its plan, which Atlas prices afresh into a new revision
(`sales_quotes.requoted`), its Atlas mailboxes as `mailbox_quotes.for_revision` priced them; a
renewal quote's words change only its months (`mailbox_renewals.revised`).
"""

import sqlite3
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from atlas import config
from atlas.approvals import app_spends, card_summaries, mailbox_renewals, sales_quotes
from atlas.approvals.approvals import (
    CardRefused,
    already_decided,
    check_revision,
    edited,
    waiting_card,
)
from atlas.card_kinds import facts
from atlas.connections import slack_sends
from atlas.store import approvals as cards
from atlas.store import atlas_balance
from atlas.store.approvals import Card, JsonObject

# A field's value as the rep reads it: words, a count, or words by label (a web page's fields).
type FieldValue = str | int | dict[str, str]

NOT_IN_WORDS = "Atlas can't change this card in words: ask Atlas for a new one."
UNUSABLE = "Atlas couldn't make that change. The draft is as it was: try saying it another way."
UNCHANGED = "Atlas didn't find anything to change for that. The draft is as it was."
NOTHING_TO_UNDO = "There's no change in words to undo on this card."


def revisable(card: Card) -> dict[str, FieldValue]:
    """The card's fields words may rewrite, as the rep reads them. Raises CardRefused when it has
    none (a launch, a money-app change, an app action, an invite being answered or cancelled)."""
    payload = card.payload
    match card.kind:
        case "email.send":
            fields: dict[str, FieldValue] = {
                "subject": str(payload["subject"]),
                "body": str(payload["body"]),
            }
        case "calendar.change" if payload.get("action") in ("create", "update"):
            names = ("title", "start", "end", "location", "description")
            if payload.get("notes_cut"):
                names = names[:-1]
            fields = {name: str(payload.get(name, "")) for name in names}
            # Times as the rep reads them, in their zone, so "make it 3pm" is their 3pm.
            for name in ("start", "end"):
                fields[name] = _in_reps_zone(str(fields[name]))
        case "slack.send":
            fields = {"text": slack_sends.shown(payload)}
        case "notes.append" | "imessage.send":
            fields = {"text": str(payload["text"])}
        case "crm.change":
            fields = {name: str(payload[name]) for name in payload["old"]}
            if payload.get("note") is not None:
                fields["note"] = str(payload["note"])
        case "browser.send":
            fields = {"fields": {str(f["label"]): str(f["value"]) for f in payload["fields"]}}
        case "credits.spend" if payload.get("work") != app_spends.WORK:
            fields = {"count": int(payload["count"])}
        case "sales.quote":
            fields = dict(sales_quotes.plan_of(payload))
        case _:
            raise CardRefused(NOT_IN_WORDS)
    return fields


def described(card: Card) -> str:
    """What words can change on `card`, said to the model (`KindFacts.revised_in_words`).
    KeyError for a kind words change nothing on, which `revisable` refuses first."""
    said = facts(card.kind).revised_in_words
    if said is None:
        raise KeyError(card.kind)
    return said


def _in_reps_zone(when: str) -> str:
    """An ISO 8601 time in the rep's zone; as it was when Atlas doesn't know their zone, or it
    isn't one."""
    zone = config.rep_timezone()
    try:
        moment = datetime.fromisoformat(when)
    except ValueError:
        return when
    if zone is None or moment.utcoffset() is None:
        return when
    return moment.astimezone(zone).isoformat()


def changed(
    card: Card,
    before: Mapping[str, FieldValue],
    after: Mapping[str, FieldValue],
    *,
    now: float,
) -> dict[str, Any]:
    """The fields of `card` the rewrite changed, as edits (a web page's fields by label, only
    those reworded). Raises CardRefused when nothing changed, but for a Sales quote gone stale,
    which the same plan renews at today's prices."""
    edits: dict[str, Any] = {}
    for name, value in after.items():
        was = before[name]
        if isinstance(value, dict) and isinstance(was, dict):
            reworded = {label: words for label, words in value.items() if was.get(label) != words}
            if reworded:
                edits[name] = reworded
        elif value != was:
            edits[name] = value
    if edits or (
        card.kind == "sales.quote" and sales_quotes.stale(card.payload, config.price_list(), now)
    ):
        return edits
    raise CardRefused(UNCHANGED)


def under(users: Mapping[str, Any], edits: Mapping[str, Any]) -> dict[str, Any]:
    """The change in words `edits` over the user's own `users` edits it started from: a web
    page's fields by label, each field the change left alone as the user had it."""
    merged = dict(users)
    for name, value in edits.items():
        was = merged.get(name)
        merged[name] = (
            {**was, **value} if isinstance(was, dict) and isinstance(value, dict) else value
        )
    return merged


def revise(
    database: sqlite3.Connection,
    card_id: str,
    edits: Mapping[str, Any],
    *,
    now: float,
    mailboxes: JsonObject | None = None,
    expected_revision: int | None = None,
    users: Mapping[str, Any] | None = None,
) -> Card:
    """Keep the rep's change in words as the waiting card's edit: it shows the new version and
    is still pending. When the change started from the user's unsent `users` edits, the new
    version keeps them under the change, and Undo goes back to them. A Sales quote's new version
    is its changed plan priced afresh `now`, with its Atlas `mailboxes` as
    `mailbox_quotes.for_revision` priced them. Raises CardRefused when the edit isn't one the
    card takes, AlreadyDecided when it was decided meanwhile."""
    card = waiting_card(database, card_id)
    check_revision(card, expected_revision)
    fields = revisable(card)
    before = None
    if card.kind == "sales.quote":
        payload = _requoted(database, card, {**fields, **edits}, now, mailboxes)
    else:
        payload = edited(card, under(users or {}, edits))
        before = edited(card, users) if users else None
    revised = cards.revise(
        database,
        card.id,
        payload,
        expected_revision=card.content_revision,
        summary=card_summaries.following(card, payload),
        before=before,
    )
    if revised is None:
        current = cards.find_card(database, card_id)
        if current is not None:
            check_revision(current, card.content_revision)
        raise already_decided(database, card_id)
    return revised


def _requoted(
    database: sqlite3.Connection,
    card: Card,
    plan: Mapping[str, Any],
    now: float,
    mailboxes: JsonObject | None,
) -> JsonObject:
    available = atlas_balance.read(database).available
    try:
        if card.payload.get("renewing"):
            return mailbox_renewals.revised(
                card.payload, dict(plan), config.price_list(), available=available, now=now
            )
        return sales_quotes.requoted(
            plan,
            config.price_list(),
            available=available,
            now=now,
            was=card.payload,
            mailboxes=mailboxes,
        )
    except sales_quotes.QuoteRefused as refused:
        raise CardRefused(str(refused)) from refused


def undo(
    database: sqlite3.Connection, card_id: str, *, expected_revision: int | None = None
) -> Card:
    """The waiting card as it was before the rep's last change in words."""
    card = waiting_card(database, card_id)
    check_revision(card, expected_revision)
    if card.revised_from is None:
        raise CardRefused(NOTHING_TO_UNDO)
    restored = cards.undo_revise(
        database,
        card.id,
        expected_revision=card.content_revision,
        summary=card_summaries.following(card, card.revised_from),
    )
    if restored is None:
        raise already_decided(database, card_id)
    return restored
