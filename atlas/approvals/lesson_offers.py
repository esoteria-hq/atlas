"""A Lessons offer card (`lessons.offer`): one change the weekly Lessons review noticed the user's
own doing points to, put to them on Needs you."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, cast

from atlas import bringing, config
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
MADE_THEIR_RULE = "the user made it their rule"
RULE_SENDS = ("email.send", "slack.send")

UNDER_THE_FLOOR = "Atlas never sends this kind without asking you, so nothing was added."
GONE = "That line is no longer there, so nothing was changed."


@dataclass(frozen=True)
class Sends:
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
    rule lets go."""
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
    return f"{HEADINGS[cast(OfferKind, payload['offer'])]} {payload['change']}"


def carry(card: Card, using: Using) -> Card:
    """Make the one change the user pressed and record it sent, or failed saying why nothing
    changed. Pressed twice, the change is there once."""
    payload, database = card.payload, using.database
    at = datetime.fromtimestamp(using.clock().timestamp(), config.rep_timezone() or UTC)
    change = str(payload["change"])
    match cast(OfferKind, payload["offer"]):
        case "stop_bringing":
            try:
                rep_word.add_line("preferences", change, at=at, kept_out=_kept_out(database))
            except MemoryRefused as refused:
                return _finish(
                    card,
                    using,
                    "failed",
                    problem=f"Couldn't save that preference ({refused.refusal}).",
                )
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
            if not _take_out_line(database, cast(OfferChanges, payload["changes"]), change, at):
                return _finish(card, using, "failed", problem=GONE)
        case "set_eager":
            bringing.save_level("eager")
            for line in how_much_moved.asking_for_more():
                _take_out_line(database, "preferences", line, at)
    return _finish(card, using, "sent")


def _conversation(payload: JsonObject) -> str | None:
    sends: object = payload.get("sends")
    where: object = cast(JsonObject, sends).get("conversation") if isinstance(sends, dict) else None
    return where if isinstance(where, str) and where else None


def _one_person(payload: JsonObject) -> bool:
    sends: object = payload.get("sends")
    if payload.get("changes") != "allow_automatically" or not isinstance(sends, dict):
        return False
    held = cast(JsonObject, sends)
    to: object = held.get("to")
    people = cast(list[object], to) if isinstance(to, list) else []
    return held.get("kind") in RULE_SENDS and len(people) == 1


def _take_out_lesson(words: str, at: datetime) -> None:
    try:
        lessons.edit(
            [Remove(words, MADE_THEIR_RULE)], by="offer", now=at, forgotten=lambda _: False
        )
    except LessonsRefused:
        return


def _take_out_line(
    database: sqlite3.Connection, where: OfferChanges, line: str, at: datetime
) -> bool:
    if where == "standing_checks":
        wanted = " ".join(line.split()).casefold()
        if wanted not in {check.casefold() for check in heartbeat_file.checks()}:
            return False
        heartbeat_file.remove(line)
        return True
    try:
        taken = rep_word.remove_line("preferences", line, at=at, kept_out=_kept_out(database))
        return taken is not None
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
