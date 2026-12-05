"""Routines Atlas suggests, on the socket: the catalogue's suggestions whose evidence holds
(`store.routine_suggestions`), Add, Dismiss and its Undo."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api import brief_handlers
from atlas.api import routines as rpc_routines
from atlas.api.contracts.briefs import BriefConfigureParams
from atlas.api.contracts.financial import FinancialFigure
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
from atlas.store import routine_suggestions, routines

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def list_suggestions(
    connection: RpcConnection, params: RoutineSuggestionsParams
) -> RoutineSuggestionsResult:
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
