"""The Lessons review's one offer a week (`api.lessons_review`; the spec's Offers in
.scratch/proactivity-lessons/spec.md): the part of the review's answer that offers the user a
change on a card, what the model is told of offers, what code holds it to
(`store.lesson_offers`), and the card it makes
(`approvals.lesson_offers`), in a session of Atlas's own so it sits on Needs you and never in a
chat. It brings no notice: it arrives quietly and is never urgent. The engine's start makes the
one-time "Bring you more?" offer the same way (`eager`).

A draft counts toward "Send these without asking?" only as a send the floor would let go with no
card (`floor.send_clear`, one person): the rule Allow these recipients would save for it
(`send_rules.send_rule`) is then its key, so an offer for money, a purchase, a delete, an access
change or a send to many is never made."""

import sqlite3
import uuid
from collections.abc import Callable, Sequence
from email.utils import parseaddr
from typing import Any, cast

from atlas import bringing
from atlas.approvals import lesson_offers as offer_cards
from atlas.approvals.lesson_offers import RULE_SENDS, Sends
from atlas.config import language_model
from atlas.memory.lessons import Lessons
from atlas.store import approvals, how_much_moved, lesson_offer_cards, sessions
from atlas.store import lesson_offers as rules
from atlas.store.approvals import Card
from atlas.store.cards_log import Line
from atlas.store.lesson_offers import OFFERS, Before, Draft, Material, Offer, Proposed
from atlas.strict_json import Json, choice, maybe, one_line, strict_object, text
from atlas.tools.action_decision.floor import send_clear
from atlas.tools.action_decision.send_rules import conversation, send_rule

TITLE = "Lessons review"

INSTRUCTIONS = (
    "## At most one offer\n"
    "Beside the edits you may offer the user one change they decide on a card; usually none."
    " Offer only when offers_now is true, and never one offers_before shows. Cite the cards it"
    " rests on; code counts them and words the card.\n"
    "- stop_bringing: a bring_less line of lessons keeps holding: many cards of it seen and left,"
    " none acted on or handled elsewhere, over two weeks or more. line: that lesson's words. what:"
    ' the kind of card in a few words, as a Preference would name it ("CI failure mail from'
    " GitHub\"). Yes makes it the user's rule.\n"
    "- send_without_asking: the user sent your drafts to one person as you wrote them, eight times"
    " or more, the newest eight all unchanged. Cite those sends. line and what: null.\n"
    "- still_want: a line of the_users_preferences or standing_checks asks for cards the user then"
    " left alone ten times or more (seen and left, or dismissed as not useful), none acted on."
    " line: that line, word for word. what: null. This is the only thing you may do about a line"
    " of theirs, however often its cards are left alone."
)

FORMAT: Json = maybe(
    strict_object(
        kind=choice(OFFERS),
        line=text(nullable=True),
        what=text(nullable=True),
        cards={"type": "array", "items": {"type": "string"}},
    )
)


def shown(database: sqlite3.Connection, now: float) -> dict[str, Any]:
    """What the model is told of offers: whether one may be made now, and those made before."""
    before = lesson_offer_cards.made(database)
    return {
        "offers_now": rules.held_back(before, now) is None,
        "offers_before": [
            {"kind": each.kind, "about": each.subject, "what_became_of_it": each.state}
            for each in before
        ],
    }


def answered(answer: Json) -> Proposed | None:
    """The offer the model answered, read as data; None for none or one of no known kind."""
    offer: object = answer.get("offer")
    if not isinstance(offer, dict):
        return None
    held = cast(Json, offer)
    kind, cards = held.get("kind"), held.get("cards")
    if kind not in OFFERS:
        return None
    listed = cast(list[object], cards) if isinstance(cards, list) else []
    return Proposed(
        kind=kind,
        line=one_line(held.get("line")) or "",
        what=one_line(held.get("what")) or "",
        cards=tuple(card.strip() for card in listed if isinstance(card, str)),
    )


def make(
    database: sqlite3.Connection,
    proposed: Proposed,
    *,
    cards: dict[str, Line],
    lines: Sequence[Line],
    lessons: Lessons,
    preferences: Sequence[str],
    checks: Sequence[str],
    now: float,
    shown_to_user: Callable[[Card], None],
) -> Offer | rules.OfferRule:
    """The offer's card, made when code stands behind `proposed`; else why it made none."""
    held = drafts(database, lines)
    before: list[Before] = lesson_offer_cards.made(database)
    offer = rules.judged(
        Material(cards, lines, lessons, preferences, checks, held, before, now), proposed
    )
    if isinstance(offer, str):
        return offer
    shown_to_user(_card(database, offer, now))
    return offer


def eager(
    database: sqlite3.Connection, now: float, shown_to_user: Callable[[Card], None]
) -> Offer | None:
    """The one-time "Bring you more?" card, made as the engine starts when
    `store.lesson_offers.eager` stands behind it; None when it doesn't. Run twice, it makes the
    card once: the offers made are its record."""
    offer = rules.eager(
        how_much_moved.asking_for_more(),
        lesson_offer_cards.made(database),
        level=bringing.chosen(),
    )
    if offer is not None:
        shown_to_user(_card(database, offer, now))
    return offer


def _card(database: sqlite3.Connection, offer: Offer, now: float) -> Card:
    """`offer`'s card, in a session of Atlas's own."""
    session_id = uuid.uuid4().hex
    sessions.create_session(
        database, session_id, source="job", model=language_model().model, now=now
    )
    sessions.set_title(database, session_id, TITLE, source="derived")
    return offer_cards.propose(
        database,
        session_id=session_id,
        tool_call_id=f"lessons-offer-{uuid.uuid4().hex}",
        offer=offer,
        now=now,
        sends=_sends(database, offer),
    )


def drafts(database: sqlite3.Connection, lines: Sequence[Line]) -> dict[str, Draft]:
    """Each email or Slack draft of the window by card id, with the rule that would let drafts like
    it go to exactly its recipients, None unless it reaches one person clear of the floor."""
    ids = [line.card_id for line in lines if line.card_id and line.kind in RULE_SENDS]
    return {card.id: _draft(card) for card in approvals.find_cards(database, ids)}


def _draft(card: Card) -> Draft:
    person, noun = _person(card)
    clear = person is not None and send_clear(card.kind, card.payload)
    return Draft(
        rule=send_rule(card) if clear else None,
        person=person or "",
        noun=noun,
        went=card.status == "sent",
        conversation=conversation(card),
    )


def _person(card: Card) -> tuple[str | None, str]:
    """The one person the draft goes to, by name where it gives one, and what it is in words; None
    for a draft to more than one person or to a channel."""
    payload = card.payload
    if card.kind == "email.send":
        written = [
            str(each)
            for field in ("to", "cc", "bcc")
            for each in cast(list[object], payload.get(field) or [])
        ]
        if len(written) != 1:
            return None, "email"
        name, address = parseaddr(written[0])
        return (name or address or None), "email"
    destination: object = payload.get("destination")
    place = cast(Json, destination) if isinstance(destination, dict) else {}
    if place.get("kind") != "dm":
        return None, "Slack message"
    return str(place.get("label") or "").removeprefix("DM with ").strip() or None, "Slack message"


def _sends(database: sqlite3.Connection, offer: Offer) -> Sends | None:
    if offer.kind != "send_without_asking":
        return None
    newest = approvals.find_cards(database, list(offer.cards[-1:]))
    if not newest:
        return None
    card = newest[0]
    person, _ = _person(card)
    return Sends(card.kind, (person,) if person else (), conversation(card))
