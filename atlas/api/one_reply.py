"""One reply card waits per conversation thread (`approvals.thread_replies`), across every run: once
a step's reply cards stay for the user, the reply still waiting on each one's thread is withdrawn,
saying it was replaced, unless that one is the user's (they changed it, or have it open in their
editor: `thread_replies.theirs`), which then stays and the step's newer reply there is withdrawn
instead. Every card of the step is decided before any is withdrawn, so a
step is never left half done. The step's result tells the model which, and what else already waits
about those threads and their people (`store.related_work`)."""

import json
from dataclasses import dataclass
from typing import Any, cast

from atlas import config
from atlas.api.approval_cards import ApprovalDesk
from atlas.approvals import new_emails, thread_replies
from atlas.store import approvals as cards
from atlas.store import card_redrafts, related_work
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_recipients import recipients
from atlas.store.card_threads import thread_of
from atlas.tools.registry import ToolContext, tool_error


@dataclass(frozen=True)
class _Decided:
    """What becomes of one of the step's new reply cards: `theirs`, the user's replies on its
    thread (changed, or open in their editor), which keep its place; else `older`, the replies it
    replaces."""

    card: Card
    theirs: list[Card]
    older: list[Card]


def keep_one_reply(desk: ApprovalDesk, output: str, context: ToolContext) -> str:
    """`output`, the step's result after its cards were bound, with the waiting replies its new
    reply cards replaced (`replaced`), the user's replies kept in place of a new one
    (`kept_theirs`) and what else waits about those threads and their people (`also_waiting`);
    an error in its place when the user's replies kept every one of its new replies out."""
    try:
        result: object = json.loads(output)
    except ValueError:
        return output
    if not isinstance(result, dict) or "approval_id" not in result:
        return output
    said = cast(dict[str, Any], result)
    zone = config.rep_timezone()
    made = [
        card
        for card in cards.cards_of_call(context.database, context.session_id, context.tool_call_id)
        if card.status == "pending"
    ]
    decided = [_decide(context, desk, card, made) for card in made]
    theirs = _each_once(card for each in decided for card in each.theirs)
    replaced = _each_once(card for each in decided if not each.theirs for card in each.older)
    for each in decided:
        if each.theirs:
            desk.dismiss(each.card.id, by=None, problem=_THEIRS_STAYS)
    for card in replaced:
        desk.dismiss(
            card.id,
            by=None,
            problem=(
                thread_replies.REPLACED
                if card.payload.get("thread_id")
                else "Replaced by a newer draft in this chat."
            ),
        )
    for each in decided:
        if not each.theirs and each.older:
            # The newer card says what it changed from the one it replaced, Grok Bot's way.
            card_redrafts.record(context.database, each.card.id, each.older[0].payload)
            desk.published(each.card)
    if decided and all(each.theirs for each in decided):
        return tool_error(
            "Nothing new was proposed: the user changed the reply still waiting on this thread,"
            " or is changing it in its editor now, so it stays as they left it. Build on it, or"
            " ask the user before drafting another.",
            waiting=[related_work.card_facts(card, zone) for card in theirs],
        )
    words = [str(said.get("message", ""))]
    if replaced:
        said["replaced"] = [related_work.card_facts(card, zone) for card in replaced]
        words.append(
            "It replaces the reply that was still waiting on its thread, which Atlas withdrew:"
            " only the newer one waits now."
        )
    if theirs:
        said["kept_theirs"] = [related_work.card_facts(card, zone) for card in theirs]
        words.append(
            "On a thread whose waiting reply the user changed or is changing now, their reply"
            " stays and this step's newer reply there was withdrawn; build on theirs."
        )
    said["message"] = " ".join(word for word in words if word).strip()
    kept = [each.card for each in decided if not each.theirs]
    if facts := _also_waiting(context, kept, besides={card.id for card in made}):
        said["also_waiting"] = facts
    return json.dumps(said, ensure_ascii=False)


# What the newer reply says once the user's own reply stays in its place.
_THEIRS_STAYS = "Atlas kept your version of the reply on this thread instead."


def _decide(context: ToolContext, desk: ApprovalDesk, card: Card, made: list[Card]) -> _Decided:
    """Before anything is withdrawn: the waiting replies on `card`'s thread that the step didn't
    make, split into the user's (changed, or open in their editor) and the rest."""
    besides = {each.id for each in made}
    older = [
        each
        for each in [
            *thread_replies.waiting_on_its_thread(context.database, card),
            *new_emails.replaced_by(context.database, card, context.task),
        ]
        if each.id not in besides
    ]
    theirs = [each for each in older if thread_replies.theirs(each, desk.editing)]
    return _Decided(card, theirs, [] if theirs else older)


def _each_once(found: Any) -> list[Card]:
    return list({card.id: card for card in found}.values())


def _also_waiting(context: ToolContext, kept: list[Card], *, besides: set[str]) -> JsonObject:
    """What else waits about the threads and people the step's kept cards reach."""
    facts: JsonObject = {}
    for card in kept:
        found = related_work.about(
            context.database,
            connection_id=card.connection_id,
            thread=thread_of(card.kind, card.payload),
            people=recipients(card.kind, card.payload, card.account),
            zone=config.rep_timezone(),
            besides=besides,
        )
        for key, values in found.items():
            known = cast(list[JsonObject], facts.setdefault(key, []))
            for value in values:
                if value not in known:
                    known.append(value)
    return facts
