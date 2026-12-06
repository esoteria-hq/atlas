"""Routines Atlas suggests, on the socket: the catalogue's suggestions whose evidence holds
(`store.routine_suggestions`), with the calendar's coming week listed first; Add, Dismiss and its
Undo."""

from __future__ import annotations

import asyncio
import math
from contextlib import suppress
from datetime import timedelta
from typing import TYPE_CHECKING

from atlas.api import brief_handlers, calendar
from atlas.api import routines as rpc_routines
from atlas.api.contracts.briefs import BriefConfigureParams
from atlas.api.contracts.financial import FinancialFigure
from atlas.api.contracts.meetings import CalendarListParams
from atlas.api.contracts.routines import (
    RoutineActionResult,
    RoutineSaveParams,
    RoutineSaveResult,
    RoutineSuggestionParams,
    RoutineSuggestionsParams,
    RoutineSuggestionsResult,
    RoutineSuggestionSubject,
    RoutineSuggestionView,
    ScheduleTrigger,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.rpc_errors import RpcError
from atlas.connections.reach import Using
from atlas.store import routine_suggestions, routines
from atlas.store.routine_suggestions_calendar import MEETINGS_AHEAD_DAYS

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# How long a listing of the calendar's coming week stays fresh for suggestions: the page reads
# them at each visit, and each listing is a round trip to Google or Microsoft.
WEEK_LISTED_FOR_SECONDS = 3600.0
# How long a read of suggestions waits on that listing before checking the meetings Atlas keeps.
WEEK_LISTED_WITHIN_SECONDS = 5.0
# When each calendar connection's coming week was last listed for suggestions, by its id.
_week_listed_at: dict[str, float] = {}


async def _list_the_week(connection: RpcConnection) -> None:
    """Lists the selected calendar's next `MEETINGS_AHEAD_DAYS` days into the meetings Atlas
    keeps, which the calendar checks read: the brief loop lists only two days ahead. Once an hour
    per calendar, however the listing went, so a calendar that is slow or can't be read costs a
    read of suggestions at most `WEEK_LISTED_WITHIN_SECONDS` an hour."""
    using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
    reach = calendar.selected(using, None)
    now = connection.accounts.clock()
    if (
        reach is None
        or now.timestamp() - _week_listed_at.get(reach.connection.id, -math.inf)
        < WEEK_LISTED_FOR_SECONDS
    ):
        return
    _week_listed_at[reach.connection.id] = now.timestamp()
    week = CalendarListParams(start=now, end=now + timedelta(days=MEETINGS_AHEAD_DAYS))
    with suppress(TimeoutError):
        await asyncio.wait_for(
            calendar.listing(using, week, include_retained=False), WEEK_LISTED_WITHIN_SECONDS
        )


async def list_suggestions(
    connection: RpcConnection, params: RoutineSuggestionsParams
) -> RoutineSuggestionsResult:
    await _list_the_week(connection)
    found = routine_suggestions.suggestions(
        connection.database, now=connection.accounts.clock().timestamp(), area=params.area
    )
    return RoutineSuggestionsResult(
        suggestions=[
            RoutineSuggestionView(
                id=s.template.id,
                area=s.template.area,
                name=s.template.name,
                what=s.template.what,
                cadence=s.template.cadence,
                evidence=s.evidence,
                turns_on=s.template.turns_on,
                subjects=[
                    RoutineSuggestionSubject(name=subject.name, page=subject.page)
                    for subject in s.subjects
                ],
                figure=(
                    FinancialFigure(
                        book=s.figure.book,
                        currency=s.figure.currency,
                        amount_cents=s.figure.amount_cents,
                    )
                    if s.figure
                    else None
                ),
            )
            for s in found
        ]
    )


def _template(params: RoutineSuggestionParams) -> routine_suggestions.Template:
    found = routine_suggestions.template(params.suggestion_id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't suggest that routine.")
    return found


async def add(connection: RpcConnection, params: RoutineSuggestionParams) -> RoutineSaveResult:
    """The user's Add on the suggestion's card is their ask: the routine is saved, as any routine
    is, with no further yes. A suggestion standing for a built-in routine switches that one back
    on instead. Refused when an equivalent routine already exists."""
    template = _template(params)
    database = connection.database
    if routine_suggestions.held(database, template):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "You already have a routine like this one.")
    if template.turns_on:
        kind = template.turns_on.removeprefix("brief:")
        await brief_handlers.configure(
            connection, BriefConfigureParams.model_validate({kind: True})
        )
        routine = routines.find(database, template.turns_on)
        assert routine is not None
        return RoutineSaveResult(
            routine=rpc_routines.view(
                database, routine, now=connection.accounts.clock().timestamp()
            )
        )
    assert template.schedule is not None
    saved = rpc_routines.save_definition(
        connection,
        RoutineSaveParams(
            name=template.name,
            instruction=template.instruction,
            # What the suggestion's card said it does, said again as a sentence.
            description=template.what[:1].upper() + template.what[1:] + ".",
            trigger=ScheduleTrigger(kind="schedule", cron=template.schedule),
        ),
    )
    routine_suggestions.added(database, template.id, saved.routine.id)
    return saved


async def dismiss(
    connection: RpcConnection, params: RoutineSuggestionParams
) -> RoutineActionResult:
    routine_suggestions.dismiss(
        connection.database,
        _template(params).id,
        now=connection.accounts.clock().timestamp(),
    )
    return RoutineActionResult(accepted=True)


async def restore(
    connection: RpcConnection, params: RoutineSuggestionParams
) -> RoutineActionResult:
    routine_suggestions.restore(connection.database, _template(params).id)
    return RoutineActionResult(accepted=True)
