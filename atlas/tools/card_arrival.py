"""How a card arrives: `urgent`, with a reason it may ring past the day's limit, or `quiet`, with a
reason to bring it with no ring."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Literal, cast

from atlas import bringing, config
from atlas.memory import lessons
from atlas.store import approvals, execution_cards, lesson_bounds, notifications
from atlas.store.lesson_rules import Never
from atlas.tools.action_decision.floor import keeps_its_card, kept_effect
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_effects import MOST_REASON_CHARS, JsonObject
from atlas.tools.tool_effects import QUIET as QUIET_REASON
from atlas.tools.tool_outcome import ToolOutcome

QUIET: JsonObject = {"quiet": QUIET_REASON}

BOTH = (
    "Name urgent or quiet, not both: pick one. Urgent rings past the day's limit; quiet brings "
    "the card with no ring."
)
NOT_ATLAS_OWN = (
    "quiet is only for a card of work Atlas started itself; leave it out here, and the card "
    "arrives as usual."
)
NO_REASON = (
    "quiet needs a lesson in LESSONS.md to bring this kind less or quietly, or the user's Quiet "
    "level; neither holds, so leave it out and the card arrives as usual. A guess from what the "
    "user did before is no reason, and a Preference asking for a kind outranks any lesson."
)
NEVER_QUIET = (
    "quiet isn't for this card: its work is {why}, which no lesson and not the Quiet level bring "
    "quietly. Leave it out, and the card arrives as usual."
)
_NEVER_IN_WORDS: dict[Never, str] = {
    "buyer": "a buyer's",
    "money": "about money",
    "deadline": "on an Open item with a deadline",
    "watched": "on something the user asked Atlas to watch",
}
FLOOR_KEEPS = (
    "quiet is never for a card the floor keeps (money, a delete, an access change, a list put "
    "into a campaign, a send to many): leave it out, and the card arrives as usual."
)
# Said with a card tool's result when a card the floor keeps waits in its work, so it rings.
RINGS_AS_USUAL = "It arrives with its notice as usual: the floor keeps a card of this work."
# How a card tool's call left how its work's card arrives (`keep_for_call`).
type Kept = Literal["kept", "floor", "nothing"]
# Said with a card tool's result once its card waits quietly, so the run's words rest on what
# happened, not on what it meant to do.
ARRIVES_QUIETLY = "It arrives quietly on Needs you, with no notice."


@dataclass(frozen=True)
class Arrival:
    how: notifications.Arrives
    reason: str


def read(args: JsonObject, context: ToolContext) -> Arrival | str | None:
    """How the call says its card arrives, None when it says nothing (a blank reason is none), or
    why that is refused."""
    urgent, quiet = _reason(args.get("urgent")), _reason(args.get("quiet"))
    if urgent and quiet:
        return BOTH
    if quiet and not context.run.atlas_own:
        return NOT_ATLAS_OWN
    if quiet and not _reason_to_be_quiet(context.clock().date()):
        return NO_REASON
    if quiet and (never := _never_quiet(context)) is not None:
        return NEVER_QUIET.format(why=_NEVER_IN_WORDS[never])
    if quiet:
        return Arrival("quiet", quiet)
    return Arrival("urgent", urgent) if urgent else None


def _reason_to_be_quiet(today: date) -> bool:
    return bringing.level() == "quiet" or bool(lessons.live(today).in_section("bring_less"))


def _never_quiet(context: ToolContext) -> Never | None:
    task = context.task
    owner = execution_cards.owning_card(context.database, task.id) if task else None
    if owner is None:
        return None
    return lesson_bounds.of_work(context.database, owner, sure=config.decision_model().sure)


def of_call(
    name: str, arguments: JsonObject, quiet: object, context: ToolContext
) -> Arrival | str | None:
    """How a card tool's call says its card arrives (`read`), or why that is refused: never
    quietly when the floor keeps its card for what the call does (`refused_for`)."""
    arrival = read({"quiet": quiet}, context)
    if isinstance(arrival, Arrival) and arrival.how == "quiet":
        return refused_for(name, arguments) or arrival
    return arrival


def quiet_offered(name: str) -> bool:
    """Whether a call of the tool named `name` is offered `quiet` in Atlas's own work: not when
    the floor keeps its every card for what the tool declares (`floor.kept_effect`)."""
    return refused_for(name, {}) is None


def refused_for(name: str, arguments: JsonObject) -> str | None:
    """Why `quiet` is refused on this call of the tool named `name`: the floor keeps its card for
    what the call declares it does (`floor.kept_effect`), which rings as usual. None otherwise."""
    kept = kept_effect("tool.action", {"tool": name, "arguments": arguments})
    return FLOOR_KEEPS if kept is not None else None


def keep(database: sqlite3.Connection, card_id: str, arrival: Arrival | None, now: float) -> Kept:
    """Keep how the Atlas card `card_id` arrives, in the caller's transaction ("kept")."""
    if _floor_card_waits(database, card_id):
        notifications.not_quiet(database, card_id)
        if arrival is None or arrival.how == "quiet":
            return "floor"
    if arrival is None:
        return "nothing"
    keeping = notifications.quiet if arrival.how == "quiet" else notifications.urgent
    keeping(database, card_id, arrival.reason, now)
    return "kept"


def keep_for_call(context: ToolContext, arrival: Arrival | None) -> Kept:
    """Keep how a card tool's call said its card arrives on the Atlas card its work belongs to, once
    a card the call made waits for the user (`keep`). A card that went now, was refused or went back
    to a Subagent waits on nobody, so nothing is kept for it ("nothing")."""
    task = context.task
    if task is None:
        return "nothing"
    database = context.database
    made = approvals.cards_of_call(database, context.session_id, context.tool_call_id)
    if not any(card.status == "pending" for card in made):
        return "nothing"
    owner = execution_cards.owning_card(database, task.id)
    if owner is None:
        return "nothing"
    return keep(database, owner, arrival, context.clock().timestamp())


def _floor_card_waits(database: sqlite3.Connection, owner: str) -> bool:
    waiting = approvals.find_cards(database, execution_cards.waiting_cards(database, owner))
    return any(keeps_its_card(card.kind, card.payload) for card in waiting)


def arrived[Said: str | ToolOutcome](
    context: ToolContext, arrival: Arrival | None, output: Said
) -> Said | str:
    """A card tool's result once how its card arrives is kept (`keep_for_call`), saying so when
    it arrives quietly, or, asked to, that it rings as usual since the floor keeps a card of its
    work."""
    kept = keep_for_call(context, arrival)
    if not isinstance(output, str) or arrival is None or arrival.how != "quiet":
        return output
    if kept == "kept":
        return told(output, ARRIVES_QUIETLY)
    return told(output, RINGS_AS_USUAL) if kept == "floor" else output


def told(output: str, how: str) -> str:
    """A card tool's result, saying how its card arrives (`how`) beside what it already said; a
    result that is no JSON object is left as it is."""
    try:
        result: object = json.loads(output)
    except ValueError:
        return output
    if not isinstance(result, dict):
        return output
    said = cast(JsonObject, result)
    message = said.get("message")
    words = f"{message} {how}" if isinstance(message, str) else how
    return json.dumps({**said, "message": words}, ensure_ascii=False)


def _reason(value: object) -> str:
    return value.strip()[:MOST_REASON_CHARS] if isinstance(value, str) else ""
