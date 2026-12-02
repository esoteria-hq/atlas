"""What the user was shown and picked of Atlas's suggestions (`suggestion.shown`,
`suggestion.picked`; .scratch/personal-suggestions/spec.md, decision 8), recorded by the place they
were shown in and the user's day, and the place a page's suggestions are shown in (`place_of`),
which `page.suggest` reads what was ignored there by."""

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
from atlas.api.contracts.registry_pages import SUGGESTION_PICKED, SUGGESTION_SHOWN
from atlas.api.method_answers import answered_by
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
    answered_by(SUGGESTION_SHOWN, shown),
    answered_by(SUGGESTION_PICKED, picked),
)
