"""A Lessons offer card (`lessons.offer`): one change the weekly Lessons review noticed the user's
own doing points to, put to them on Needs you ("Stop bringing these?", "Send these without
asking?", "Still want these?"; `store.lesson_offers`), or the one-time "Bring you more?" for a
Preference that asks only for more. Proposing it writes nothing; only the user's press does
(`carry`), each through the writer the user's own change goes through: a Preference through What
Atlas knows' writer (`memory.rep_word`), as Stop bringing these writes it; an Allow automatically
rule through Auto Review's own rule path (`store.auto_review_rules`), as an "Add rule?" card and
Settings add one; the user's Preference or Standing check taken out as their Remove takes it; the
level as Settings saves it (`bringing.save_level`), the Preferences asking only for more taken out
as their Remove, since the level says them now. Its no (Dismiss) changes nothing, and the offer is
never made again. It acts in no connection and reaches no one.

An Allow rule is carried only for an email or Slack message to one person: a card that somehow
asks for any other (money, a purchase, a delete, an access change, a send to many) fails and adds
nothing. The floor still keeps every later send on its card where it must, whatever the rule."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, cast

from atlas import bringing
from atlas.connections.reach import Using
from atlas.memory import lessons, rep_word
from atlas.memory.lessons import LessonsRefused, Remove
from atlas.memory.store import KeptOut, MemoryRefused
from atlas.store import approvals as cards
from atlas.store import auto_review_rules, heartbeat_file, how_much_moved, vault
from atlas.store.approvals import Card, JsonObject
from atlas.store.lesson_offers import Offer, OfferChanges, OfferKind

HEADINGS: dict[OfferKind, str] = {
    "stop_bringing": "Stop bringing these?",
    "send_without_asking": "Send these without asking?",
    "still_want": "Still want these?",
    "set_eager": "Bring you more?",
}
YES: dict[OfferKind, str] = {
    "stop_bringing": "Stop bringing",
    "send_without_asking": "Allow without asking",
    "still_want": "Remove it",
    "set_eager": "Set to Eager",
}
# Why the lesson left LESSONS.md on a "Stop bringing these?" yes.
MADE_THEIR_RULE = "the user made it their rule"
# The only sends an Allow rule from an offer may name.
RULE_SENDS = ("email.send", "slack.send")

UNDER_THE_FLOOR = "Atlas never sends this kind without asking you, so nothing was added."
GONE = "That line is no longer there, so nothing was changed."


@dataclass(frozen=True)
class Sends:
    """What a "Send these without asking?" offer's rule lets go: drafts of `kind` to `to`, in
    the Slack `conversation` its drafts went to (`send_rules.conversation`) for a Slack
    message's."""

    kind: str
    to: tuple[str, ...]
    conversation: str | None = None


def propose(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    offer: Offer,
    now: float,
    sends: Sends | None = None,
) -> Card:
    """A pending card offering `offer`; `sends` names the drafts a "Send these without asking?"
    rule lets go. Its heading is the offer's lead sentence."""
    payload: JsonObject = {
        "offer": offer.kind,
        "subject": offer.subject,
        "said": offer.said,
        "change": offer.change,
        "changes": offer.changes,
        "lesson": offer.lesson,
        "cards": list(offer.cards),
        "sends": (
            {"kind": sends.kind, "to": list(sends.to), "conversation": sends.conversation}
            if sends
            else None
        ),
    }
    card = cards.create_card(
        database,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=None,
        account="Atlas",
        kind="lessons.offer",
        payload=payload,
        summary=summary(payload),
        now=now,
    )
    cards.set_heading(database, card.id, offer.said)
    return cards.find_card(database, card.id) or card


def summary(payload: JsonObject) -> str:
    """One line: 'Stop bringing these?: Stop bringing me cards like "…".'."""
    return f"{HEADINGS[cast(OfferKind, payload['offer'])]} {payload['change']}"


def carry(card: Card, using: Using) -> Card:
    """Make the one change the user pressed and record how it ended: sent, or failed saying why
    nothing changed. Pressed twice, the change is there once."""
    payload, database = card.payload, using.database
    at = datetime.fromtimestamp(using.clock().timestamp(), UTC)
    change = str(payload["change"])
    match cast(OfferKind, payload["offer"]):
        case "stop_bringing":
            rep_word.add_line("preferences", change, at=at, kept_out=_kept_out(database))
            _take_out_lesson(str(payload.get("lesson") or ""), at)
        case "send_without_asking":
            if not _one_person(payload):
                return _finish(card, using, "failed", problem=UNDER_THE_FLOOR)
            try:
                auto_review_rules.add_rule(
                    database,
                    change,
                    "allow_automatically",
                    "card",
                    now=at.timestamp(),
                    conversation=_conversation(payload),
                )
            except auto_review_rules.RulesFull as full:
                return _finish(card, using, "failed", problem=str(full))
        case "still_want":
            if not _take_out_line(database, cast(OfferChanges, payload["changes"]), change):
                return _finish(card, using, "failed", problem=GONE)
        case "set_eager":
            bringing.save_level("eager")
            for line in how_much_moved.asking_for_more():
                _take_out_line(database, "preferences", line)
    return _finish(card, using, "sent")


def _conversation(payload: JsonObject) -> str | None:
    """The Slack conversation the offer's drafts went to, which its rule covers alone."""
    sends: object = payload.get("sends")
    where: object = cast(JsonObject, sends).get("conversation") if isinstance(sends, dict) else None
    return where if isinstance(where, str) and where else None


def _one_person(payload: JsonObject) -> bool:
    """Whether the offer's rule lets go only an email or Slack message to one person."""
    sends: object = payload.get("sends")
    if payload.get("changes") != "allow_automatically" or not isinstance(sends, dict):
        return False
    held = cast(JsonObject, sends)
    to: object = held.get("to")
    people = cast(list[object], to) if isinstance(to, list) else []
    return held.get("kind") in RULE_SENDS and len(people) == 1


def _take_out_lesson(words: str, at: datetime) -> None:
    """The lesson out of LESSONS.md as the user's word (`by="offer"`), so the review never adds it
    back on the cards it rested on; nothing when it is gone already."""
    try:
        lessons.edit(
            [Remove(words, MADE_THEIR_RULE)], by="offer", now=at, forgotten=lambda _: False
        )
    except LessonsRefused:
        return


def _take_out_line(database: sqlite3.Connection, where: OfferChanges, line: str) -> bool:
    """The user's Preference or Standing check out, as their own Remove; False when it is gone."""
    if where == "standing_checks":
        wanted = " ".join(line.split()).casefold()
        if wanted not in {check.casefold() for check in heartbeat_file.checks()}:
            return False
        heartbeat_file.remove(line)
        return True
    try:
        return rep_word.remove_line("preferences", line, kept_out=_kept_out(database)) is not None
    except MemoryRefused:
        return False


def _kept_out(database: sqlite3.Connection) -> KeptOut:
    return lambda texts: vault.memory_refusal(database, texts)


def _finish(
    card: Card,
    using: Using,
    status: Literal["sent", "failed"],
    *,
    problem: str | None = None,
) -> Card:
    finished = cards.finish(using.database, card.id, status, problem=problem)
    return finished or cards.find_card(using.database, card.id) or card
