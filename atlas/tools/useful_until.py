"""A card's own moment, as PublishResultCard and AskUserQuestion take it (.scratch/card-lifecycle/
spec.md, "A card's end time"): the run that makes a card of Atlas's own work may say it is useful
only until a moment, with why, and the card then ends then (`store.card_expiry`). A moment past
the end of the user's working day or its Open item's deadline is cut back to it there, never
refused here, so the model can only make a card leave sooner. A moment already past is refused:
the card would be of no use, and the run decides whether it still matters without one. A card
the user asked for, a saved routine's run and a chat's cards take none."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

from atlas import config
from atlas.store import card_moments, execution_cards
from atlas.tools.registry import JsonObject
from atlas.tools.untrusted import carries_a_secret

_MOST_WHY = 200

PROPERTIES: JsonObject = {
    "useful_until": {
        "type": "string",
        "maxLength": 40,
        "description": (
            "Only on a card of your own work, when it stops being useful at a known moment "
            "sooner than the end of the user's working day: the meeting it prepares for starts, "
            "a send-by time passes. That moment as an ISO date and time, in the user's time "
            "unless it names its offset. The card leaves then; it leaves at the end of the "
            "working day, or at its Open item's deadline when sooner, anyway."
        ),
    },
    "useful_until_why": {
        "type": "string",
        "maxLength": _MOST_WHY,
        "description": (
            "With useful_until: why the card is useful only until then, in a few words "
            '("before Kush\'s 3 pm call").'
        ),
    },
}


@dataclass(frozen=True)
class Refusal:
    why: str


def read(
    args: JsonObject,
    database: sqlite3.Connection,
    card: execution_cards.Card,
    root_id: str,
    now: float,
) -> card_moments.Moment | Refusal | None:
    """The moment the call gives the card; None when it gives none, a Refusal saying why when it
    can't have it."""
    given, why = args.get("useful_until"), args.get("useful_until_why")
    if given is None and why is None:
        return None
    if not _own_work(database, card, root_id):
        return Refusal(
            "useful_until is only for a card of your own work; this card leaves as its own work "
            "says, so leave useful_until and useful_until_why out."
        )
    at = _moment(given)
    if (
        at is None
        or not isinstance(why, str)
        or not why.strip()
        or len(why) > _MOST_WHY
        or carries_a_secret(why)
    ):
        return Refusal(
            "Give useful_until as an ISO date and time (2026-11-05T15:00, in the user's time "
            "unless it names its offset) together with useful_until_why: why the card is useful "
            "only until then, in a few words."
        )
    if at <= now:
        shown = datetime.fromtimestamp(now, config.rep_timezone() or UTC).strftime("%Y-%m-%d %H:%M")
        return Refusal(
            f"That moment has already passed (it is {shown} in the user's time), so the card "
            "would be of no use by then. Leave useful_until out if the card still matters after "
            "it, or end quietly if it doesn't."
        )
    return card_moments.Moment(at, why.strip())


def _moment(given: object) -> float | None:
    if not isinstance(given, str):
        return None
    try:
        moment = datetime.fromisoformat(given.strip())
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=config.rep_timezone() or UTC)
    return moment.timestamp()


def keep(
    database: sqlite3.Connection,
    card: execution_cards.Card,
    root_id: str,
    moment: card_moments.Moment | None,
) -> None:
    """The card's own work writing it again gives it `moment`, or takes an earlier one off; the
    user's discussion of the card never changes it."""
    if _own_work(database, card, root_id):
        card_moments.keep(
            database, card.task_id, moment.at if moment else None, moment.why if moment else ""
        )


def _own_work(database: sqlite3.Connection, card: execution_cards.Card, root_id: str) -> bool:
    return card.origin_kind != "routine" and execution_cards.atlas_initiated(database, root_id)
