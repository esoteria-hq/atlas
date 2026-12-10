"""What the user was shown and picked of Atlas's suggestions."""

from __future__ import annotations

from datetime import UTC
from typing import TYPE_CHECKING

from atlas import config
from atlas.api.contracts.page_suggestions import (
    SuggestedPage,
    SuggestionPickedParams,
    SuggestionPlace,
    SuggestionRecordedResult,
    SuggestionShownParams,
)
from atlas.api.method_answers import rpc
from atlas.store import suggestion_events
from atlas.store.suggestion_events import Place

if TYPE_CHECKING:
    from datetime import datetime

    from atlas.api.ws import RpcConnection


def place_of(page: SuggestedPage) -> Place:
    """Where a page's suggestions are shown: its subject when it is one thing, else its kind and
    title (the desktop's `placeOf`)."""
    if page.subject is not None:
        return Place(page.subject.kind, page.subject.id)
    return Place(page.kind, page.title)


def _place(place: SuggestionPlace) -> Place:
    return Place(place.kind, place.id)


def _day(now: datetime) -> str:
    return now.astimezone(config.rep_timezone() or UTC).date().isoformat()


async def shown(
    connection: RpcConnection, params: SuggestionShownParams
) -> SuggestionRecordedResult:
    now = connection.accounts.clock()
    suggestion_events.shown(
        connection.database,
        _place(params.place),
        params.labels,
        day=_day(now),
        now=now.timestamp(),
    )
    return SuggestionRecordedResult()


async def picked(
    connection: RpcConnection, params: SuggestionPickedParams
) -> SuggestionRecordedResult:
    now = connection.accounts.clock()
    suggestion_events.picked(
        connection.database,
        _place(params.place),
        params.label,
        params.ask,
        params.how,
        day=_day(now),
        now=now.timestamp(),
    )
    return SuggestionRecordedResult()


SUGGESTION_EVENT_ANSWERS = (
    rpc(
        "suggestion.shown",
        shown,
        (
            "Record the suggestions a place showed in one visit; a suggestion shown there on a"
            " third different day within 14 and never picked there is not offered there for 14"
            " days from then."
        ),
    ),
    rpc(
        "suggestion.picked",
        picked,
        "Record the suggestion the user picked in a place, by click or by voice.",
    ),
)
