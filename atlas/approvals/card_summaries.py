"""A card's summary follows its draft: once the user changes a waiting card (in words, with Undo,
or in the editor as they approve), its summary names the new subject, title, recipients or time,
so the card, approval.list and the chat's card never name an older draft."""

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import cast
from zoneinfo import ZoneInfo

from atlas.approvals import sales_quotes
from atlas.card_kinds import CardKind
from atlas.connections import crm_changes
from atlas.store.approvals import Card, JsonObject
from atlas.time_zones import event_time, time_label

type Shown = Callable[[JsonObject], str]


def _joined(field: str) -> Shown:
    return lambda payload: ", ".join(map(str, cast(list[object], payload.get(field) or [])))


def _field(field: str) -> Shown:
    return lambda payload: str(payload.get(field) or "")


def _moment(payload: JsonObject, field: str) -> datetime:
    return datetime.fromisoformat(str(payload[field]))


def _zone(payload: JsonObject) -> ZoneInfo:
    return ZoneInfo(str(payload["zone"]))


# Each way a summary written when the card was proposed shows part of its draft, by kind: an
# email's recipients and subject; an invite's title, guests and time, in either shape a calendar
# card's summary names it (EditCalendarEvent's, and Find a time's and an offer's booking's).
_SHOWN: Mapping[CardKind, tuple[Shown, ...]] = {
    "email.send": (_joined("to"), _field("subject")),
    "calendar.change": (
        _field("title"),
        _joined("attendees"),
        lambda p: time_label(_moment(p, "start"), _moment(p, "end"), _zone(p)),
        lambda p: event_time(_moment(p, "start"), _zone(p), p.get("other_zone")),
    ),
}

# Kinds whose summary is made from the whole draft, so it is made again.
_MADE: Mapping[CardKind, Callable[[JsonObject], str]] = {
    "crm.change": crm_changes.summary,
    "sales.quote": sales_quotes.summary,
}


def following(card: Card, payload: JsonObject) -> str:
    """The card's summary once its draft is `payload`: each part of the old draft the summary
    names, put in the new draft's words; the summary as it is when it names nothing that
    changed."""
    if card.kind in _MADE:
        return _MADE[card.kind](payload)
    summary = card.summary
    for shown in _SHOWN.get(card.kind, ()):
        was, now = _shown(shown, card.payload), _shown(shown, payload)
        if was and now is not None and was != now and was in summary:
            # The last place it shows: a subject or a time ends the summary.
            head, _, tail = summary.rpartition(was)
            summary = head + now + tail
    return summary


def _shown(shown: Shown, payload: JsonObject) -> str | None:
    """The part as the summary would show it; None for a draft without it (an event with no
    zone kept, a field left out)."""
    try:
        return shown(payload)
    except (KeyError, ValueError, TypeError):
        return None
