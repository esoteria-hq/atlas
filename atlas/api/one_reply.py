"""One reply card waits per conversation thread, across every run."""

import json
from dataclasses import dataclass
from typing import Any, cast

from atlas import config
from atlas.api.approval_cards import ApprovalDesk
from atlas.approvals import redrafts, thread_replies
from atlas.store import approvals as cards
from atlas.store import card_outcomes, card_redrafts, related_work
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_recipients import recipients
from atlas.store.card_threads import thread_of
from atlas.tools.registry import ToolContext, tool_error


@dataclass(frozen=True)
class _Decided:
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
        for card in cards.cards_of_call(
            context.database, context.session_id, context.run_state.tool_call_id
        )
        if card.status == "pending"
    ]
    decided = [_decide(context, desk, card, made) for card in made]
    theirs = _each_once(card for each in decided for card in each.theirs)
    replaced = _each_once(card for each in decided if not each.theirs for card in each.older)
    for each in decided:
        if each.theirs:
            desk.dismiss(each.card.id, by=None, problem=_THEIRS_STAYS)
    dismissed_ids: set[str] = set()
    for each in decided:
        if each.theirs or not each.older:
            continue
        for old in each.older:
            if old.id in dismissed_ids:
                continue
            dismissed_ids.add(old.id)
            problem = (
                thread_replies.REPLACED
                if old.payload.get("thread_id")
                else f"Superseded by a newer draft ({each.card.id})."
            )
            desk.dismiss(old.id, by=None, problem=problem)
            card_outcomes.mark_superseded(context.database, old.id, each.card.id)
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


_THEIRS_STAYS = "Atlas kept your version of the reply on this thread instead."


def _decide(context: ToolContext, desk: ApprovalDesk, card: Card, made: list[Card]) -> _Decided:
    besides = {each.id for each in made}
    older = [
        each
        for each in redrafts.replaced_by(context.database, card, context.run_state.task)
        if each.id not in besides
    ]
    theirs = [each for each in older if thread_replies.theirs(each, desk.editing)]
    return _Decided(card, theirs, [] if theirs else older)


def _each_once(found: Any) -> list[Card]:
    return list({card.id: card for card in found}.values())


def _also_waiting(context: ToolContext, kept: list[Card], *, besides: set[str]) -> JsonObject:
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
