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
from atlas.api.brief_cadence import built_in_cadence
from atlas.api.contracts.briefs import BriefConfigureParams
from atlas.api.contracts.financial import FinancialFigure
from atlas.api.contracts.meetings import CalendarListParams
from atlas.api.contracts.routines import (
    RoutineActionResult,
    RoutineSaveParams,
    RoutineSaveResult,
    RoutineSuggestionAddParams,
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
from atlas.proactive.schedules import clock_zone, next_run
from atlas.store import routine_suggestions, routines
from atlas.store.routine_suggestions_calendar import MEETINGS_AHEAD_DAYS
from atlas.work_areas import WorkArea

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
    return RoutineSuggestionsResult(suggestions=await views(connection, params.area))


async def views(connection: RpcConnection, area: WorkArea | None) -> list[RoutineSuggestionView]:
    """The suggestions whose evidence holds now, `area`'s only when given, as the socket sends
    them."""
    await _list_the_week(connection)
    now = connection.accounts.clock().timestamp()
    found = routine_suggestions.suggestions(connection.database, now=now, area=area)
    return [
        RoutineSuggestionView(
            id=s.template.id,
            area=s.template.area,
            name=s.template.name,
            what=s.template.what,
            cadence=_cadence(connection, s.template),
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
            instruction=s.template.instruction or None,
            schedule=s.template.schedule,
            # When a routine saved now first runs: in the user's zone, as Add saves it.
            next_at=(
                next_run(s.template.schedule, clock_zone(None), now)
                if s.template.schedule
                else None
            ),
        )
        for s in found
    ]


def _cadence(connection: RpcConnection, template: routine_suggestions.Template) -> str:
    """When it would run: a built-in's from its brief settings, which its Add keeps."""
    said = template.turns_on and built_in_cadence(connection.database, template.turns_on)
    return said[:1].lower() + said[1:] if said else template.cadence


def _template(params: RoutineSuggestionParams) -> routine_suggestions.Template:
    found = routine_suggestions.template(params.suggestion_id)
    if found is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Atlas doesn't suggest that routine.")
    return found


async def add(connection: RpcConnection, params: RoutineSuggestionAddParams) -> RoutineSaveResult:
    """The user's Add on the suggestion's card is their ask: the routine is saved, as any routine
    is, with no further yes, in the words and trigger they changed it to in the composer, checked
    as `routine.save` checks them. A suggestion standing for a built-in routine switches that one
    back on instead, and takes no changed words. Refused when an equivalent routine already
    exists."""
    template = _template(params)
    database = connection.database
    changed = params.model_fields_set & {"name", "instruction", "description", "trigger"}
    if template.turns_on and changed:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "This turns on one of Atlas's own briefs, which has no words to change: set when it"
            " runs in brief settings.",
        )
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
    as_suggested = params.instruction is None and params.trigger is None
    saved = await rpc_routines.save(
        connection,
        RoutineSaveParams(
            name=params.name or template.name,
            instruction=params.instruction or template.instruction,
            # What the suggestion's card said it does, said again as a sentence, while it still
            # does that; otherwise one is written from the instruction (`api.routine_descriptions`).
            description=params.description
            or (template.what[:1].upper() + template.what[1:] + "." if as_suggested else None),
            trigger=params.trigger or ScheduleTrigger(kind="schedule", cron=template.schedule),
        ),
    )
    routine_suggestions.added(database, template.id, saved.routine.id)
    routine = routines.find(database, saved.routine.id)
    assert routine is not None
    # Viewed again now that it stands for the suggestion, so it says the suggestion's area.
    return RoutineSaveResult(
        routine=rpc_routines.view(database, routine, now=connection.accounts.clock().timestamp())
    )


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
